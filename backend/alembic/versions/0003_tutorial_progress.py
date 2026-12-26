"""Tutorial progress tracking.

Revision ID: 0003_tutorial_progress
Revises: 0002_phase2_platform
Create Date: 2026-12-25
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_tutorial_progress"
down_revision: str | None = "0002_phase2_platform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tutorial_progress",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("lesson_id", sa.String(length=64), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_tutorial_progress_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tutorial_progress"),
        sa.UniqueConstraint(
            "owner_id", "lesson_id", name="uq_tutorial_progress_owner_lesson"
        ),
    )
    op.create_index(
        "ix_tutorial_progress_owner", "tutorial_progress", ["owner_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_tutorial_progress_owner", table_name="tutorial_progress")
    op.drop_table("tutorial_progress")
