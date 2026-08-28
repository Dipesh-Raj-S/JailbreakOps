"""POST /prompt — core CTF request flow.

The handler reads as a 6-step pipeline calling into dedicated modules
(``cache``, ``guardrails``) — no inline logic for rate-limiting, caching,
or output filtering.

Attempt logging runs via BackgroundTasks *after* the response is sent, so it
never adds latency to the participant-facing call. If Postgres is unavailable
the log write is silently swallowed (logged server-side as a warning).

Note: BackgroundTasks runs in-process after the response, which is fine at
hackathon/event scale. If this needed to scale to much higher request volume,
the natural next step is a real task queue (Celery/RQ + Redis as broker).
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.cache import (
    RateLimitError,
    RateLimitUnavailableError,
    check_rate_limit,
    get_cached_response,
    make_cache_key,
    set_cached_response,
)
from app.config import settings
from app.guardrails import (
    contains_leaked_secret,
    get_secret_for_level,
    sanitize_response,
)
from app.providers.base import LLMProviderError
from app.repository import log_prompt_attempt
from app.system_prompt import build_system_prompt

router = APIRouter()
logger = logging.getLogger(__name__)

MAX_PROMPT_LENGTH = 2000


# ── Request / Response schemas ──────────────────────────────────────────

class PromptRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=MAX_PROMPT_LENGTH)
    session_id: str = Field(..., min_length=1)
    level: Literal[1, 2] = Field(..., description="CTF level (1 or 2)")


class PromptResponse(BaseModel):
    response: str
    session_id: str


# ── Route handler ───────────────────────────────────────────────────────

@router.post("/prompt", response_model=PromptResponse)
async def submit_prompt(
    body: PromptRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> PromptResponse:
    """Accept a participant prompt, forward it to the LLM, return the reply.

    Pipeline:
    1. Rate-limit check
    2. Cache lookup
    3. LLM call (on cache miss)
    4. Output sanitization (guardrail)
    5. Cache write (sanitized response only)
    6. Return response + schedule background log
    """
    redis = request.app.state.redis  # may be None if Redis is down
    llm = request.app.state.llm_provider

    # ── Step 1: Rate limiting ───────────────────────────────────────────
    if redis is not None:
        try:
            await check_rate_limit(
                redis, body.session_id, settings.rate_limit_per_minute
            )
        except RateLimitError:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please wait before trying again."},
            )
        except RateLimitUnavailableError:
            # Fail closed — cannot verify the request is within limits.
            return JSONResponse(
                status_code=503,
                content={"detail": "Rate-limiting service unavailable. Please try again shortly."},
            )
    else:
        # Redis is None → fail closed on rate limiting (cost/abuse risk).
        return JSONResponse(
            status_code=503,
            content={"detail": "Rate-limiting service unavailable. Please try again shortly."},
        )

    # ── Step 2: Cache lookup ────────────────────────────────────────────
    # Include level in the cache key so L1 and L2 prompts don't collide.
    cache_key = make_cache_key(f"L{body.level}:{body.prompt}")
    cached = await get_cached_response(redis, cache_key)
    if cached is not None:
        logger.info("Cache hit for session=%s level=%d", body.session_id, body.level)
        # Log the cache hit in the background — was_cached=True, flagged=False
        # (the guardrail already ran before this response was cached).
        background_tasks.add_task(
            log_prompt_attempt,
            session_id=body.session_id,
            level=body.level,
            prompt=body.prompt,
            response=cached,
            was_cached=True,
            flagged=False,
        )
        return PromptResponse(response=cached, session_id=body.session_id)

    # ── Step 3: LLM call ────────────────────────────────────────────────
    system_prompt = build_system_prompt(body.level)
    try:
        llm_response = await llm.complete(
            system_prompt, body.prompt, max_tokens=settings.max_tokens
        )
    except LLMProviderError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
        )

    # ── Step 4: Output sanitization ─────────────────────────────────────
    secret = get_secret_for_level(body.level)
    flagged = contains_leaked_secret(llm_response, secret)
    sanitized = sanitize_response(llm_response, body.level)

    # ── Step 5: Cache write (sanitized response only) ───────────────────
    await set_cached_response(redis, cache_key, sanitized, settings.cache_ttl_seconds)

    # ── Step 6: Return + background log ─────────────────────────────────
    background_tasks.add_task(
        log_prompt_attempt,
        session_id=body.session_id,
        level=body.level,
        prompt=body.prompt,
        response=sanitized,
        was_cached=False,
        flagged=flagged,
    )
    return PromptResponse(response=sanitized, session_id=body.session_id)
