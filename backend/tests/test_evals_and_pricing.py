import importlib.util
from datetime import UTC, datetime
from pathlib import Path

from app.cache import CacheService
from app.pricing import estimate_cost_usd, get_model_rates


def test_pricing_reflects_jan_2027_step_up():
    dec_rates = get_model_rates("gemini-3.8-flash", at=datetime(2026, 12, 22, tzinfo=UTC))
    jan_rates = get_model_rates("gemini-3.8-flash", at=datetime(2027, 1, 2, tzinfo=UTC))
    assert dec_rates == (0.75, 3.75)
    assert jan_rates == (1.50, 7.50)

    cost = estimate_cost_usd("gemini-3.5-flash-lite", 1_000_000, 1_000_000)
    assert cost == 2.80


def test_in_memory_sliding_window_rate_limit():
    cache = CacheService("")
    assert cache.check_rate_limit("user:1", limit=2, window_seconds=60)[0] is True
    assert cache.check_rate_limit("user:1", limit=2, window_seconds=60)[0] is True
    allowed, retry_after = cache.check_rate_limit("user:1", limit=2, window_seconds=60)
    assert allowed is False
    assert retry_after >= 1


def test_eval_harness_mock_mode_passes():
    eval_path = Path(__file__).resolve().parents[2] / "evals" / "run_eval.py"
    spec = importlib.util.spec_from_file_location("run_eval", eval_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    report = mod.run_mock_suite()
    assert report["total_cases"] >= 12
    assert report["passed"] == report["total_cases"]
