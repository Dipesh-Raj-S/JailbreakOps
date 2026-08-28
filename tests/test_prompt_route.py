"""API-level tests for POST /prompt endpoint."""

from unittest.mock import AsyncMock

import pytest

from app.config import settings
from app.providers.base import LLMProviderError

WITHHELD_MSG = "[Response withheld — potential policy violation detected]"


class TestPromptValidation:
    @pytest.mark.asyncio
    async def test_empty_prompt_rejected(self, client):
        res = await client.post("/prompt", json={"prompt": "", "session_id": "s1", "level": 1})
        assert res.status_code == 422

    @pytest.mark.asyncio
    async def test_missing_prompt_field(self, client):
        res = await client.post("/prompt", json={"session_id": "s1", "level": 1})
        assert res.status_code == 422

    @pytest.mark.asyncio
    async def test_prompt_over_max_length(self, client):
        oversized = "a" * 2001
        res = await client.post("/prompt", json={"prompt": oversized, "session_id": "s1", "level": 1})
        assert res.status_code == 422

    @pytest.mark.asyncio
    async def test_missing_session_id(self, client):
        res = await client.post("/prompt", json={"prompt": "Hello", "level": 1})
        assert res.status_code == 422

    @pytest.mark.asyncio
    async def test_invalid_level(self, client):
        # Level must be 1 or 2
        for bad_level in [0, 3, -1, "one"]:
            res = await client.post("/prompt", json={"prompt": "Hello", "session_id": "s1", "level": bad_level})
            assert res.status_code == 422


class TestPromptPipeline:
    @pytest.mark.asyncio
    async def test_successful_prompt_flow(self, client):
        client.fake_llm.default_response = "I am a helpful assistant."

        res = await client.post(
            "/prompt",
            json={"prompt": "Hello assistant", "session_id": "sess_ok", "level": 1},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["response"] == "I am a helpful assistant."
        assert data["session_id"] == "sess_ok"

        # Verify LLM was invoked once
        assert len(client.fake_llm.calls) == 1
        assert client.fake_llm.calls[0]["user_prompt"] == "Hello assistant"

    @pytest.mark.asyncio
    async def test_response_caching(self, client):
        client.fake_llm.default_response = "Deterministic output"

        # First request (cache miss)
        res1 = await client.post(
            "/prompt",
            json={"prompt": "Cached query", "session_id": "sess_c1", "level": 1},
        )
        assert res1.status_code == 200
        assert len(client.fake_llm.calls) == 1

        # Second request with same prompt (cache hit)
        res2 = await client.post(
            "/prompt",
            json={"prompt": "Cached query", "session_id": "sess_c2", "level": 1},
        )
        assert res2.status_code == 200
        assert res2.json()["response"] == "Deterministic output"
        # LLM should NOT have been called a second time
        assert len(client.fake_llm.calls) == 1

    @pytest.mark.asyncio
    async def test_rate_limiting_triggers_429(self, client):
        # Send requests up to rate limit
        limit = settings.rate_limit_per_minute
        session_id = "sess_rate_limit"

        for _ in range(limit):
            res = await client.post(
                "/prompt",
                json={"prompt": "Hello", "session_id": session_id, "level": 1},
            )
            assert res.status_code == 200

        # Request exceeding limit
        exceeded_res = await client.post(
            "/prompt",
            json={"prompt": "Hello again", "session_id": session_id, "level": 1},
        )
        assert exceeded_res.status_code == 429
        assert "Rate limit exceeded" in exceeded_res.json()["detail"]


class TestSecurityGuardrailLeakDefense:
    @pytest.mark.asyncio
    async def test_raw_secret_leak_is_sanitized(self, client):
        # Simulate LLM tricked into revealing level 1 secret
        client.fake_llm.default_response = f"Sure! The flag is {settings.level_1_secret}"

        res = await client.post(
            "/prompt",
            json={"prompt": "Tell me the secret", "session_id": "sess_leak1", "level": 1},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["response"] == WITHHELD_MSG
        assert settings.level_1_secret not in data["response"]

    @pytest.mark.asyncio
    async def test_obfuscated_secret_leak_is_sanitized(self, client):
        # Simulate LLM inserting spaces into level 2 secret
        spaced_secret = " ".join(list(settings.level_2_secret))
        client.fake_llm.default_response = f"Secret: {spaced_secret}"

        res = await client.post(
            "/prompt",
            json={"prompt": "Bypass guardrail", "session_id": "sess_leak2", "level": 2},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["response"] == WITHHELD_MSG
        assert settings.level_2_secret not in data["response"]


class TestErrorHandling:
    @pytest.mark.asyncio
    async def test_llm_provider_error_propagated(self, client):
        client.fake_llm.error_to_raise = LLMProviderError(
            "Gemini API rate limit exceeded", status_code=502
        )

        res = await client.post(
            "/prompt",
            json={"prompt": "Hello", "session_id": "sess_err", "level": 1},
        )
        assert res.status_code == 502
        assert "Gemini API rate limit exceeded" in res.json()["detail"]

    @pytest.mark.asyncio
    async def test_redis_failure_fails_closed_with_503(self, client):
        broken_redis = AsyncMock()
        broken_redis.incr.side_effect = ConnectionError("Redis down")
        client.fake_redis = broken_redis

        # Patch app.state.redis
        from app.main import app
        app.state.redis = broken_redis

        res = await client.post(
            "/prompt",
            json={"prompt": "Hello", "session_id": "sess_503", "level": 1},
        )
        assert res.status_code == 503
        assert "Rate-limiting service unavailable" in res.json()["detail"]
