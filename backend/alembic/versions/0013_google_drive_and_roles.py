"""M5: Google Drive integration tables and role cleanup.

Revision ID: 0013_google_drive_and_roles
Revises: 0012_accounts_platform
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_google_drive_and_roles"
down_revision: str | None = "0012_accounts_platform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "google_drive_connections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("google_email", sa.String(length=320), nullable=True),
        sa.Column("access_token_encrypted", sa.Text(), nullable=False),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scope", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_google_drive_connections_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_google_drive_connections"),
        sa.UniqueConstraint("owner_id", name="uq_google_drive_connections_owner"),
    )

    op.create_table(
        "google_drive_oauth_states",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column("code_verifier_encrypted", sa.Text(), nullable=False),
        sa.Column("redirect_uri", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_google_drive_oauth_states_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_google_drive_oauth_states"),
    )
    op.create_index(
        "ix_google_drive_oauth_states_owner", "google_drive_oauth_states", ["owner_id"]
    )
    op.create_index(
        "ix_google_drive_oauth_states_state_hash",
        "google_drive_oauth_states",
        ["state_hash"],
        unique=True,
    )

    op.create_table(
        "google_drive_imports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("drive_file_id", sa.String(length=255), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("model_format", sa.String(length=24), nullable=False, server_default="unknown"),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=True),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=True),
        sa.Column("message", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('imported', 'failed')", name="ck_google_drive_imports_status_valid"),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_google_drive_imports_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_google_drive_imports"),
    )
    op.create_index(
        "ix_google_drive_imports_owner_created",
        "google_drive_imports",
        ["owner_id", "created_at"],
    )
    op.create_index(
        "ix_google_drive_imports_owner_file",
        "google_drive_imports",
        ["owner_id", "drive_file_id"],
    )

    # Normalize the legacy account role label to the permission matrix name.
    op.execute("UPDATE users SET role = 'user' WHERE role = 'member'")


def downgrade() -> None:
    op.drop_index("ix_google_drive_imports_owner_file", table_name="google_drive_imports")
    op.drop_index("ix_google_drive_imports_owner_created", table_name="google_drive_imports")
    op.drop_table("google_drive_imports")
    op.drop_index("ix_google_drive_oauth_states_state_hash", table_name="google_drive_oauth_states")
    op.drop_index("ix_google_drive_oauth_states_owner", table_name="google_drive_oauth_states")
    op.drop_table("google_drive_oauth_states")
    op.drop_table("google_drive_connections")
    op.execute("UPDATE users SET role = 'member' WHERE role = 'user'")
