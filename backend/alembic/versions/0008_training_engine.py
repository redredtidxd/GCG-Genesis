"""Training Engine: durable training jobs, real metrics, leases, and job states.

Revision ID: 0008_training_engine
Revises: 0007_dataset_pipeline
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_training_engine"
down_revision: str | None = "0007_dataset_pipeline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _batch_recreate() -> str:
    # SQLite needs table recreation for constraint changes; PostgreSQL uses native ALTER TABLE.
    return "always" if op.get_bind().dialect.name == "sqlite" else "auto"


ACTIVE_SQL = "status IN ('queued', 'preparing', 'running', 'validating', 'cancelling')"
STATUS_LIST = (
    "'queued', 'preparing', 'running', 'validating', 'cancelling', "
    "'completed', 'failed', 'cancelled', 'interrupted'"
)
JOB_STATE_LIST = (
    "'queued', 'preparing', 'running', 'validating', 'cancelling', "
    "'interrupted', 'completed', 'failed', 'cancelled'"
)


def upgrade() -> None:
    op.create_table(
        "training_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("model_id", sa.String(length=36), nullable=False),
        sa.Column("model_version_id", sa.String(length=36), nullable=False),
        sa.Column("dataset_id", sa.String(length=36), nullable=False),
        sa.Column("dataset_version_id", sa.String(length=36), nullable=False),
        sa.Column("pipeline_run_id", sa.String(length=36), nullable=False),
        sa.Column("tokenizer_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("strategy", sa.String(length=32), nullable=False),
        sa.Column("optimizer", sa.String(length=32), nullable=False),
        sa.Column("lr_schedule", sa.String(length=16), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("training_config", sa.JSON(), nullable=False),
        sa.Column("model_config", sa.JSON(), nullable=False),
        sa.Column("model_snapshot", sa.JSON(), nullable=False),
        sa.Column("dataset_snapshot", sa.JSON(), nullable=False),
        sa.Column("strategy_snapshot", sa.JSON(), nullable=False),
        sa.Column("sequence_length", sa.Integer(), nullable=False),
        sa.Column("micro_batch_size", sa.Integer(), nullable=False),
        sa.Column("gradient_accumulation_steps", sa.Integer(), nullable=False),
        sa.Column("max_steps", sa.Integer(), nullable=False),
        sa.Column("max_epochs", sa.Integer(), nullable=True),
        sa.Column("requested_device", sa.String(length=24), nullable=False),
        sa.Column("assigned_device", sa.String(length=32), nullable=True),
        sa.Column("device_used", sa.String(length=32), nullable=True),
        sa.Column("precision", sa.String(length=8), nullable=False),
        sa.Column("precision_used", sa.String(length=8), nullable=True),
        sa.Column("cpu_fallback_used", sa.Boolean(), nullable=False),
        sa.Column("fallback_reason", sa.String(length=300), nullable=True),
        sa.Column("current_epoch", sa.Integer(), nullable=False),
        sa.Column("current_step", sa.Integer(), nullable=False),
        sa.Column("tokens_processed", sa.BigInteger(), nullable=False),
        sa.Column("train_loss", sa.Float(), nullable=True),
        sa.Column("validation_loss", sa.Float(), nullable=True),
        sa.Column("throughput_tokens_per_second", sa.Float(), nullable=True),
        sa.Column("dataset_summary", sa.JSON(), nullable=True),
        sa.Column("result_metadata", sa.JSON(), nullable=True),
        sa.Column("reproducibility", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("error_details", sa.JSON(), nullable=True),
        sa.Column("dispatch_requested", sa.Boolean(), nullable=False),
        sa.Column("lease_owner", sa.String(length=80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"status IN ({STATUS_LIST})", name="ck_training_jobs_status_valid"),
        sa.CheckConstraint(
            "precision IN ('fp32', 'bf16', 'fp16')", name="ck_training_jobs_precision_valid"
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_training_jobs_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_training_jobs_project_id_projects", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"], name="fk_training_jobs_model_id_models", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["model_versions.id"],
            name="fk_training_jobs_model_version_id_model_versions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"], ["datasets.id"], name="fk_training_jobs_dataset_id_datasets", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"],
            ["dataset_versions.id"],
            name="fk_training_jobs_dataset_version_id_dataset_versions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pipeline_run_id"],
            ["dataset_pipeline_runs.id"],
            name="fk_training_jobs_pipeline_run_id_dataset_pipeline_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tokenizer_id"],
            ["tokenizers.id"],
            name="fk_training_jobs_tokenizer_id_tokenizers",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name="fk_training_jobs_job_id_jobs", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_training_jobs"),
        sa.UniqueConstraint("job_id", name="uq_training_jobs_job_id"),
    )
    op.create_index(
        "ix_training_jobs_owner_created", "training_jobs", ["owner_id", "created_at"], unique=False
    )
    op.create_index(
        "ix_training_jobs_project_created", "training_jobs", ["project_id", "created_at"], unique=False
    )
    op.create_index("ix_training_jobs_status", "training_jobs", ["status"], unique=False)
    op.create_index(
        "uq_training_jobs_active_config",
        "training_jobs",
        ["model_version_id", "pipeline_run_id", "strategy", "config_hash"],
        unique=True,
        sqlite_where=sa.text(ACTIVE_SQL),
        postgresql_where=sa.text(ACTIVE_SQL),
    )

    op.create_table(
        "training_metrics",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("training_job_id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("epoch", sa.Integer(), nullable=False),
        sa.Column("loss", sa.Float(), nullable=False),
        sa.Column("learning_rate", sa.Float(), nullable=True),
        sa.Column("grad_norm", sa.Float(), nullable=True),
        sa.Column("tokens_processed", sa.BigInteger(), nullable=False),
        sa.Column("tokens_per_second", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('train', 'validation')", name="ck_training_metrics_kind_valid"),
        sa.ForeignKeyConstraint(
            ["training_job_id"],
            ["training_jobs.id"],
            name="fk_training_metrics_training_job_id_training_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_training_metrics_owner_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_training_metrics"),
    )
    op.create_index(
        "ix_training_metrics_job_step", "training_metrics", ["training_job_id", "id"], unique=False
    )
    op.create_index("ix_training_metrics_owner", "training_metrics", ["owner_id"], unique=False)

    with op.batch_alter_table("jobs", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_jobs_state_valid", type_="check")
        batch.create_check_constraint("ck_jobs_state_valid", f"state IN ({JOB_STATE_LIST})")


def downgrade() -> None:
    op.execute("UPDATE jobs SET state = 'cancelled' WHERE state = 'cancelling'")
    op.execute("UPDATE jobs SET state = 'running' WHERE state = 'validating'")
    op.execute("UPDATE jobs SET state = 'queued' WHERE state = 'preparing'")

    op.drop_index("ix_training_metrics_owner", table_name="training_metrics")
    op.drop_index("ix_training_metrics_job_step", table_name="training_metrics")
    op.drop_table("training_metrics")
    op.drop_index("uq_training_jobs_active_config", table_name="training_jobs")
    op.drop_index("ix_training_jobs_status", table_name="training_jobs")
    op.drop_index("ix_training_jobs_project_created", table_name="training_jobs")
    op.drop_index("ix_training_jobs_owner_created", table_name="training_jobs")
    op.drop_table("training_jobs")

    with op.batch_alter_table("jobs", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_jobs_state_valid", type_="check")
        batch.create_check_constraint(
            "ck_jobs_state_valid",
            "state IN ('queued', 'running', 'interrupted', 'completed', 'failed', 'cancelled')",
        )
