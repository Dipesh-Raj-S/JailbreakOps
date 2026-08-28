"""Redis-backed scoring for JailbreakOps CTF levels.

Pure functions plus async Redis-backed layer — no FastAPI or route-specific
imports. Same pattern as ``cache.py``.

Redis data model per session:
- ``solved:{session_id}``  → Redis SET of level numbers (ints) already solved
- ``score:{session_id}``   → Redis string holding the cumulative score (int)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = logging.getLogger(__name__)


# ── Pure functions (no Redis) ───────────────────────────────────────────

def verify_flag(submitted: str, secret: str) -> bool:
    """Return True if *submitted* matches *secret* (case-insensitive, stripped).

    Participants will paste flags with stray whitespace, so normalize first.
    """
    return submitted.strip().lower() == secret.strip().lower()


# ── Redis-backed scoring ───────────────────────────────────────────────

class ScoringUnavailableError(Exception):
    """Raised when the scoring backend (Redis) is unreachable.

    Callers should treat this as a 503 — scoring is trust-sensitive,
    don't guess at scores when Redis is down.
    """


async def award_points(
    redis: Redis,
    session_id: str,
    level: int,
    points: int,
) -> dict:
    """Award *points* for solving *level*, idempotent per session.

    If the level was already solved for this session the score is unchanged.

    Returns
    -------
    dict
        ``{"score": int, "solved_levels": list[int]}``
    """
    solved_key = f"solved:{session_id}"
    score_key = f"score:{session_id}"

    try:
        # SADD returns 1 if the member was added (new solve), 0 if already present.
        added = await redis.sadd(solved_key, str(level))

        if added:
            await redis.incrby(score_key, points)

        score = await redis.get(score_key)
        solved_raw = await redis.smembers(solved_key)

        return {
            "score": int(score) if score else 0,
            "solved_levels": sorted(int(v) for v in solved_raw),
        }
    except Exception:
        logger.exception("Redis unavailable during scoring — denying request")
        raise ScoringUnavailableError(
            "Scoring service unavailable. Please try again shortly."
        )


async def get_score(redis: Redis, session_id: str) -> dict:
    """Return current score and solved levels for a session.

    Returns
    -------
    dict
        ``{"score": int, "solved_levels": list[int]}``
    """
    try:
        score_key = f"score:{session_id}"
        solved_key = f"solved:{session_id}"

        score = await redis.get(score_key)
        solved_raw = await redis.smembers(solved_key)

        return {
            "score": int(score) if score else 0,
            "solved_levels": sorted(int(v) for v in solved_raw),
        }
    except Exception:
        logger.exception("Redis unavailable during score lookup — denying request")
        raise ScoringUnavailableError(
            "Scoring service unavailable. Please try again shortly."
        )
