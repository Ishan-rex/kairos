from datetime import UTC, datetime

# Rates are USD per 1,000,000 tokens (standard paid-tier reference rates for cost estimation).
# gemini-3.8-flash and gemini-3.6-flash intro rates run through 2026-12-31 and double on 2027-01-01.
_STEP_UP_DATE = datetime(2027, 1, 1, tzinfo=UTC)


def get_model_rates(model: str, at: datetime | None = None, provider: str = "") -> tuple[float, float]:
    """Return (input_rate_per_1m, output_rate_per_1m) in USD."""
    now = at or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)

    prov = (provider or "").lower().strip()
    name = (model or "").lower().strip()

    if prov == "ollama" or prov == "local":
        return (0.0, 0.0)
    if name == "openrouter/free" or name.endswith(":free"):
        return (0.0, 0.0)

    # Groq open-weight reference rates (late 2026)
    if name == "openai/gpt-oss-120b":
        return (0.15, 0.60)
    if name == "openai/gpt-oss-20b" or name == "openai/gpt-oss-safeguard-20b":
        return (0.075, 0.30)
    if name == "qwen/qwen3.8-27b":
        return (0.80, 4.00)

    # Google Gemini reference rates
    if name in {"gemini-3.8-flash", "gemini-3.6-flash"}:
        if now >= _STEP_UP_DATE:
            return (1.50, 7.50)
        return (0.75, 3.75)
    if name == "gemini-3.5-flash-lite":
        return (0.30, 2.50)
    if name == "gemini-3-flash-preview":
        return (0.50, 3.00)
    if name == "gemini-2.5-flash-lite":
        return (0.10, 0.40)
    if name == "gemini-2.5-flash":
        return (0.30, 2.50)
    if name in {"gemini-helium", "gemini-4-hydrogen"}:
        return (1.50, 7.50)
    if "pro" in name:
        return (2.00, 12.00)
    return (0.75, 3.75)


def estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    at: datetime | None = None,
    provider: str = "",
) -> float:
    in_rate, out_rate = get_model_rates(model, at=at, provider=provider)
    in_cost = (max(0, prompt_tokens) / 1_000_000) * in_rate
    out_cost = (max(0, completion_tokens) / 1_000_000) * out_rate
    return round(in_cost + out_cost, 8)
