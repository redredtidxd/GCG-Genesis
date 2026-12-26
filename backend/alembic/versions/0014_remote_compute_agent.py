"""M5.1: remote compute agent jobs and worker metadata.

Revision ID: 0014_remote_compute_agent
Revises: 0013_google_drive_and_roles
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_remote_compute_agent"
down_revision: str | None = "0013_google_drive_and_roles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("workers") as batch:
        batch.add_column(sa.Column("description", sa.String(length=300), nullable=False, server_default=""))
        batch.add_column(sa.Column("tags", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))

    op.create_table(
        "remote_compute_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("worker_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("progress_message", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('hardware_test', 'training_smoke')", name="ck_remote_compute_jobs_kind_valid"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
            name="ck_remote_compute_jobs_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_remote_compute_jobs_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["worker_id"], ["workers.id"], name="fk_remote_compute_jobs_worker_id_workers", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_remote_compute_jobs"),
    )
    op.create_index("ix_remote_jobs_owner", "remote_compute_jobs", ["owner_id", "created_at"])
    op.create_index("ix_remote_jobs_worker_status", "remote_compute_jobs", ["worker_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_remote_jobs_worker_status", table_name="remote_compute_jobs")
    op.drop_index("ix_remote_jobs_owner", table_name="remote_compute_jobs")
    op.drop_table("remote_compute_jobs")
    with op.batch_alter_table("workers") as batch:
        batch.drop_column("tags")
        batch.drop_column("description")
