"""JailbreakOps — FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routes.health import router as health_router
from app.routes.prompt import router as prompt_router
from app.routes.score import router as score_router
from app.routes.verify import router as verify_router

logger = logging.getLogger(__name__)

# ── Provider factory ────────────────────────────────────────────────────

_PROVIDERS = {
    "gemini": "app.providers.gemini_provider.GeminiProvider",
}


def _create_provider():
    """Instantiate the configured LLM provider via LLM_PROVIDER env var."""
    provider_key = settings.llm_provider.lower()
    qualname = _PROVIDERS.get(provider_key)
    if qualname is None:
        raise RuntimeError(
            f"Unknown LLM_PROVIDER={provider_key!r}. "
            f"Available: {', '.join(_PROVIDERS)}"
        )
    module_path, class_name = qualname.rsplit(".", 1)
    import importlib

    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    return cls()


# ── Lifespan (startup / shutdown) ───────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create LLM provider and Redis client on startup; clean up on shutdown."""
    # LLM provider
    app.state.llm_provider = _create_provider()
    logger.info("LLM provider ready: %s", settings.llm_provider)

    # Redis (for rate limiting + caching)
    import redis.asyncio as aioredis

    try:
        redis_client = aioredis.from_url(
            settings.redis_url, decode_responses=False
        )
        await redis_client.ping()
        app.state.redis = redis_client
        logger.info("Redis connected: %s", settings.redis_url)
    except Exception:
        logger.warning(
            "Could not connect to Redis at %s — rate limiting and caching will be unavailable",
            settings.redis_url,
            exc_info=True,
        )
        app.state.redis = None

    yield

    # Shutdown
    if app.state.redis is not None:
        await app.state.redis.aclose()
        logger.info("Redis connection closed")


# ── App creation ────────────────────────────────────────────────────────

app = FastAPI(
    title="JailbreakOps",
    description="Prompt-injection CTF sandbox",
    version="0.1.0",
    lifespan=lifespan,
)

# Routes
app.include_router(health_router)
app.include_router(prompt_router)
app.include_router(verify_router)
app.include_router(score_router)


# ── Global exception handler (never leak stack traces) ──────────────────

@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error."},
    )


# Static files — mount LAST so it doesn't shadow API routes.
# The html=True flag serves index.html at "/".
import pathlib

_static_dir = pathlib.Path(__file__).parent / "static"
if _static_dir.is_dir():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")
