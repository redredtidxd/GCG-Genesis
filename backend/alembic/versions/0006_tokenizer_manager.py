"""Tokenizer Manager: tokenizer versions, dataset tokenizations, and model links.

Revision ID: 0006_tokenizer_manager
Revises: 0005_compute_watcher
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_tokenizer_manager"
down_revision: str | None = "0005_compute_watcher"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _batch_recreate() -> str:
    # SQLite needs table recreation for constraint changes; PostgreSQL uses native ALTER TABLE.
    return "always" if op.get_bind().dialect.name == "sqlite" else "auto"


def upgrade() -> None:
    op.create_table(
        "tokenizers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("identifier", sa.String(length=40), nullable=False),
        sa.Column("version", sa.String(length=24), nullable=False),
        sa.Column("algorithm", sa.String(length=16), nullable=False),
        sa.Column("vocab_size", sa.Integer(), nullable=False),
        sa.Column("actual_vocab_size", sa.Integer(), nullable=True),
        sa.Column("special_tokens", sa.JSON(), nullable=False),
        sa.Column("normalization", sa.JSON(), nullable=False),
        sa.Column("pre_tokenization", sa.JSON(), nullable=False),
        sa.Column("decoder", sa.JSON(), nullable=False),
        sa.Column("training_config", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("source_provenance", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("artifact_id", sa.String(length=36), nullable=True),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=True),
        sa.Column("artifact_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "algorithm IN ('bpe', 'wordpiece', 'unigram')",
            name="ck_tokenizers_algorithm_valid",
        ),
        sa.CheckConstraint(
            "source IN ('trained', 'imported')", name="ck_tokenizers_source_valid"
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'training', 'ready', 'failed')",
            name="ck_tokenizers_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_tokenizers_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_tokenizers_project_id_projects", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["artifact_id"], ["artifacts.id"], name="fk_tokenizers_artifact_id_artifacts", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tokenizers"),
        sa.UniqueConstraint(
            "project_id", "identifier", "version", name="uq_tokenizers_project_identifier_version"
        ),
    )
    op.create_index("ix_tokenizers_owner_updated", "tokenizers", ["owner_id", "updated_at"], unique=False)
    op.create_index("ix_tokenizers_project", "tokenizers", ["project_id"], unique=False)

    op.create_table(
        "dataset_tokenizations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("dataset_version_id", sa.String(length=36), nullable=False),
        sa.Column("tokenizer_id", sa.String(length=36), nullable=False),
        sa.Column("run_number", sa.Integer(), nullable=False),
        sa.Column("token_count", sa.BigInteger(), nullable=True),
        sa.Column("document_count", sa.Integer(), nullable=True),
        sa.Column("failed_document_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("processing_config", sa.JSON(), nullable=False),
        sa.Column("result_metadata", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_dataset_tokenizations_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_dataset_tokenizations_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"],
            ["dataset_versions.id"],
            name="fk_dataset_tokenizations_dataset_version_id_dataset_versions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tokenizer_id"],
            ["tokenizers.id"],
            name="fk_dataset_tokenizations_tokenizer_id_tokenizers",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dataset_tokenizations"),
        sa.UniqueConstraint(
            "dataset_version_id",
            "tokenizer_id",
            "run_number",
            name="uq_dataset_tokenizations_version_tokenizer_run",
        ),
    )
    op.create_index(
        "ix_dataset_tokenizations_owner_created",
        "dataset_tokenizations",
        ["owner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_dataset_tokenizations_dataset_version",
        "dataset_tokenizations",
        ["dataset_version_id"],
        unique=False,
    )
    op.create_index(
        "ix_dataset_tokenizations_tokenizer",
        "dataset_tokenizations",
        ["tokenizer_id"],
        unique=False,
    )

    with op.batch_alter_table("artifacts", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_artifacts_kind_valid", type_="check")
        batch.create_check_constraint(
            "ck_artifacts_kind_valid",
            "kind IN ('dataset_source', 'model_config', 'checkpoint', 'export', 'other', 'tokenizer')",
        )

    with op.batch_alter_table("model_versions", recreate=_batch_recreate()) as batch:
        batch.add_column(sa.Column("tokenizer_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_model_versions_tokenizer_id_tokenizers",
            "tokenizers",
            ["tokenizer_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_index("ix_model_versions_tokenizer", ["tokenizer_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("model_versions", recreate=_batch_recreate()) as batch:
        batch.drop_index("ix_model_versions_tokenizer")
        batch.drop_constraint("fk_model_versions_tokenizer_id_tokenizers", type_="foreignkey")
        batch.drop_column("tokenizer_id")

    with op.batch_alter_table("artifacts", recreate=_batch_recreate()) as batch:
        batch.drop_constraint("ck_artifacts_kind_valid", type_="check")
        batch.create_check_constraint(
            "ck_artifacts_kind_valid",
            "kind IN ('dataset_source', 'model_config', 'checkpoint', 'export', 'other')",
        )

    op.drop_index("ix_dataset_tokenizations_tokenizer", table_name="dataset_tokenizations")
    op.drop_index("ix_dataset_tokenizations_dataset_version", table_name="dataset_tokenizations")
    op.drop_index("ix_dataset_tokenizations_owner_created", table_name="dataset_tokenizations")
    op.drop_table("dataset_tokenizations")
    op.drop_index("ix_tokenizers_project", table_name="tokenizers")
    op.drop_index("ix_tokenizers_owner_updated", table_name="tokenizers")
    op.drop_table("tokenizers")
