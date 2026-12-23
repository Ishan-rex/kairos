import json
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings, get_settings


@dataclass(frozen=True)
class ModelOption:
    provider: str
    model: str
    label: str
    supports_vision: bool
    supports_tools: bool
    is_local: bool
    tier_note: str

    def to_dict(self, configured: bool) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "label": self.label,
            "configured": configured,
            "supports_vision": self.supports_vision,
            "supports_tools": self.supports_tools,
            "is_local": self.is_local,
            "tier_note": self.tier_note,
        }


def get_model_catalog(settings: Settings | None = None) -> list[dict[str, Any]]:
    cfg = settings or get_settings()
    ollama_model = (cfg.ollama_model or "qwen3.5:9b").strip()
    options = [
        ModelOption(
            provider="gemini",
            model=cfg.gemini_model,
            label=f"Gemini ({cfg.gemini_model})",
            supports_vision=True,
            supports_tools=True,
            is_local=False,
            tier_note="Free tier · tools + vision (default)",
        ),
        ModelOption(
            provider="gemini",
            model="gemini-3.5-flash-lite",
            label="Gemini 3.5 Flash-Lite",
            supports_vision=True,
            supports_tools=True,
            is_local=False,
            tier_note="Fast & light · failover backup",
        ),
        ModelOption(
            provider="groq",
            model=cfg.groq_model,
            label=f"Groq ({cfg.groq_model})",
            supports_vision=False,
            supports_tools=True,
            is_local=False,
            tier_note="Free LPU · 10 RPM / 100 RPD / 8K TPM",
        ),
        ModelOption(
            provider="groq",
            model="openai/gpt-oss-20b",
            label="Groq (gpt-oss-20b)",
            supports_vision=False,
            supports_tools=True,
            is_local=False,
            tier_note="Ultra-fast · text + tools",
        ),
        ModelOption(
            provider="groq",
            model="qwen/qwen3.8-27b",
            label="Groq (qwen3.8-27b)",
            supports_vision=False,
            supports_tools=True,
            is_local=False,
            tier_note="Strong tool calling · 10 RPM / 100 RPD",
        ),
        ModelOption(
            provider="openrouter",
            model=cfg.openrouter_model,
            label="OpenRouter (Free Auto-Router)",
            supports_vision=True,
            supports_tools=True,
            is_local=False,
            tier_note="20 RPM / 50 RPD · picks live free model",
        ),
        ModelOption(
            provider="openrouter",
            model="nvidia/nemotron-3.5-super-vl:free",
            label="OpenRouter (Nemotron 3.5 VL :free)",
            supports_vision=True,
            supports_tools=True,
            is_local=False,
            tier_note="Free vision + agentic tools",
        ),
        ModelOption(
            provider="ollama",
            model=ollama_model,
            label=f"Local Ollama ({ollama_model})",
            supports_vision=False,
            supports_tools=True,
            is_local=True,
            tier_note="Runs on your PC (localhost:11434) · custom/QLoRA ready",
        ),
    ]

    result = []
    for opt in options:
        configured = is_provider_configured(opt.provider, cfg)
        result.append(opt.to_dict(configured=configured))
    return result


def is_provider_configured(provider: str, settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    p = (provider or "").lower().strip()
    if p == "gemini":
        return bool(cfg.gemini_api_key)
    if p == "groq":
        return bool(cfg.groq_api_key)
    if p == "openrouter":
        return bool(cfg.openrouter_api_key)
    if p == "ollama":
        return bool(cfg.ollama_enabled and cfg.ollama_base_url)
    return False


def get_openai_compat_config(provider: str, settings: Settings | None = None) -> tuple[str, str, dict[str, str]]:
    """Return (completions_url, api_key, extra_headers) for Groq, OpenRouter, or Ollama."""
    cfg = settings or get_settings()
    p = (provider or "").lower().strip()
    if p == "groq":
        return (
            cfg.groq_base_url.rstrip("/") + "/chat/completions",
            cfg.groq_api_key,
            {},
        )
    if p == "openrouter":
        return (
            cfg.openrouter_base_url.rstrip("/") + "/chat/completions",
            cfg.openrouter_api_key,
            {
                "HTTP-Referer": cfg.openrouter_site_url,
                "X-Title": "KAIROS",
            },
        )
    if p == "ollama":
        return (
            cfg.ollama_base_url.rstrip("/") + "/chat/completions",
            "ollama",
            {},
        )
    raise ValueError(f"Unsupported OpenAI-compatible provider: {provider}")


def build_failover_chain(
    *,
    requested_provider: str = "auto",
    requested_model: str | None = None,
    has_image: bool = False,
    settings: Settings | None = None,
) -> list[tuple[str, str]]:
    """Build ordered list of (provider, model) targets to try, filtering by keys & vision."""
    cfg = settings or get_settings()
    req_prov = (requested_provider or "auto").lower().strip()
    req_mod = (requested_model or "").strip() or None

    candidates: list[tuple[str, str]] = []

    if req_prov == "ollama":
        # When user explicitly chooses local Ollama, don't silently leak private prompts to cloud.
        return [("ollama", req_mod or cfg.ollama_model)]

    if req_prov != "auto" and req_mod:
        candidates.append((req_prov, req_mod))
    elif req_prov != "auto":
        default_map = {
            "gemini": cfg.gemini_model,
            "groq": cfg.groq_model,
            "openrouter": cfg.openrouter_model,
        }
        if req_prov in default_map:
            candidates.append((req_prov, default_map[req_prov]))

    # Add configured Gemini models (supports vision + tools)
    if cfg.gemini_api_key:
        candidates.append(("gemini", cfg.gemini_model))
        for fb in cfg.fallback_model_list:
            candidates.append(("gemini", fb))

    # Add Groq for text-only tasks (ultra-fast LPU failover)
    if cfg.groq_api_key and not has_image:
        candidates.append(("groq", cfg.groq_model))
        if cfg.groq_model != "openai/gpt-oss-20b":
            candidates.append(("groq", "openai/gpt-oss-20b"))

    # Add OpenRouter free router (supports both vision + tools when routing)
    if cfg.openrouter_api_key:
        candidates.append(("openrouter", cfg.openrouter_model))

    # Deduplicate while preserving order, keeping only configured providers
    deduped: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for prov, mod in candidates:
        key = (prov, mod)
        if key in seen:
            continue
        if not is_provider_configured(prov, cfg):
            continue
        if has_image and prov == "groq":
            continue
        seen.add(key)
        deduped.append(key)

    return deduped


def tool_declarations_to_openai(declarations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert KAIROS's TOOL_DECLARATIONS into OpenAI Chat Completions tool schemas."""
    converted = []
    for decl in declarations:
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": decl["name"],
                    "description": decl["description"],
                    "parameters": decl["parameters_json_schema"],
                },
            }
        )
    return converted


def parse_openai_sse_lines(lines: list[str] | Any) -> Generator[dict[str, Any], None, None]:
    """Parse SSE stream lines from an OpenAI-compatible /chat/completions endpoint.

    Yields:
      {"type": "token", "delta": "..."}
      {"type": "usage", "prompt_tokens": int, "completion_tokens": int, "total_tokens": int}
      {"type": "tool_calls", "calls": [{"id": ..., "name": ..., "args": {...}}]}
    """
    tool_buffers: dict[int, dict[str, str]] = {}

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith(":") or not line.startswith("data:"):
            continue
        payload_str = line[5:].strip()
        if payload_str == "[DONE]":
            break
        try:
            chunk = json.loads(payload_str)
        except json.JSONDecodeError:
            continue

        usage = chunk.get("usage")
        if isinstance(usage, dict):
            p_tok = int(usage.get("prompt_tokens") or 0)
            c_tok = int(usage.get("completion_tokens") or 0)
            t_tok = int(usage.get("total_tokens") or (p_tok + c_tok))
            yield {
                "type": "usage",
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            }

        choices = chunk.get("choices") or []
        if not choices:
            continue
        delta = choices[0].get("delta") or {}

        content_delta = delta.get("content")
        if content_delta:
            yield {"type": "token", "delta": str(content_delta)}

        delta_tools = delta.get("tool_calls") or []
        for dt in delta_tools:
            idx = int(dt.get("index", 0))
            buf = tool_buffers.setdefault(idx, {"id": "", "name": "", "arguments": ""})
            if dt.get("id"):
                buf["id"] = str(dt["id"])
            fn = dt.get("function") or {}
            if fn.get("name"):
                buf["name"] += str(fn["name"])
            if fn.get("arguments"):
                buf["arguments"] += str(fn["arguments"])

    if tool_buffers:
        calls = []
        for idx in sorted(tool_buffers):
            buf = tool_buffers[idx]
            raw_args = buf["arguments"].strip() or "{}"
            try:
                parsed_args = json.loads(raw_args)
                if not isinstance(parsed_args, dict):
                    parsed_args = {"_raw": parsed_args}
            except json.JSONDecodeError:
                parsed_args = {}
            calls.append(
                {
                    "id": buf["id"] or f"call_{idx}",
                    "name": buf["name"],
                    "args": parsed_args,
                    "raw_arguments": raw_args,
                }
            )
        yield {"type": "tool_calls", "calls": calls}


def call_openai_compat_stream(
    *,
    provider: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    temperature: float = 0.25,
    timeout_s: float = 60.0,
) -> Generator[dict[str, Any], None, None]:
    """Send a streaming Chat Completions request to Groq, OpenRouter, or local Ollama.

    Omits fields Groq rejects (logprobs, logit_bias, top_logprobs, messages[].name),
    keeps n=1, and uses temperature > 0.
    """
    url, api_key, extra_headers = get_openai_compat_config(provider)
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        **extra_headers,
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": True,
        "n": 1,
        "temperature": max(0.05, float(temperature)),
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    if provider != "ollama":
        body["stream_options"] = {"include_usage": True}

    with httpx.Client(timeout=timeout_s) as client:
        with client.stream("POST", url, headers=headers, json=body) as resp:
            if resp.status_code >= 400:
                err_body = resp.read().decode("utf-8", errors="ignore")[:320]
                raise RuntimeError(f"{provider.upper()} HTTP {resp.status_code}: {err_body}")
            yield from parse_openai_sse_lines(resp.iter_lines())
