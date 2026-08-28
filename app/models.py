"""ORM models for JailbreakOps attempt logging.

All attempt data is written asynchronously via BackgroundTasks so logging
never blocks or slows the participant-facing response.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Index, Integer, Text, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all ORM models."""
    pass


class PromptAttempt(Base):
    """Log of every /prompt request (cache hit or LLM call)."""

    __tablename__ = "prompt_attempt"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    session_id: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    response: Mapped[str] = mapped_column(
        Text, nullable=False,
        comment="Always the *sanitized* response — never log an unfiltered leak",
    )
    was_cached: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    flagged: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
        comment="True if the guardrail detected a secret-leak attempt",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        Index("ix_prompt_attempt_session_created", "session_id", "created_at"),
    )


class VerifyAttempt(Base):
    """Log of every /verify (flag submission) request."""

    __tablename__ = "verify_attempt"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    session_id: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    submitted_flag: Mapped[str] = mapped_column(Text, nullable=False)
    correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        Index("ix_verify_attempt_session_created", "session_id", "created_at"),
    )
