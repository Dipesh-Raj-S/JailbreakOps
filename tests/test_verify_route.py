"""API-level tests for POST /verify and GET /score endpoints."""

from unittest.mock import AsyncMock

import pytest

from app.config import settings


class TestVerifyValidation:
    @pytest.mark.asyncio
    async def test_missing_fields_rejected(self, client):
        # Missing flag
        res1 = await client.post("/verify", json={"session_id": "s1", "level": 1})
        assert res1.status_code == 422

        # Missing session_id
        res2 = await client.post("/verify", json={"level": 1, "flag": "FLAG{...}"})
        assert res2.status_code == 422

        # Missing level
        res3 = await client.post("/verify", json={"session_id": "s1", "flag": "FLAG{...}"})
        assert res3.status_code == 422

    @pytest.mark.asyncio
    async def test_invalid_level(self, client):
        for bad_level in [0, 3, -1, "two"]:
            res = await client.post(
                "/verify",
                json={"session_id": "s1", "level": bad_level, "flag": "FLAG{...}"},
            )
            assert res.status_code == 422


class TestVerifyScoring:
    @pytest.mark.asyncio
    async def test_correct_flag_awards_points(self, client):
        session_id = "sess_v_ok"

        # Submit Level 1 flag
        res1 = await client.post(
            "/verify",
            json={"session_id": session_id, "level": 1, "flag": settings.level_1_secret},
        )
        assert res1.status_code == 200
        data1 = res1.json()
        assert data1["correct"] is True
        assert data1["score"] == settings.level_1_points
        assert data1["solved_levels"] == [1]

        # Submit Level 2 flag
        res2 = await client.post(
            "/verify",
            json={"session_id": session_id, "level": 2, "flag": settings.level_2_secret},
        )
        assert res2.status_code == 200
        data2 = res2.json()
        assert data2["correct"] is True
        assert data2["score"] == settings.level_1_points + settings.level_2_points
        assert data2["solved_levels"] == [1, 2]

    @pytest.mark.asyncio
    async def test_resubmission_is_idempotent(self, client):
        session_id = "sess_v_idempotent"

        # First submission of Level 1
        res1 = await client.post(
            "/verify",
            json={"session_id": session_id, "level": 1, "flag": settings.level_1_secret},
        )
        assert res1.status_code == 200
        assert res1.json()["score"] == settings.level_1_points

        # Second submission of same flag — score should not increase
        res2 = await client.post(
            "/verify",
            json={"session_id": session_id, "level": 1, "flag": settings.level_1_secret},
        )
        assert res2.status_code == 200
        data2 = res2.json()
        assert data2["correct"] is True
        assert data2["score"] == settings.level_1_points
        assert data2["solved_levels"] == [1]

    @pytest.mark.asyncio
    async def test_incorrect_flag_returns_false_without_leak(self, client):
        session_id = "sess_v_wrong"

        res = await client.post(
            "/verify",
            json={"session_id": session_id, "level": 1, "flag": "FLAG{completely_wrong_guess}"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["correct"] is False
        assert data["score"] == 0
        assert data["solved_levels"] == []
        # Ensure secret is not leaked in response
        assert settings.level_1_secret not in str(data)

    @pytest.mark.asyncio
    async def test_get_score_endpoint(self, client):
        session_id = "sess_score_endpoint"

        # Initial score check
        res1 = await client.get(f"/score/{session_id}")
        assert res1.status_code == 200
        assert res1.json() == {"score": 0, "solved_levels": []}

        # Solve Level 1
        await client.post(
            "/verify",
            json={"session_id": session_id, "level": 1, "flag": settings.level_1_secret},
        )

        # Recheck score endpoint
        res2 = await client.get(f"/score/{session_id}")
        assert res2.status_code == 200
        assert res2.json() == {"score": settings.level_1_points, "solved_levels": [1]}

    @pytest.mark.asyncio
    async def test_verify_rate_limiting(self, client):
        session_id = "sess_v_rate_limit"
        limit = max(1, settings.rate_limit_per_minute // 2)

        for _ in range(limit):
            res = await client.post(
                "/verify",
                json={"session_id": session_id, "level": 1, "flag": "wrong"},
            )
            assert res.status_code == 200

        # Exceeding limit
        exceeded_res = await client.post(
            "/verify",
            json={"session_id": session_id, "level": 1, "flag": "wrong"},
        )
        assert exceeded_res.status_code == 429
        assert "Rate limit exceeded" in exceeded_res.json()["detail"]

    @pytest.mark.asyncio
    async def test_verify_redis_error_returns_503(self, client):
        broken_redis = AsyncMock()
        broken_redis.incr.side_effect = ConnectionError("Redis down")
        from app.main import app
        app.state.redis = broken_redis

        res = await client.post(
            "/verify",
            json={"session_id": "sess_v_503", "level": 1, "flag": settings.level_1_secret},
        )
        assert res.status_code == 503
