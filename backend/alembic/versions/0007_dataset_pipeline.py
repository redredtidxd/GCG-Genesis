"""Dataset Pipeline: durable streaming runs, leases, and pipeline artifacts.

Revision ID: 0007_dataset_pipeline
Revises: 0006_tokenizer_manager
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_dataset_pipeline"
down_revision: str | None = "0006_tokenizer_manager"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE_SQL = "status IN ('queued', 'running', 'cancelling', 'interrupted')"


def _batch_recreate() -> str:
    # SQLite needs table recreation for constraint changes; PostgreSQL uses native ALTER TABLE.
    return "always" if op.get_bind().dialect.name == "sqlite" else "auto"


def upgrade() -> None:
    op.create_table(
        "dataset_pipeline_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("dataset_version_id", sa.String(length=36), nullable=False),
        sa.Column("tokenizer_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("run_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("processing_config", sa.JSON(), nullable=False),
        sa.Column("batch_size", sa.Integer(), nullable=False),
        sa.Column("sequence_length", sa.Integer(), nullable=False),
        sa.Column("cursor_position", sa.Integer(), nullable=False),
        sa.Column("index_built", sa.Boolean(), nullable=False),
        sa.Column("cursor_state", sa.JSON(), nullable=True),
        sa.Column("selected_documents", sa.Integer(), nullable=False),
        sa.Column("processed_documents", sa.Integer(), nullable=False),
        sa.Column("failed_documents", sa.Integer(), nullable=False),
        sa.Column("remaining_documents", sa.Integer(), nullable=False),
        sa.Column("skipped_duplicate_documents", sa.Integer(), nullable=False),
        sa.Column("processed_batches", sa.Integer(), nullable=False),
        sa.Column("total_batches", sa.Integer(), nullable=True),
        sa.Column("sequence_count", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.BigInteger(), nullable=True),
        sa.Column("total_padded_tokens", sa.BigInteger(), nullable=True),
        sa.Column("split_stats", sa.JSON(), nullable=True),
        sa.Column("result_metadata", sa.JSON(), nullable=True),
        sa.Column("artifact_id", sa.String(length=36), nullable=True),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=True),
        sa.Column("artifact_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("artifact_format", sa.String(length=40), nullable=True),
        sa.Column("artifact_filename", sa.String(length=255), nullable=True),
        sa.Column("lease_owner", sa.String(length=80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("resumed_count", sa.Integer(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'cancelling', 'interrupted', 'cancelled', 'completed', 'failed')",
            name="ck_dataset_pipeline_runs_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_dataset_pipeline_runs_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_dataset_pipeline_runs_project_id_projects", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"],
            ["dataset_versions.id"],
            name="fk_dataset_pipeline_runs_dataset_version_id_dataset_versions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tokenizer_id"],
            ["tokenizers.id"],
            name="fk_dataset_pipeline_runs_tokenizer_id_tokenizers",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name="fk_dataset_pipeline_runs_job_id_jobs", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["artifact_id"],
            ["artifacts.id"],
            name="fk_dataset_pipeline_runs_artifact_id_artifacts",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dataset_pipeline_runs"),
        sa.UniqueConstraint(
            "dataset_version_id", "run_number", name="uq_pipeline_runs_version_run"
        ),
        sa.UniqueConstraint("job_id", name="uq_dataset_pipeline_runs_job_id"),
    )
    op.create_index(
        "ix_pipeline_runs_owner_created",
        "dataset_pipeline_runs",
        ["owner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_pipeline_runs_version_created",
        "dataset_pipeline_runs",
        ["dataset_version_id", "created_at"],
        unique=False,
    )
    op.create_index("ix_pipeline_runs_status", "dataset_pipeline_runs", ["status"], unique=False)
    op.create_index(
        "uq_pipeline_runs_active_config",
        "dataset_pipeline_runs",
        ["dataset_version_id", "tokenizer_id", "config_hash"],
        unique=True,
        sqlite_where=sa.text(ACTIVE_SQL),
        postgresql_where=sa.text(ACTIVE_SQL),
    )

    with op.batch_alter_table("jobs", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_jobs_state_valid", type_="check")
        batch.create_check_constraint(
            "ck_jobs_state_valid",
            "state IN ('queued', 'running', 'interrupted', 'completed', 'failed', 'cancelled')",
        )

    with op.batch_alter_table("artifacts", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_artifacts_kind_valid", type_="check")
        batch.create_check_constraint(
            "ck_artifacts_kind_valid",
            "kind IN ('dataset_source', 'model_config', 'checkpoint', 'export', 'other', 'tokenizer', 'dataset_pipeline')",
        )


def downgrade() -> None:
    op.execute("UPDATE artifacts SET kind = 'other' WHERE kind = 'dataset_pipeline'")
    op.execute("UPDATE jobs SET state = 'failed' WHERE state = 'interrupted'")

    with op.batch_alter_table("artifacts", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_artifacts_kind_valid", type_="check")
        batch.create_check_constraint(
            "ck_artifacts_kind_valid",
            "kind IN ('dataset_source', 'model_config', 'checkpoint', 'export', 'other', 'tokenizer')",
        )

    with op.batch_alter_table("jobs", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_jobs_state_valid", type_="check")
        batch.create_check_constraint(
            "ck_jobs_state_valid",
            "state IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
        )

    op.drop_index("uq_pipeline_runs_active_config", table_name="dataset_pipeline_runs")
    op.drop_index("ix_pipeline_runs_status", table_name="dataset_pipeline_runs")
    op.drop_index("ix_pipeline_runs_version_created", table_name="dataset_pipeline_runs")
    op.drop_index("ix_pipeline_runs_owner_created", table_name="dataset_pipeline_runs")
    op.drop_table("dataset_pipeline_runs")
