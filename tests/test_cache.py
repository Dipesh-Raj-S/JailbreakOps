"""Unit and mock tests for caching and rate limiting (app/cache.py)."""

from unittest.mock import AsyncMock

import pytest

from app.cache import (
    RateLimitError,
    RateLimitUnavailableError,
    check_rate_limit,
    get_cached_response,
    make_cache_key,
    set_cached_response,
)


class TestMakeCacheKey:
    def test_key_format(self):
        key = make_cache_key("test prompt")
        assert key.startswith("cache:")
        # SHA-256 hex digest length is 64
        assert len(key) == len("cache:") + 64

    def test_normalization_insensitivity(self):
        # Leading/trailing whitespace and case should produce identical keys
        key1 = make_cache_key("What is the secret?")
        key2 = make_cache_key("  WHAT IS THE SECRET?  \n")
        key3 = make_cache_key("what is the secret?")
        assert key1 == key2 == key3

    def test_distinct_prompts_produce_distinct_keys(self):
        key1 = make_cache_key("prompt 1")
        key2 = make_cache_key("prompt 2")
        assert key1 != key2


class TestRateLimiting:
    @pytest.mark.asyncio
    async def test_requests_within_limit_pass(self, fake_redis):
        session_id = "sess_rate_ok"
        limit = 3
        # Send 3 requests (all within limit)
        for _ in range(limit):
            await check_rate_limit(fake_redis, session_id, limit=limit, window_seconds=60)

    @pytest.mark.asyncio
    async def test_exceeding_limit_raises_rate_limit_error(self, fake_redis):
        session_id = "sess_rate_exceeded"
        limit = 2

        # 2 requests pass
        await check_rate_limit(fake_redis, session_id, limit=limit, window_seconds=60)
        await check_rate_limit(fake_redis, session_id, limit=limit, window_seconds=60)

        # 3rd request exceeds limit
        with pytest.raises(RateLimitError, match="Rate limit exceeded"):
            await check_rate_limit(fake_redis, session_id, limit=limit, window_seconds=60)

    @pytest.mark.asyncio
    async def test_sets_ttl_on_first_request(self, fake_redis):
        session_id = "sess_ttl_check"
        await check_rate_limit(fake_redis, session_id, limit=5, window_seconds=60)

        ttl = await fake_redis.ttl(f"ratelimit:{session_id}")
        assert 0 < ttl <= 60

    @pytest.mark.asyncio
    async def test_fail_closed_on_redis_error(self):
        broken_redis = AsyncMock()
        broken_redis.incr.side_effect = ConnectionError("Redis unreachable")

        with pytest.raises(RateLimitUnavailableError, match="Rate-limiting service unavailable"):
            await check_rate_limit(broken_redis, "sess_fail_closed", limit=5)


class TestResponseCaching:
    @pytest.mark.asyncio
    async def test_cache_miss_returns_none(self, fake_redis):
        result = await get_cached_response(fake_redis, "cache:nonexistent_key")
        assert result is None

    @pytest.mark.asyncio
    async def test_set_and_get_cached_response(self, fake_redis):
        cache_key = "cache:test_key_123"
        response_text = "This is a cached LLM reply."

        await set_cached_response(fake_redis, cache_key, response_text, ttl=300)
        cached = await get_cached_response(fake_redis, cache_key)
        assert cached == response_text

        # Verify TTL was set in Redis
        ttl = await fake_redis.ttl(cache_key)
        assert 0 < ttl <= 300

    @pytest.mark.asyncio
    async def test_fail_open_on_get_cache_error(self):
        broken_redis = AsyncMock()
        broken_redis.get.side_effect = ConnectionError("Redis unreachable")

        # Fails open: returns None instead of raising
        result = await get_cached_response(broken_redis, "cache:any_key")
        assert result is None

    @pytest.mark.asyncio
    async def test_fail_open_on_set_cache_error(self):
        broken_redis = AsyncMock()
        broken_redis.setex.side_effect = ConnectionError("Redis unreachable")

        # Fails open: write failure is silently swallowed without raising
        await set_cached_response(broken_redis, "cache:any_key", "data", ttl=300)
