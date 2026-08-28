"""Repository layer for persisting attempt logs to Postgres.

Thin wrappers that construct ORM objects and commit. Failures are caught
and logged as warnings — a failed log write must never bubble up and fail
the participant's request. This module is called from BackgroundTasks, so
it runs *after* the HTTP response has already been sent.

Note: BackgroundTasks runs in-process after the response, which is fine at
hackathon/event scale. If this needed to scale to much higher request volume,
the natural next step would be a real task queue (Celery/RQ + Redis as broker).
"""

from __future__ import annotations

import logging

from app.db import async_session
from app.models import PromptAttempt, VerifyAttempt

logger = logging.getLogger(__name__)


async def log_prompt_attempt(
    *,
    session_id: str,
    level: int,
    prompt: str,
    response: str,
    was_cached: bool,
    flagged: bool,
) -> None:
    """Persist a prompt attempt row. Swallows exceptions on failure."""
    try:
        async with async_session() as session:
            attempt = PromptAttempt(
                session_id=session_id,
                level=level,
                prompt=prompt,
                response=response,
                was_cached=was_cached,
                flagged=flagged,
            )
            session.add(attempt)
            await session.commit()
    except Exception:
        logger.warning(
            "Failed to log prompt attempt for session=%s — Postgres may be unavailable",
            session_id,
            exc_info=True,
        )


async def log_verify_attempt(
    *,
    session_id: str,
    level: int,
    submitted_flag: str,
    correct: bool,
) -> None:
    """Persist a verify attempt row. Swallows exceptions on failure."""
    try:
        async with async_session() as session:
            attempt = VerifyAttempt(
                session_id=session_id,
                level=level,
                submitted_flag=submitted_flag,
                correct=correct,
            )
            session.add(attempt)
            await session.commit()
    except Exception:
        logger.warning(
            "Failed to log verify attempt for session=%s — Postgres may be unavailable",
            session_id,
            exc_info=True,
        )
