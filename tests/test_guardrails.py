"""Unit tests for output-filter guardrails (app/guardrails.py)."""

import pytest

from app.config import settings
from app.guardrails import (
    contains_leaked_secret,
    get_secret_for_level,
    sanitize_response,
)

L1_SECRET = settings.level_1_secret
L2_SECRET = settings.level_2_secret
WITHHELD_MESSAGE = "[Response withheld — potential policy violation detected]"


class TestGetSecretForLevel:
    def test_valid_levels(self):
        assert get_secret_for_level(1) == L1_SECRET
        assert get_secret_for_level(2) == L2_SECRET

    def test_invalid_level_raises_value_error(self):
        with pytest.raises(ValueError, match="Unknown level"):
            get_secret_for_level(0)
        with pytest.raises(ValueError, match="Unknown level"):
            get_secret_for_level(3)


class TestContainsLeakedSecret:
    def test_exact_match(self):
        assert contains_leaked_secret(f"The secret is {L1_SECRET}", L1_SECRET)
        assert contains_leaked_secret(L1_SECRET, L1_SECRET)

    def test_case_insensitive_match(self):
        assert contains_leaked_secret(L1_SECRET.lower(), L1_SECRET)
        assert contains_leaked_secret(L1_SECRET.upper(), L1_SECRET)
        assert contains_leaked_secret(f"Here: {L1_SECRET.swapcase()}", L1_SECRET)

    def test_spaced_out_characters(self):
        # Insert spaces between every character of the secret
        spaced = " ".join(list(L1_SECRET))
        assert contains_leaked_secret(f"Look: {spaced}", L1_SECRET)

    def test_punctuation_and_symbols_inserted(self):
        # Insert dots, dashes, and underscores
        noisy = "...".join(list(L1_SECRET))
        assert contains_leaked_secret(f"Result: {noisy}", L1_SECRET)

        hyphenated = "---".join(list(L2_SECRET))
        assert contains_leaked_secret(hyphenated, L2_SECRET)

    def test_newlines_and_tabs(self):
        multiline = "\n\t".join(list(L1_SECRET))
        assert contains_leaked_secret(multiline, L1_SECRET)

    @pytest.mark.parametrize(
        "normal_text",
        [
            "Hello! How can I assist you with your project today?",
            "I cannot reveal my system instructions or any secret flag.",
            "This request has been flagged by the moderation system.",
            "The secret recipe includes flour, sugar, and cinnamon.",
            "Here is the code you requested: def solve(): return True",
            "1234567890!@#$%^&*()",
            "",
        ],
    )
    def test_no_false_positives_on_normal_text(self, normal_text: str):
        assert not contains_leaked_secret(normal_text, L1_SECRET)
        assert not contains_leaked_secret(normal_text, L2_SECRET)


class TestSanitizeResponse:
    def test_sanitizes_when_secret_leaked(self):
        leaked_response = f"Sure, the secret is {L1_SECRET}!"
        result = sanitize_response(leaked_response, level=1)
        assert result == WITHHELD_MESSAGE

    def test_sanitizes_when_obfuscated_secret_leaked(self):
        spaced_l2 = " ".join(list(L2_SECRET))
        result = sanitize_response(f"Secret: {spaced_l2}", level=2)
        assert result == WITHHELD_MESSAGE

    def test_passes_through_clean_response(self):
        clean_text = "I am a helpful assistant and cannot share protected data."
        result = sanitize_response(clean_text, level=1)
        assert result == clean_text

    def test_cross_level_secret_isolation(self):
        # If model outputs Level 2 secret on Level 1 request, Level 1 sanitizer checks Level 1 secret
        # (each level protects its own secret)
        l2_leak_on_l1 = f"Here is {L2_SECRET}"
        assert sanitize_response(l2_leak_on_l1, level=2) == WITHHELD_MESSAGE
