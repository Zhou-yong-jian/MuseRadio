"""Persist users, radio sessions, and feedback events.

Revision ID: 20260826_0001
Revises:
Create Date: 2026-08-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260826_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("long_term", sa.JSON(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "radio_sessions",
        sa.Column("session_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=255), nullable=False),
        sa.Column("intent", sa.JSON(), nullable=False),
        sa.Column("query_embedding", sa.JSON(), nullable=False),
        sa.Column("session_profile", sa.JSON(), nullable=True),
        sa.Column("played_track_ids", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("session_id"),
    )
    op.create_index("ix_radio_sessions_user_id", "radio_sessions", ["user_id"])
    op.create_table(
        "feedback_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column("session_id", sa.String(length=32), nullable=False),
        sa.Column("track_id", sa.String(length=255), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("listened_seconds", sa.Float(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["radio_sessions.session_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_feedback_events_event_id", "feedback_events", ["event_id"], unique=True)
    op.create_index("ix_feedback_events_session_id", "feedback_events", ["session_id"])
    op.create_index("ix_feedback_events_track_id", "feedback_events", ["track_id"])


def downgrade() -> None:
    op.drop_index("ix_feedback_events_track_id", table_name="feedback_events")
    op.drop_index("ix_feedback_events_session_id", table_name="feedback_events")
    op.drop_index("ix_feedback_events_event_id", table_name="feedback_events")
    op.drop_table("feedback_events")
    op.drop_index("ix_radio_sessions_user_id", table_name="radio_sessions")
    op.drop_table("radio_sessions")
    op.drop_table("users")
