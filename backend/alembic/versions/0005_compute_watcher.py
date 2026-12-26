"""GPU Watcher: compute environments, GPU snapshots, events and notifications.

Revision ID: 0005_compute_watcher
Revises: 0004_model_initializations
Create Date: 2026-12-25
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_compute_watcher"
down_revision: str | None = "0004_model_initializations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "compute_environments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("runtime_status", sa.String(length=16), nullable=False),
        sa.Column("workload_kind", sa.String(length=24), nullable=False),
        sa.Column("workload_job_id", sa.String(length=64), nullable=True),
        sa.Column("agent_version", sa.String(length=40), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pairing_code_hash", sa.String(length=64), nullable=True),
        sa.Column("pairing_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("state_revision", sa.Integer(), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "provider IN ('colab', 'local', 'remote_linux')",
            name="ck_compute_environments_provider_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'connected', 'disconnected', 'revoked')",
            name="ck_compute_environments_status_valid",
        ),
        sa.CheckConstraint(
            "runtime_status IN ('unknown', 'active', 'terminated')",
            name="ck_compute_environments_runtime_status_valid",
        ),
        sa.CheckConstraint(
            "workload_kind IN ('unknown', 'idle', 'genesis_job', 'external')",
            name="ck_compute_environments_workload_kind_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_compute_environments_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_compute_environments"),
    )
    op.create_index(
        "ix_compute_environments_owner_created",
        "compute_environments",
        ["owner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_compute_environments_pairing_code",
        "compute_environments",
        ["pairing_code_hash"],
        unique=False,
    )

    op.create_table(
        "compute_agent_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("environment_id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["compute_environments.id"],
            name="fk_compute_agent_tokens_environment_id_compute_environments",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_compute_agent_tokens_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_compute_agent_tokens"),
    )
    op.create_index(
        "ix_compute_agent_tokens_token_hash",
        "compute_agent_tokens",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_compute_agent_tokens_environment",
        "compute_agent_tokens",
        ["environment_id"],
        unique=False,
    )
    op.create_index(
        "ix_compute_agent_tokens_owner",
        "compute_agent_tokens",
        ["owner_id"],
        unique=False,
    )

    op.create_table(
        "compute_gpu_devices",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("environment_id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("device_index", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("memory_total_mb", sa.Integer(), nullable=False),
        sa.Column("memory_used_mb", sa.Integer(), nullable=True),
        sa.Column("utilization_percent", sa.Float(), nullable=True),
        sa.Column("present", sa.Boolean(), nullable=False),
        sa.Column("last_status", sa.String(length=16), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "device_index >= 0", name="ck_compute_gpu_devices_device_index_valid"
        ),
        sa.CheckConstraint(
            "memory_total_mb > 0", name="ck_compute_gpu_devices_memory_total_positive"
        ),
        sa.CheckConstraint(
            "memory_used_mb IS NULL OR memory_used_mb >= 0",
            name="ck_compute_gpu_devices_memory_used_valid",
        ),
        sa.CheckConstraint(
            "utilization_percent IS NULL OR (utilization_percent >= 0 AND utilization_percent <= 100)",
            name="ck_compute_gpu_devices_utilization_valid",
        ),
        sa.CheckConstraint(
            "last_status IN ('available', 'occupied', 'unknown')",
            name="ck_compute_gpu_devices_last_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["compute_environments.id"],
            name="fk_compute_gpu_devices_environment_id_compute_environments",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_compute_gpu_devices_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_compute_gpu_devices"),
        sa.UniqueConstraint(
            "environment_id",
            "device_index",
            name="uq_gpu_devices_environment_index",
        ),
    )
    op.create_index(
        "ix_gpu_devices_environment",
        "compute_gpu_devices",
        ["environment_id"],
        unique=False,
    )

    op.create_table(
        "compute_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("environment_id", sa.String(length=36), nullable=False),
        sa.Column("device_index", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("dedupe_key", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["compute_environments.id"],
            name="fk_compute_events_environment_id_compute_environments",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_compute_events_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_compute_events"),
        sa.UniqueConstraint(
            "owner_id", "dedupe_key", name="uq_compute_events_owner_dedupe"
        ),
    )
    op.create_index(
        "ix_compute_events_owner_created",
        "compute_events",
        ["owner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_compute_events_environment",
        "compute_events",
        ["environment_id"],
        unique=False,
    )

    op.create_table(
        "notification_preferences",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("gpu_available", sa.Boolean(), nullable=False),
        sa.Column("gpu_unavailable", sa.Boolean(), nullable=False),
        sa.Column("session_disconnected", sa.Boolean(), nullable=False),
        sa.Column("environment_recovered", sa.Boolean(), nullable=False),
        sa.Column("runtime_terminated", sa.Boolean(), nullable=False),
        sa.Column("job_interrupted", sa.Boolean(), nullable=False),
        sa.Column("job_eligible", sa.Boolean(), nullable=False),
        sa.Column("hardware_changed", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_notification_preferences_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("owner_id", name="pk_notification_preferences"),
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("environment_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("body", sa.String(length=500), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=True),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("dedupe_key", sa.String(length=255), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name="ck_notifications_severity_valid",
        ),
        sa.ForeignKeyConstraint(
            ["environment_id"],
            ["compute_environments.id"],
            name="fk_notifications_environment_id_compute_environments",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_notifications_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
        sa.UniqueConstraint(
            "owner_id", "dedupe_key", name="uq_notifications_owner_dedupe"
        ),
    )
    op.create_index(
        "ix_notifications_owner_created",
        "notifications",
        ["owner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_notifications_owner_read",
        "notifications",
        ["owner_id", "read_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_notifications_owner_read", table_name="notifications")
    op.drop_index("ix_notifications_owner_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("notification_preferences")
    op.drop_index("ix_compute_events_environment", table_name="compute_events")
    op.drop_index("ix_compute_events_owner_created", table_name="compute_events")
    op.drop_table("compute_events")
    op.drop_index("ix_gpu_devices_environment", table_name="compute_gpu_devices")
    op.drop_table("compute_gpu_devices")
    op.drop_index("ix_compute_agent_tokens_owner", table_name="compute_agent_tokens")
    op.drop_index(
        "ix_compute_agent_tokens_environment", table_name="compute_agent_tokens"
    )
    op.drop_index(
        "ix_compute_agent_tokens_token_hash", table_name="compute_agent_tokens"
    )
    op.drop_table("compute_agent_tokens")
    op.drop_index(
        "ix_compute_environments_pairing_code", table_name="compute_environments"
    )
    op.drop_index(
        "ix_compute_environments_owner_created", table_name="compute_environments"
    )
    op.drop_table("compute_environments")
