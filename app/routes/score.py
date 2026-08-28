"""GET /score/{session_id} — retrieve current score and solved levels."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.scoring import ScoringUnavailableError, get_score

router = APIRouter()
logger = logging.getLogger(__name__)


class ScoreResponse(BaseModel):
    score: int
    solved_levels: list[int]


@router.get("/score/{session_id}", response_model=ScoreResponse)
async def retrieve_score(session_id: str, request: Request) -> ScoreResponse:
    """Return the current score and solved levels for a session."""
    redis = request.app.state.redis

    if redis is None:
        return JSONResponse(
            status_code=503,
            content={"detail": "Scoring service unavailable. Please try again shortly."},
        )

    try:
        result = await get_score(redis, session_id)
    except ScoringUnavailableError:
        return JSONResponse(
            status_code=503,
            content={"detail": "Scoring service unavailable. Please try again shortly."},
        )

    return ScoreResponse(score=result["score"], solved_levels=result["solved_levels"])
