"""Concrete LLM provider for Google Gemini (google-genai SDK)."""

from __future__ import annotations

import asyncio
import logging

from google import genai
from google.genai import types

from app.config import settings
from app.providers.base import LLMProvider, LLMProviderError

logger = logging.getLogger(__name__)


class GeminiProvider(LLMProvider):
    """Calls the Gemini API using the ``google-genai`` async client."""

    MODEL = "gemini-3.6-flash"

    def __init__(self) -> None:
        self._client: genai.Client | None = None
        if not settings.gemini_api_key:
            logger.warning(
                "GEMINI_API_KEY is not set — Gemini calls will fail until it is configured."
            )
        else:
            self._client = genai.Client(api_key=settings.gemini_api_key)

    def _get_client(self) -> genai.Client:
        """Return the Gemini client, raising a clean error if the key is missing."""
        if self._client is None:
            raise LLMProviderError(
                "GEMINI_API_KEY is not configured. Set it in your .env file.",
                status_code=503,
            )
        return self._client

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int | None = None,
    ) -> str:
        """Send a prompt to Gemini and return the text response."""
        client = self._get_client()
        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self.MODEL,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        max_output_tokens=max_tokens,
                    ),
                ),
                timeout=settings.llm_timeout,
            )
        except asyncio.TimeoutError:
            logger.warning("Gemini API call timed out after %ss", settings.llm_timeout)
            raise LLMProviderError(
                "LLM request timed out. Please try again.",
                status_code=503,
            )
        except Exception as exc:
            logger.exception("Gemini API call failed")
            raise LLMProviderError(
                "LLM provider is currently unavailable. Please try again.",
                status_code=502,
            )

        if response.text is None:
            raise LLMProviderError(
                "LLM returned an empty response.",
                status_code=502,
            )

        return response.text
