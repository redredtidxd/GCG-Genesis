"""uNexus importer: source scans, staged imports, and resource provenance.

Revision ID: 0011_source_imports
Revises: 0010_worker_orchestration
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_source_imports"
down_revision: str | None = "0010_worker_orchestration"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "source_imports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("original_project_identifier", sa.String(length=80), nullable=False),
        sa.Column("source_label", sa.String(length=120), nullable=False),
        sa.Column("source_directory_id", sa.String(length=64), nullable=False),
        sa.Column("source_dir", sa.String(length=1024), nullable=False),
        sa.Column("source_kind", sa.String(length=16), nullable=False),
        sa.Column("importer_version", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("inventory", sa.JSON(), nullable=False),
        sa.Column("rejected_entries", sa.JSON(), nullable=False),
        sa.Column("preview", sa.JSON(), nullable=False),
        sa.Column("selection", sa.JSON(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('scanned', 'importing', 'completed', 'partial', 'failed')",
            name="ck_source_imports_status_valid",
        ),
        sa.CheckConstraint(
            "source_kind IN ('directory', 'archive')",
            name="ck_source_imports_source_kind_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_source_imports_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_source_imports_project_id_projects", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source_imports"),
    )
    op.create_index("ix_source_imports_owner_created", "source_imports", ["owner_id", "created_at"])
    op.create_index("ix_source_imports_project", "source_imports", ["project_id"])

    op.create_table(
        "imported_resources",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("import_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("resource_type", sa.String(length=24), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=False),
        sa.Column("original_project_identifier", sa.String(length=80), nullable=False),
        sa.Column("source_directory_id", sa.String(length=64), nullable=False),
        sa.Column("source_label", sa.String(length=120), nullable=False),
        sa.Column("source_relative_path", sa.String(length=512), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=True),
        sa.Column("importer_version", sa.String(length=24), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "resource_type IN ('model', 'model_version', 'tokenizer', 'dataset', "
            "'dataset_version', 'pipeline_run', 'training_job', 'checkpoint', 'artifact')",
            name="ck_imported_resources_resource_type_valid",
        ),
        sa.CheckConstraint(
            "verification_status IN ('verified', 'unverified', 'checksum_verified', 'failed', 'not_applicable')",
            name="ck_imported_resources_verification_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_imported_resources_owner_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["import_id"],
            ["source_imports.id"],
            name="fk_imported_resources_import_id_source_imports",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name="fk_imported_resources_project_id_projects", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_imported_resources"),
        sa.UniqueConstraint(
            "import_id",
            "resource_type",
            "resource_id",
            "source_relative_path",
            name="uq_imported_resources_import_resource_path",
        ),
    )
    op.create_index(
        "ix_imported_resources_owner_created", "imported_resources", ["owner_id", "created_at"]
    )
    op.create_index("ix_imported_resources_import", "imported_resources", ["import_id"])
    op.create_index("ix_imported_resources_project", "imported_resources", ["project_id"])
    op.create_index(
        "ix_imported_resources_resource", "imported_resources", ["resource_type", "resource_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_imported_resources_resource", table_name="imported_resources")
    op.drop_index("ix_imported_resources_project", table_name="imported_resources")
    op.drop_index("ix_imported_resources_import", table_name="imported_resources")
    op.drop_index("ix_imported_resources_owner_created", table_name="imported_resources")
    op.drop_table("imported_resources")
    op.drop_index("ix_source_imports_project", table_name="source_imports")
    op.drop_index("ix_source_imports_owner_created", table_name="source_imports")
    op.drop_table("source_imports")
