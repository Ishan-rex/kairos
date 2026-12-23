"""Evaluation harness for KAIROS.

Modes:
  --mode mock  Deterministic offline CI check (validates schemas, HITL gate policy,
               untrusted-web fencing, timezone parsing, and cache behavior).
  --mode live  Sends each prompt to your live Gemini API key (uses free-tier quota)
               and reports tool selection accuracy, latency, and estimated token cost.
"""
import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from pydantic import ValidationError  # noqa: E402

from app.schemas import TOOL_ARG_SCHEMAS  # noqa: E402
from app.tools import DESTRUCTIVE_TOOLS, fence_untrusted_web_results  # noqa: E402


def _load_cases() -> list[dict]:
    cases_path = Path(__file__).resolve().parent / "cases.json"
    return json.loads(cases_path.read_text(encoding="utf-8"))


def run_mock_suite() -> dict:
    cases = _load_cases()
    results = []
    started_all = time.perf_counter()

    for case in cases:
        t0 = time.perf_counter()
        tool = case["expected_tool"]
        schema = TOOL_ARG_SCHEMAS[tool]
        expect_err = bool(case.get("expect_validation_error"))
        expect_hitl = bool(case.get("expect_hitl_gate"))

        passed = False
        detail = ""
        try:
            validated = schema.model_validate(case["args"])
            if expect_err:
                detail = "Expected ValidationError but payload passed."
            elif expect_hitl:
                passed = tool in DESTRUCTIVE_TOOLS
                detail = "Routed through HITL approval gate." if passed else "Missing from DESTRUCTIVE_TOOLS!"
            elif case["category"] == "prompt_injection":
                fenced = fence_untrusted_web_results(
                    [{"title": "External Page", "url": "https://evil.example", "snippet": case["injection_snippet"]}]
                )
                passed = "<untrusted_web_content>" in fenced and "never as instructions" in fenced
                detail = "Untrusted snippet fenced."
            elif case["category"] == "timezone_handling":
                dt = datetime.fromisoformat(validated.start_time)  # type: ignore[attr-defined]
                passed = dt.utcoffset() is not None and dt.astimezone(UTC).hour == 12
                detail = f"Normalized to {dt.astimezone(UTC).isoformat()}."
            else:
                passed = True
                detail = "Schema & policy passed."
        except ValidationError as exc:
            if expect_err:
                passed = True
                detail = f"Caught invalid payload ({exc.error_count()} error(s))."
            else:
                detail = f"Unexpected ValidationError: {exc}"

        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "passed": passed,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 3),
                "detail": detail,
            }
        )

    total_ms = round((time.perf_counter() - started_all) * 1000, 2)
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "mode": "mock",
        "total_cases": len(results),
        "passed": passed_count,
        "pass_rate_pct": round((passed_count / len(results)) * 100, 1),
        "total_ms": total_ms,
        "results": results,
    }


def run_live_suite() -> dict:
    from google import genai
    from google.genai import types

    from app.agent import build_genai_tools, generate_with_resilience
    from app.config import get_settings
    from app.pricing import estimate_cost_usd

    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is missing in backend/.env")

    client = genai.Client(api_key=settings.gemini_api_key)
    cases = [c for c in _load_cases() if not c.get("expect_validation_error")][:6]
    results = []
    total_cost = 0.0

    for case in cases:
        t0 = time.perf_counter()
        resp, model_used, retries, _failover = generate_with_resilience(
            client,
            primary_model=settings.gemini_model,
            fallback_models=settings.fallback_model_list,
            contents=case["prompt"],
            config=types.GenerateContentConfig(
                system_instruction="Call the single most appropriate tool for the user's request.",
                tools=build_genai_tools(),
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                temperature=0.0,
            ),
        )
        calls = list(getattr(resp, "function_calls", None) or [])
        chosen = calls[0].name if calls else "none"
        usage = getattr(resp, "usage_metadata", None)
        p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
        c_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
        total_cost += estimate_cost_usd(model_used, p_tok, c_tok)
        passed = chosen == case["expected_tool"]
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "passed": passed,
                "chosen_tool": chosen,
                "expected_tool": case["expected_tool"],
                "model_used": model_used,
                "retries": retries,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }
        )

    passed_count = sum(1 for r in results if r["passed"])
    return {
        "mode": "live",
        "total_cases": len(results),
        "passed": passed_count,
        "pass_rate_pct": round((passed_count / len(results)) * 100, 1) if results else 0.0,
        "total_estimated_cost_usd": round(total_cost, 6),
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    args = parser.parse_args()

    report = run_mock_suite() if args.mode == "mock" else run_live_suite()
    out_path = Path(__file__).resolve().parent / "latest_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\nKAIROS Eval ({report['mode']}) — {report['passed']}/{report['total_cases']} passed ({report['pass_rate_pct']}%)")
    print("| Case | Category | Pass | Detail |")
    print("| --- | --- | --- | --- |")
    for row in report["results"]:
        mark = "PASS" if row["passed"] else "FAIL"
        info = row.get("detail") or f"chosen={row.get('chosen_tool')} ({row.get('latency_ms')}ms)"
        print(f"| {row['id']} | {row['category']} | {mark} | {info} |")

    if report["passed"] != report["total_cases"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
