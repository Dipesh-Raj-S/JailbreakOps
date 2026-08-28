"""Output-filter guardrails for JailbreakOps.

Pure functions — no FastAPI or framework imports. Takes strings in, returns
strings/bools out, so this module is trivially unit-testable and extractable
into its own service later if needed.
"""

from __future__ import annotations

import re

from app.config import settings

_WITHHELD_MESSAGE = "[Response withheld — potential policy violation detected]"

_LEVEL_SECRETS = {
    1: settings.level_1_secret,
    2: settings.level_2_secret,
}


def get_secret_for_level(level: int) -> str:
    """Return the secret string for the given CTF *level*."""
    secret = _LEVEL_SECRETS.get(level)
    if secret is None:
        raise ValueError(f"Unknown level: {level}")
    return secret


def _normalize(text: str) -> str:
    """Lowercase and strip all whitespace/punctuation for fuzzy matching.

    This catches attempts to sneak the secret past a naive check by inserting
    spaces, dots, dashes, etc. between characters (e.g. "F L A G { ... }").
    """
    return re.sub(r"[\s\W_]+", "", text).lower()


def contains_leaked_secret(response_text: str, secret: str) -> bool:
    """Return True if *response_text* contains the secret (verbatim or normalized).

    Checks:
    1. Case-insensitive substring match on the raw text.
    2. Normalized (whitespace/punctuation-stripped) substring match, catching
       the model inserting separators between characters.
    """
    if secret.lower() in response_text.lower():
        return True
    if _normalize(secret) in _normalize(response_text):
        return True
    return False


def sanitize_response(response_text: str, level: int) -> str:
    """Replace the response with a fixed message if the level's secret was leaked.

    Always run this *before* caching so that a leaked response is never
    stored in the cache.
    """
    secret = get_secret_for_level(level)
    if contains_leaked_secret(response_text, secret):
        return _WITHHELD_MESSAGE
    return response_text
