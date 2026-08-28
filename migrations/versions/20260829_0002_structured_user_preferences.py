"""Add structured and discovery-aware user preferences.

Revision ID: 20260829_0002
Revises: 20260826_0001
Create Date: 2026-08-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260829_0002"
down_revision: str | None = "20260826_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("artist_affinity", sa.JSON(), nullable=False, server_default="{}")
        )
        batch_op.add_column(
            sa.Column("genre_affinity", sa.JSON(), nullable=False, server_default="{}")
        )
        batch_op.add_column(
            sa.Column("provider_affinity", sa.JSON(), nullable=False, server_default="{}")
        )
        batch_op.add_column(
            sa.Column("known_track_ids", sa.JSON(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("exploration_ratio", sa.Float(), nullable=False, server_default="0.2")
        )
    with op.batch_alter_table("radio_sessions") as batch_op:
        batch_op.add_column(sa.Column("context_snapshot", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("radio_plan", sa.JSON(), nullable=True))
        batch_op.add_column(
            sa.Column("playback_queue", sa.JSON(), nullable=False, server_default="[]")
        )


def downgrade() -> None:
    with op.batch_alter_table("radio_sessions") as batch_op:
        batch_op.drop_column("playback_queue")
        batch_op.drop_column("radio_plan")
        batch_op.drop_column("context_snapshot")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("exploration_ratio")
        batch_op.drop_column("known_track_ids")
        batch_op.drop_column("provider_affinity")
        batch_op.drop_column("genre_affinity")
        batch_op.drop_column("artist_affinity")
