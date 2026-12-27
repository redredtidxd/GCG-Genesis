"""Password recovery hardening: forced password change, password change time,
and admin audit event kinds for administrative password resets.

Revision ID: 0016_recovery_hardening
Revises: 0015_admin_console
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_recovery_hardening"
down_revision: str | None = "0015_admin_console"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_admin_security_events_kind_valid"
OLD_CHECK = (
    "kind IN ('admin.initialized', 'admin.password_reset', 'admin.login', "
    "'admin.login_failed', 'admin.locked', 'admin.logout', 'admin.session_revoked', "
    "'admin.session_revoked_others', 'admin.user_suspended', 'admin.user_reactivated', "
    "'admin.integrity_check', 'admin.test_email', 'admin.settings')"
)
NEW_CHECK = (
    "kind IN ('admin.initialized', 'admin.password_reset', 'admin.login', "
    "'admin.login_failed', 'admin.locked', 'admin.logout', 'admin.session_revoked', "
    "'admin.session_revoked_others', 'admin.user_suspended', 'admin.user_reactivated', "
    "'admin.integrity_check', 'admin.test_email', 'admin.settings', "
    "'admin.user_password_reset', 'admin.password_reset_link')"
)


def _sqlite_rebuild_events(check_sql: str) -> None:
    """Rebuild the SQLite table with a new CHECK constraint (SQLite cannot ALTER it)."""

    op.execute("ALTER TABLE admin_security_events RENAME TO admin_security_events_old")
    op.execute(
        "CREATE TABLE admin_security_events ("
        "id VARCHAR(36) NOT NULL, "
        "kind VARCHAR(40) NOT NULL, "
        "ip_address VARCHAR(64), "
        "user_agent VARCHAR(300), "
        "summary VARCHAR(300) NOT NULL, "
        "details JSON, "
        "created_at DATETIME NOT NULL, "
        "CONSTRAINT pk_admin_security_events PRIMARY KEY (id), "
        f"CONSTRAINT {CONSTRAINT} CHECK ({check_sql})"
        ")"
    )
    op.execute(
        "INSERT INTO admin_security_events (id, kind, ip_address, user_agent, summary, details, created_at) "
        "SELECT id, kind, ip_address, user_agent, summary, details, created_at "
        "FROM admin_security_events_old"
    )
    op.execute("DROP TABLE admin_security_events_old")
    op.execute(
        "CREATE INDEX ix_admin_security_events_created ON admin_security_events (created_at)"
    )


def _postgres_swap_check(check_sql: str) -> None:
    op.drop_constraint(CONSTRAINT, "admin_security_events", type_="check")
    op.create_check_constraint(CONSTRAINT, "admin_security_events", check_sql)


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column(
                "must_change_password",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        batch.add_column(sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))

    if op.get_bind().dialect.name == "sqlite":
        _sqlite_rebuild_events(NEW_CHECK)
    else:
        _postgres_swap_check(NEW_CHECK)


def downgrade() -> None:
    op.execute(
        "DELETE FROM admin_security_events WHERE kind IN "
        "('admin.user_password_reset', 'admin.password_reset_link')"
    )
    if op.get_bind().dialect.name == "sqlite":
        _sqlite_rebuild_events(OLD_CHECK)
    else:
        _postgres_swap_check(OLD_CHECK)

    with op.batch_alter_table("users") as batch:
        batch.drop_column("password_changed_at")
        batch.drop_column("must_change_password")
