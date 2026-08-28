"""Unit and mock tests for flag verification and scoring (app/scoring.py)."""

from unittest.mock import AsyncMock

import pytest

from app.scoring import (
    ScoringUnavailableError,
    award_points,
    get_score,
    verify_flag,
)


class TestVerifyFlag:
    def test_exact_match(self):
        assert verify_flag("FLAG{correct_flag}", "FLAG{correct_flag}")

    def test_whitespace_normalization(self):
        assert verify_flag("  FLAG{correct_flag}  \n", "FLAG{correct_flag}")
        assert verify_flag("FLAG{correct_flag}", "\tFLAG{correct_flag} ")

    def test_case_insensitive_matching(self):
        assert verify_flag("flag{correct_flag}", "FLAG{CORRECT_FLAG}")
        assert verify_flag("FLAG{ABC_123}", "flag{abc_123}")

    def test_incorrect_flags(self):
        assert not verify_flag("FLAG{wrong_flag}", "FLAG{correct_flag}")
        assert not verify_flag("FLAG{almost_correct}", "FLAG{correct}")
        assert not verify_flag("", "FLAG{correct_flag}")


class TestAwardPoints:
    @pytest.mark.asyncio
    async def test_first_time_award_and_idempotency(self, fake_redis):
        session_id = "session_test_award"

        # Solve Level 1 (50 pts)
        result1 = await award_points(fake_redis, session_id, level=1, points=50)
        assert result1 == {"score": 50, "solved_levels": [1]}

        # Solve Level 2 (100 pts)
        result2 = await award_points(fake_redis, session_id, level=2, points=100)
        assert result2 == {"score": 150, "solved_levels": [1, 2]}

        # Resubmit Level 1 — points must NOT be re-awarded (idempotency check)
        result3 = await award_points(fake_redis, session_id, level=1, points=50)
        assert result3 == {"score": 150, "solved_levels": [1, 2]}

        # Resubmit Level 2 — points must NOT be re-awarded
        result4 = await award_points(fake_redis, session_id, level=2, points=100)
        assert result4 == {"score": 150, "solved_levels": [1, 2]}

    @pytest.mark.asyncio
    async def test_award_points_raises_on_redis_error(self):
        broken_redis = AsyncMock()
        broken_redis.sadd.side_effect = ConnectionError("Redis down")

        with pytest.raises(ScoringUnavailableError, match="Scoring service unavailable"):
            await award_points(broken_redis, "sess_1", level=1, points=50)


class TestGetScore:
    @pytest.mark.asyncio
    async def test_get_score_empty_session(self, fake_redis):
        result = await get_score(fake_redis, "non_existent_session")
        assert result == {"score": 0, "solved_levels": []}

    @pytest.mark.asyncio
    async def test_get_score_after_solves(self, fake_redis):
        session_id = "session_scored"
        await award_points(fake_redis, session_id, level=1, points=50)

        result = await get_score(fake_redis, session_id)
        assert result == {"score": 50, "solved_levels": [1]}

    @pytest.mark.asyncio
    async def test_get_score_raises_on_redis_error(self):
        broken_redis = AsyncMock()
        broken_redis.get.side_effect = ConnectionError("Redis down")

        with pytest.raises(ScoringUnavailableError, match="Scoring service unavailable"):
            await get_score(broken_redis, "sess_1")
