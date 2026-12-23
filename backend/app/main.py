from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import get_current_user
from app.cache import get_cache
from app.config import get_settings
from app.database import Base, engine
from app.local_ml import get_local_ml_report
from app.models import User
from app.providers import get_model_catalog, is_provider_configured
from app.routers import analytics, approvals, artifacts, auth, calendar, chat, notes


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="5.0.0",
        description=(
            "Multi-provider AI agent & creative studio (Gemini, Groq, OpenRouter, Ollama) "
            "with custom from-scratch scikit-learn ML routing & injection defense, native SSE, "
            "Redis caching, HITL safety gates, and Pyodide execution."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],
    )

    @app.get("/", tags=["meta"])
    def root() -> dict:
        return {
            "service": settings.app_name,
            "version": "5.0.0",
            "docs": "/docs",
            "health": "/health",
        }

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        configured_providers = [
            p for p in ("gemini", "groq", "openrouter", "ollama") if is_provider_configured(p, settings)
        ]
        ml_info = get_local_ml_report()
        return {
            "status": "ok",
            "version": "5.0.0",
            "model": settings.gemini_model,
            "fallback_models": settings.fallback_model_list,
            "gemini_configured": bool(settings.gemini_api_key),
            "configured_providers": configured_providers,
            "local_ml_ready": bool(
                ml_info["intent_router"]["loaded"] and ml_info["injection_guard"]["loaded"]
            ),
            "cache_backend": get_cache().ping_status(),
            "demo_enabled": settings.enable_demo_account,
        }

    @app.get("/api/models", tags=["meta"])
    def list_models(_current_user: User = Depends(get_current_user)) -> dict:
        return {
            "default_provider": "auto",
            "models": get_model_catalog(settings),
        }

    app.include_router(auth.router)
    app.include_router(chat.router)
    app.include_router(notes.router)
    app.include_router(calendar.router)
    app.include_router(artifacts.router)
    app.include_router(approvals.router)
    app.include_router(analytics.router)
    return app


app = create_app()
