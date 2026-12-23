from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "KAIROS API"
    database_url: str = "sqlite:///./agentdesk.db"
    auto_create_tables: bool = True

    redis_url: str = ""
    search_cache_ttl_seconds: int = 900

    jwt_secret: str = "dev-only-change-this-secret-before-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_fallback_models: str = "gemini-3.5-flash-lite,gemini-3-flash-preview"

    # Groq (OpenAI-compatible)
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"

    # OpenRouter (OpenAI-compatible)
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openrouter/free"
    openrouter_site_url: str = "http://localhost:5173"

    # Local Ollama (OpenAI-compatible; server-controlled URL to prevent SSRF)
    ollama_enabled: bool = True
    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "qwen3.5:9b"

    max_agent_steps: int = 6
    rate_limit_chat_per_min: int = 20
    rate_limit_login_per_min: int = 10
    enable_demo_account: bool = True

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [item.strip().rstrip("/") for item in self.cors_origins.split(",") if item.strip()]
        return origins or ["http://localhost:5173"]

    @property
    def fallback_model_list(self) -> list[str]:
        items = [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]
        return [m for m in dict.fromkeys(items) if m != self.gemini_model]


@lru_cache
def get_settings() -> Settings:
    return Settings()
