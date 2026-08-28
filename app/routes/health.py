"""GET /health — lightweight liveness check."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict:
    """Return a simple status payload to confirm the API is alive."""
    return {"status": "ok"}
