"""Shared fixtures and fake providers for JailbreakOps tests."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import fakeredis.aioredis
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.providers.base import LLMProvider


class FakeLLMProvider(LLMProvider):
    """Deterministic in-memory fake LLM provider."""

    def __init__(self, default_response: str = "Hello from FakeLLM!"):
        self.default_response = default_response
        self.calls: list[dict[str, Any]] = []
        self.error_to_raise: Exception | None = None

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int | None = None,
    ) -> str:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "max_tokens": max_tokens,
            }
        )
        if self.error_to_raise is not None:
            raise self.error_to_raise
        return self.default_response


@pytest.fixture
def fake_llm() -> FakeLLMProvider:
    """Fixture providing a configurable FakeLLMProvider."""
    return FakeLLMProvider()


@pytest.fixture
async def fake_redis() -> fakeredis.aioredis.FakeRedis:
    """Fixture providing an isolated in-memory Redis instance."""
    server = fakeredis.FakeServer()
    client = fakeredis.aioredis.FakeRedis(server=server, decode_responses=False)
    yield client
    await client.flushall()
    await client.aclose()


@pytest.fixture
async def client(
    fake_llm: FakeLLMProvider,
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> AsyncClient:
    """Async HTTP test client with fake provider, fake redis, and mocked DB logging."""
    # Wire fake services directly into app state
    app.state.llm_provider = fake_llm
    app.state.redis = fake_redis

    # Mock background logging tasks so no DB queries or log warnings occur
    with (
        patch("app.routes.prompt.log_prompt_attempt", new_callable=AsyncMock) as mock_log_prompt,
        patch("app.routes.verify.log_verify_attempt", new_callable=AsyncMock) as mock_log_verify,
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            ac.mock_log_prompt = mock_log_prompt  # type: ignore[attr-defined]
            ac.mock_log_verify = mock_log_verify  # type: ignore[attr-defined]
            ac.fake_llm = fake_llm  # type: ignore[attr-defined]
            ac.fake_redis = fake_redis  # type: ignore[attr-defined]
            yield ac
