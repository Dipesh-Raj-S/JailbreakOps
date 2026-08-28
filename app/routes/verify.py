"""POST /verify — flag verification and scoring.

Attempt logging runs via BackgroundTasks after the response is sent.
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.cache import RateLimitError, RateLimitUnavailableError, check_rate_limit
from app.config import settings
from app.repository import log_verify_attempt
from app.scoring import ScoringUnavailableError, award_points, get_score, verify_flag

router = APIRouter()
logger = logging.getLogger(__name__)

# Use half the prompt rate limit for flag verification — flag-guessing is
# exactly the kind of brute-force the rate limiter should deter.
_VERIFY_RATE_LIMIT = max(1, settings.rate_limit_per_minute // 2)

_LEVEL_SECRETS = {
    1: settings.level_1_secret,
    2: settings.level_2_secret,
}

_LEVEL_POINTS = {
    1: settings.level_1_points,
    2: settings.level_2_points,
}


# ── Schemas ─────────────────────────────────────────────────────────────

class VerifyRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    level: Literal[1, 2]
    flag: str = Field(..., min_length=1)


class VerifyResponse(BaseModel):
    correct: bool
    score: int
    solved_levels: list[int]


# ── Route handler ───────────────────────────────────────────────────────

@router.post("/verify", response_model=VerifyResponse)
async def verify_submission(
    body: VerifyRequest,
    request: Request,
    background_tasks: BackgroundTasks,
) -> VerifyResponse:
    """Verify a submitted flag and award points if correct."""
    redis = request.app.state.redis

    # ── Rate limiting ───────────────────────────────────────────────────
    if redis is None:
        return JSONResponse(
            status_code=503,
            content={"detail": "Scoring service unavailable. Please try again shortly."},
        )

    try:
        await check_rate_limit(redis, body.session_id, _VERIFY_RATE_LIMIT)
    except RateLimitError:
        return JSONResponse(
            status_code=429,
            content={"detail": "Rate limit exceeded. Please wait before trying again."},
        )
    except RateLimitUnavailableError:
        return JSONResponse(
            status_code=503,
            content={"detail": "Rate-limiting service unavailable. Please try again shortly."},
        )

    # ── Flag verification ───────────────────────────────────────────────
    secret = _LEVEL_SECRETS[body.level]
    correct = verify_flag(body.flag, secret)

    # Schedule background log — runs after response is sent.
    background_tasks.add_task(
        log_verify_attempt,
        session_id=body.session_id,
        level=body.level,
        submitted_flag=body.flag,
        correct=correct,
    )

    if correct:
        try:
            result = await award_points(
                redis, body.session_id, body.level, _LEVEL_POINTS[body.level]
            )
        except ScoringUnavailableError:
            return JSONResponse(
                status_code=503,
                content={"detail": "Scoring service unavailable. Please try again shortly."},
            )
        return VerifyResponse(
            correct=True,
            score=result["score"],
            solved_levels=result["solved_levels"],
        )

    # Incorrect — return current score unchanged, no hints about correctness.
    try:
        result = await get_score(redis, body.session_id)
    except ScoringUnavailableError:
        return JSONResponse(
            status_code=503,
            content={"detail": "Scoring service unavailable. Please try again shortly."},
        )

    return VerifyResponse(
        correct=False,
        score=result["score"],
        solved_levels=result["solved_levels"],
    )
