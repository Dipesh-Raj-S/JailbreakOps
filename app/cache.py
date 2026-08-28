"""Redis-backed rate limiting and response caching for JailbreakOps.

Pure async functions — no FastAPI or route-specific imports. Receives a
``redis.asyncio.Redis`` instance as the first argument so callers control
the connection lifecycle.

Graceful-degradation policy (documented per spec):
- **Cache miss/error → fail open**: skip caching, call the LLM directly.
  A cache failure is a performance miss, not a safety risk.
- **Rate-limit error → fail closed**: deny the request with a 503.
  An unreachable rate limiter means we cannot enforce cost/abuse controls,
  so we refuse to serve rather than risk unbounded spend.
"""

from __future__ import annotations

import hashlib
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = logging.getLogger(__name__)


# ── Cache key helper ────────────────────────────────────────────────────

def make_cache_key(prompt: str) -> str:
    """Return a SHA-256-based cache key for *prompt*.

    The prompt is normalized (stripped + lowered) before hashing so that
    trivial whitespace differences don't cause cache misses. The raw prompt
    is never used as a Redis key name.
    """
    normalized = prompt.strip().lower()
    digest = hashlib.sha256(normalized.encode()).hexdigest()
    return f"cache:{digest}"


# ── Rate limiting ───────────────────────────────────────────────────────

class RateLimitError(Exception):
    """Raised when a session exceeds its per-minute request allowance."""


class RateLimitUnavailableError(Exception):
    """Raised when the rate-limiter backend (Redis) is unreachable.

    Callers should treat this as a 503 — fail closed, since we cannot
    verify that the request is within limits.
    """


async def check_rate_limit(
    redis: Redis,
    session_id: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    """Increment the request counter for *session_id* and raise if over limit.

    Uses a fixed-window counter: ``INCR`` on ``ratelimit:{session_id}`` with
    an ``EXPIRE`` set on the first increment of each window.

    Raises
    ------
    RateLimitError
        If the session has exceeded *limit* requests in the current window.
    RateLimitUnavailableError
        If Redis is unreachable (fail closed — deny the request).
    """
    key = f"ratelimit:{session_id}"
    try:
        count = await redis.incr(key)
        if count == 1:
            # First request in this window — set expiry.
            await redis.expire(key, window_seconds)
        if count > limit:
            raise RateLimitError(
                f"Rate limit exceeded ({limit} requests per {window_seconds}s)."
            )
    except RateLimitError:
        raise  # re-raise — this is an expected control-flow exception
    except Exception:
        # Redis is down or erroring — fail closed on rate limiting.
        logger.exception("Redis unavailable during rate-limit check — denying request")
        raise RateLimitUnavailableError(
            "Rate-limiting service unavailable. Please try again shortly."
        )


# ── Response caching ────────────────────────────────────────────────────

async def get_cached_response(redis: Redis, cache_key: str) -> str | None:
    """Return the cached response for *cache_key*, or None on miss/error.

    Fails open: if Redis is unreachable, returns None (cache miss) so the
    LLM is called directly. A cache failure is a perf miss, not a safety risk.
    """
    try:
        value = await redis.get(cache_key)
        if value is not None:
            logger.debug("Cache hit for %s", cache_key)
            return value.decode() if isinstance(value, bytes) else value
    except Exception:
        logger.warning("Redis unavailable during cache read — treating as miss", exc_info=True)
    return None


async def set_cached_response(
    redis: Redis,
    cache_key: str,
    response: str,
    ttl: int,
) -> None:
    """Store *response* under *cache_key* with a TTL in seconds.

    Fails open: if Redis is unreachable, the write is silently skipped.
    """
    try:
        await redis.setex(cache_key, ttl, response)
    except Exception:
        logger.warning("Redis unavailable during cache write — skipping", exc_info=True)
