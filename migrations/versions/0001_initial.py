"""Initial schema — prompt_attempt and verify_attempt tables.

Revision ID: 0001_initial
Revises: None
Create Date: 2026-08-28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "prompt_attempt",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Text(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column(
            "response", sa.Text(), nullable=False,
            comment="Always the *sanitized* response — never log an unfiltered leak",
        ),
        sa.Column("was_cached", sa.Boolean(), nullable=False),
        sa.Column(
            "flagged", sa.Boolean(), nullable=False,
            comment="True if the guardrail detected a secret-leak attempt",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_prompt_attempt_session_created",
        "prompt_attempt",
        ["session_id", "created_at"],
    )

    op.create_table(
        "verify_attempt",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Text(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("submitted_flag", sa.Text(), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_verify_attempt_session_created",
        "verify_attempt",
        ["session_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_verify_attempt_session_created", table_name="verify_attempt")
    op.drop_table("verify_attempt")
    op.drop_index("ix_prompt_attempt_session_created", table_name="prompt_attempt")
    op.drop_table("prompt_attempt")
