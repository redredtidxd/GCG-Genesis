"""Model initialization provenance records.

Revision ID: 0004_model_initializations
Revises: 0003_tutorial_progress
Create Date: 2026-12-25
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_model_initializations"
down_revision: str | None = "0003_tutorial_progress"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_initializations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("model_version_id", sa.String(length=36), nullable=False),
        sa.Column("registry_key", sa.String(length=64), nullable=False),
        sa.Column("architecture_name", sa.String(length=128), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("device", sa.String(length=32), nullable=False),
        sa.Column("dtype", sa.String(length=16), nullable=False),
        sa.Column("estimated_param_count", sa.BigInteger(), nullable=False),
        sa.Column("actual_param_count", sa.BigInteger(), nullable=False),
        sa.Column("param_breakdown", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("architecture_metadata", sa.JSON(), nullable=False),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column(
            "weights_persisted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "dtype IN ('float32', 'bfloat16', 'float16')",
            name="ck_model_initializations_dtype_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_model_initializations_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["model_versions.id"],
            name="fk_model_initializations_model_version_id_model_versions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_model_initializations"),
    )
    op.create_index(
        "ix_model_initializations_version_created",
        "model_initializations",
        ["model_version_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_model_initializations_owner",
        "model_initializations",
        ["owner_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_model_initializations_owner", table_name="model_initializations")
    op.drop_index(
        "ix_model_initializations_version_created", table_name="model_initializations"
    )
    op.drop_table("model_initializations")
