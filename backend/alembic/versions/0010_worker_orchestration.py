"""Worker system, scheduler, experiments, evaluations, and persistent job events.

Revision ID: 0010_worker_orchestration
Revises: 0009_checkpoint_manager
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_worker_orchestration"
down_revision: str | None = "0009_checkpoint_manager"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("environment", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("maintenance_mode", sa.Boolean(), nullable=False),
        sa.Column("worker_version", sa.String(length=40), nullable=True),
        sa.Column("os_name", sa.String(length=64), nullable=True),
        sa.Column("os_version", sa.String(length=64), nullable=True),
        sa.Column("architecture", sa.String(length=32), nullable=True),
        sa.Column("cpu_model", sa.String(length=160), nullable=True),
        sa.Column("cpu_count", sa.Integer(), nullable=True),
        sa.Column("ram_total_mb", sa.Integer(), nullable=True),
        sa.Column("gpu_info", sa.JSON(), nullable=False),
        sa.Column("cuda_available", sa.Boolean(), nullable=False),
        sa.Column("cuda_version", sa.String(length=32), nullable=True),
        sa.Column("cuda_capability", sa.String(length=32), nullable=True),
        sa.Column("torch_installed", sa.Boolean(), nullable=False),
        sa.Column("torch_version", sa.String(length=32), nullable=True),
        sa.Column("precisions", sa.JSON(), nullable=False),
        sa.Column("supported_architectures", sa.JSON(), nullable=False),
        sa.Column("supported_strategies", sa.JSON(), nullable=False),
        sa.Column("capabilities", sa.JSON(), nullable=False),
        sa.Column("resource_utilization", sa.JSON(), nullable=True),
        sa.Column("current_job_id", sa.String(length=36), nullable=True),
        sa.Column("current_task_kind", sa.String(length=16), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("enrollment_token_hash", sa.String(length=64), nullable=True),
        sa.Column("enrollment_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("credential_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "environment IN ('local', 'remote', 'server', 'external')",
            name="ck_workers_environment_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'online', 'offline', 'draining', 'disabled', 'revoked')",
            name="ck_workers_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_workers_owner_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_workers"),
        sa.UniqueConstraint("owner_id", "name", name="uq_workers_owner_name"),
    )
    op.create_index("ix_workers_owner_created", "workers", ["owner_id", "created_at"])
    op.create_index("ix_workers_status", "workers", ["status"])
    op.create_index("ix_workers_enrollment_hash", "workers", ["enrollment_token_hash"])

    op.create_table(
        "worker_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("worker_id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["worker_id"], ["workers.id"], name="fk_worker_tokens_worker_id_workers", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_worker_tokens_owner_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_worker_tokens"),
    )
    op.create_index("ix_worker_tokens_worker", "worker_tokens", ["worker_id"])
    op.create_index("ix_worker_tokens_owner", "worker_tokens", ["owner_id"])
    op.create_index("ix_worker_tokens_token_hash", "worker_tokens", ["token_hash"], unique=True)

    op.create_table(
        "worker_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("worker_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_worker_events_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["worker_id"],
            ["workers.id"],
            name="fk_worker_events_worker_id_workers",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_worker_events"),
    )
    op.create_index("ix_worker_events_owner_created", "worker_events", ["owner_id", "created_at"])
    op.create_index(
        "ix_worker_events_worker_created", "worker_events", ["worker_id", "created_at"]
    )

    op.create_table(
        "experiments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_experiments_status_valid"),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_experiments_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_experiments_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_experiments"),
        sa.UniqueConstraint(
            "owner_id", "project_id", "name", name="uq_experiments_owner_project_name"
        ),
    )
    op.create_index("ix_experiments_owner_created", "experiments", ["owner_id", "created_at"])
    op.create_index("ix_experiments_project", "experiments", ["project_id"])

    op.add_column(
        "training_jobs", sa.Column("experiment_id", sa.String(length=36), nullable=True)
    )
    op.add_column(
        "training_jobs",
        sa.Column("priority", sa.String(length=8), nullable=False, server_default=sa.text("'normal'")),
    )
    op.add_column(
        "training_jobs", sa.Column("assigned_worker_id", sa.String(length=36), nullable=True)
    )
    op.add_column(
        "training_jobs", sa.Column("schedule_reason", sa.String(length=300), nullable=True)
    )
    op.add_column(
        "training_jobs",
        sa.Column("lease_fence", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("training_jobs", sa.Column("resource_requirements", sa.JSON(), nullable=True))
    op.create_index("ix_training_jobs_assigned_worker", "training_jobs", ["assigned_worker_id"])
    op.create_index("ix_training_jobs_experiment", "training_jobs", ["experiment_id"])
    op.create_index(
        "ix_training_jobs_priority_queue",
        "training_jobs",
        ["status", "priority", "created_at"],
    )

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("experiment_id", sa.String(length=36), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("model_id", sa.String(length=36), nullable=False),
        sa.Column("model_version_id", sa.String(length=36), nullable=False),
        sa.Column("checkpoint_id", sa.String(length=36), nullable=True),
        sa.Column("dataset_id", sa.String(length=36), nullable=False),
        sa.Column("dataset_version_id", sa.String(length=36), nullable=False),
        sa.Column("pipeline_run_id", sa.String(length=36), nullable=False),
        sa.Column("tokenizer_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("split", sa.String(length=16), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("dataset_snapshot", sa.JSON(), nullable=False),
        sa.Column("checkpoint_snapshot", sa.JSON(), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("result_metadata", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("error_details", sa.JSON(), nullable=True),
        sa.Column("dispatch_requested", sa.Boolean(), nullable=False),
        sa.Column("lease_owner", sa.String(length=80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_fence", sa.Integer(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled', 'interrupted')",
            name="ck_evaluation_runs_status_valid",
        ),
        sa.CheckConstraint(
            "split IN ('train', 'validation', 'test', 'all')",
            name="ck_evaluation_runs_split_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_evaluation_runs_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_evaluation_runs_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["experiment_id"],
            ["experiments.id"],
            name="fk_evaluation_runs_experiment_id_experiments",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"], name="fk_evaluation_runs_model_id_models", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["model_versions.id"],
            name="fk_evaluation_runs_model_version_id_model_versions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["checkpoint_id"],
            ["checkpoints.id"],
            name="fk_evaluation_runs_checkpoint_id_checkpoints",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            name="fk_evaluation_runs_dataset_id_datasets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"],
            ["dataset_versions.id"],
            name="fk_evaluation_runs_dataset_version_id_dataset_versions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pipeline_run_id"],
            ["dataset_pipeline_runs.id"],
            name="fk_evaluation_runs_pipeline_run_id_dataset_pipeline_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tokenizer_id"],
            ["tokenizers.id"],
            name="fk_evaluation_runs_tokenizer_id_tokenizers",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name="fk_evaluation_runs_job_id_jobs", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_evaluation_runs"),
    )
    op.create_index(
        "ix_evaluation_runs_owner_created", "evaluation_runs", ["owner_id", "created_at"]
    )
    op.create_index("ix_evaluation_runs_project", "evaluation_runs", ["project_id"])
    op.create_index("ix_evaluation_runs_status", "evaluation_runs", ["status"])
    op.create_index("ix_evaluation_runs_experiment", "evaluation_runs", ["experiment_id"])
    op.create_index("ix_evaluation_runs_checkpoint", "evaluation_runs", ["checkpoint_id"])

    op.create_table(
        "job_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("training_job_id", sa.String(length=36), nullable=True),
        sa.Column("evaluation_run_id", sa.String(length=36), nullable=True),
        sa.Column("job_id", sa.String(length=36), nullable=True),
        sa.Column("worker_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_job_events_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["training_job_id"],
            ["training_jobs.id"],
            name="fk_job_events_training_job_id_training_jobs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_job_events"),
    )
    op.create_index("ix_job_events_owner_id", "job_events", ["owner_id", "id"])
    op.create_index("ix_job_events_training_job_id", "job_events", ["training_job_id", "id"])
    op.create_index("ix_job_events_evaluation_id", "job_events", ["evaluation_run_id", "id"])
    op.create_index("ix_job_events_worker_id", "job_events", ["worker_id", "id"])

    op.create_table(
        "resource_reservations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("worker_id", sa.String(length=36), nullable=False),
        sa.Column("training_job_id", sa.String(length=36), nullable=True),
        sa.Column("evaluation_run_id", sa.String(length=36), nullable=True),
        sa.Column("task_kind", sa.String(length=16), nullable=False),
        sa.Column("resource_type", sa.String(length=16), nullable=False),
        sa.Column("units", sa.Integer(), nullable=False),
        sa.Column("device_index", sa.Integer(), nullable=True),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("release_reason", sa.String(length=120), nullable=True),
        sa.CheckConstraint(
            "status IN ('active', 'released', 'expired')",
            name="ck_resource_reservations_status_valid",
        ),
        sa.CheckConstraint(
            "resource_type IN ('cpu_core', 'ram_mb', 'gpu', 'vram_mb')",
            name="ck_resource_reservations_resource_type_valid",
        ),
        sa.CheckConstraint("units > 0", name="ck_resource_reservations_units_positive"),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_resource_reservations_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["worker_id"],
            ["workers.id"],
            name="fk_resource_reservations_worker_id_workers",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["training_job_id"],
            ["training_jobs.id"],
            name="fk_resource_reservations_training_job_id_training_jobs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_resource_reservations"),
    )
    op.create_index(
        "ix_reservations_worker_status", "resource_reservations", ["worker_id", "status"]
    )
    op.create_index("ix_reservations_job", "resource_reservations", ["training_job_id"])
    op.create_index("ix_reservations_evaluation", "resource_reservations", ["evaluation_run_id"])
    op.create_index("ix_reservations_owner", "resource_reservations", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_reservations_owner", table_name="resource_reservations")
    op.drop_index("ix_reservations_evaluation", table_name="resource_reservations")
    op.drop_index("ix_reservations_job", table_name="resource_reservations")
    op.drop_index("ix_reservations_worker_status", table_name="resource_reservations")
    op.drop_table("resource_reservations")

    op.drop_index("ix_job_events_worker_id", table_name="job_events")
    op.drop_index("ix_job_events_evaluation_id", table_name="job_events")
    op.drop_index("ix_job_events_training_job_id", table_name="job_events")
    op.drop_index("ix_job_events_owner_id", table_name="job_events")
    op.drop_table("job_events")

    op.drop_index("ix_evaluation_runs_checkpoint", table_name="evaluation_runs")
    op.drop_index("ix_evaluation_runs_experiment", table_name="evaluation_runs")
    op.drop_index("ix_evaluation_runs_status", table_name="evaluation_runs")
    op.drop_index("ix_evaluation_runs_project", table_name="evaluation_runs")
    op.drop_index("ix_evaluation_runs_owner_created", table_name="evaluation_runs")
    op.drop_table("evaluation_runs")

    op.drop_index("ix_training_jobs_priority_queue", table_name="training_jobs")
    op.drop_index("ix_training_jobs_experiment", table_name="training_jobs")
    op.drop_index("ix_training_jobs_assigned_worker", table_name="training_jobs")
    op.drop_column("training_jobs", "resource_requirements")
    op.drop_column("training_jobs", "lease_fence")
    op.drop_column("training_jobs", "schedule_reason")
    op.drop_column("training_jobs", "assigned_worker_id")
    op.drop_column("training_jobs", "priority")
    op.drop_column("training_jobs", "experiment_id")

    op.drop_index("ix_experiments_project", table_name="experiments")
    op.drop_index("ix_experiments_owner_created", table_name="experiments")
    op.drop_table("experiments")

    op.drop_index("ix_worker_events_worker_created", table_name="worker_events")
    op.drop_index("ix_worker_events_owner_created", table_name="worker_events")
    op.drop_table("worker_events")

    op.drop_index("ix_worker_tokens_token_hash", table_name="worker_tokens")
    op.drop_index("ix_worker_tokens_owner", table_name="worker_tokens")
    op.drop_index("ix_worker_tokens_worker", table_name="worker_tokens")
    op.drop_table("worker_tokens")

    op.drop_index("ix_workers_enrollment_hash", table_name="workers")
    op.drop_index("ix_workers_status", table_name="workers")
    op.drop_index("ix_workers_owner_created", table_name="workers")
    op.drop_table("workers")
