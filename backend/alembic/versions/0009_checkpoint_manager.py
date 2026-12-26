"""Checkpoint Manager: durable checkpoint metadata and resume state.

Revision ID: 0009_checkpoint_manager
Revises: 0008_training_engine
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_checkpoint_manager"
down_revision: str | None = "0008_training_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LATEST_FULL_SQL = "is_latest = 1 AND checkpoint_type = 'full'"
LATEST_FULL_PG_SQL = "is_latest = true AND checkpoint_type = 'full'"


def upgrade() -> None:
    op.add_column(
        "training_jobs",
        sa.Column("resumed_from_checkpoint_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "training_jobs",
        sa.Column("resume_mode", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "training_jobs",
        sa.Column(
            "checkpoint_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "training_jobs",
        sa.Column("checkpoint_request_type", sa.String(length=16), nullable=True),
    )
    op.create_index(
        "ix_training_jobs_resumed_from",
        "training_jobs",
        ["resumed_from_checkpoint_id"],
        unique=False,
    )

    op.create_table(
        "checkpoints",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("training_job_id", sa.String(length=36), nullable=False),
        sa.Column("model_id", sa.String(length=36), nullable=False),
        sa.Column("model_version_id", sa.String(length=36), nullable=False),
        sa.Column("artifact_id", sa.String(length=36), nullable=False),
        sa.Column("checkpoint_type", sa.String(length=16), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("is_latest", sa.Boolean(), nullable=False),
        sa.Column("is_best", sa.Boolean(), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("pinned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("epoch", sa.Integer(), nullable=False),
        sa.Column("tokens_processed", sa.BigInteger(), nullable=False),
        sa.Column("train_loss", sa.Float(), nullable=True),
        sa.Column("validation_loss", sa.Float(), nullable=True),
        sa.Column("best_validation_loss", sa.Float(), nullable=True),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("strategy", sa.String(length=32), nullable=False),
        sa.Column("precision", sa.String(length=8), nullable=False),
        sa.Column("device", sa.String(length=32), nullable=False),
        sa.Column("resumable", sa.Boolean(), nullable=False),
        sa.Column("format_version", sa.String(length=32), nullable=False),
        sa.Column("contract_version", sa.String(length=64), nullable=False),
        sa.Column("manifest_hash", sa.String(length=64), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=False),
        sa.Column("artifact_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("weights_sha256", sa.String(length=64), nullable=False),
        sa.Column("weights_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("state_sha256", sa.String(length=64), nullable=True),
        sa.Column("state_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("verification_status", sa.String(length=16), nullable=False),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_error", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "checkpoint_type IN ('full', 'weights_only')",
            name="ck_checkpoints_checkpoint_type_valid",
        ),
        sa.CheckConstraint(
            "trigger IN ('interval', 'manual', 'best', 'final')",
            name="ck_checkpoints_trigger_valid",
        ),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'verified', 'failed')",
            name="ck_checkpoints_verification_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_checkpoints_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_checkpoints_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["training_job_id"],
            ["training_jobs.id"],
            name="fk_checkpoints_training_job_id_training_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"], name="fk_checkpoints_model_id_models", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["model_versions.id"],
            name="fk_checkpoints_model_version_id_model_versions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["artifact_id"],
            ["artifacts.id"],
            name="fk_checkpoints_artifact_id_artifacts",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_checkpoints"),
        sa.UniqueConstraint(
            "training_job_id",
            "step",
            "checkpoint_type",
            "trigger",
            name="uq_checkpoints_job_step_type_trigger",
        ),
    )
    op.create_index(
        "uq_checkpoints_latest_full",
        "checkpoints",
        ["training_job_id"],
        unique=True,
        sqlite_where=sa.text(LATEST_FULL_SQL),
        postgresql_where=sa.text(LATEST_FULL_PG_SQL),
    )
    op.create_index(
        "ix_checkpoints_owner_created",
        "checkpoints",
        ["owner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_checkpoints_job_created",
        "checkpoints",
        ["training_job_id", "created_at"],
        unique=False,
    )
    op.create_index("ix_checkpoints_project", "checkpoints", ["project_id"], unique=False)
    op.create_index("ix_checkpoints_model", "checkpoints", ["model_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_checkpoints_model", table_name="checkpoints")
    op.drop_index("ix_checkpoints_project", table_name="checkpoints")
    op.drop_index("ix_checkpoints_job_created", table_name="checkpoints")
    op.drop_index("ix_checkpoints_owner_created", table_name="checkpoints")
    op.drop_index("uq_checkpoints_latest_full", table_name="checkpoints")
    op.drop_table("checkpoints")

    op.drop_index("ix_training_jobs_resumed_from", table_name="training_jobs")
    op.drop_column("training_jobs", "checkpoint_request_type")
    op.drop_column("training_jobs", "checkpoint_requested")
    op.drop_column("training_jobs", "resume_mode")
    op.drop_column("training_jobs", "resumed_from_checkpoint_id")
