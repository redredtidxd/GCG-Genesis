"""GPU Watcher: support notebooks, GPU cloud providers and custom servers.

Revision ID: 0017_external_gpu_providers
Revises: 0016_recovery_hardening
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_external_gpu_providers"
down_revision: str | None = "0016_recovery_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_compute_environments_provider_valid"
OLD_PROVIDERS = ("colab", "local", "remote_linux")
NEW_PROVIDERS = (
    "colab",
    "kaggle",
    "runpod",
    "vast_ai",
    "lambda_labs",
    "paperspace",
    "lightning_ai",
    "custom",
    "local",
    "remote_linux",
)
OLD_CHECK = "provider IN (" + ", ".join(f"'{item}'" for item in OLD_PROVIDERS) + ")"
NEW_CHECK = "provider IN (" + ", ".join(f"'{item}'" for item in NEW_PROVIDERS) + ")"


def _swap_check(check_sql: str) -> None:
    if op.get_bind().dialect.name == "sqlite":
        # SQLite cannot ALTER a CHECK constraint, so recreate the table.
        with op.batch_alter_table("compute_environments", recreate="always") as batch:
            batch.drop_constraint(CONSTRAINT, type_="check")
            batch.create_check_constraint(CONSTRAINT, check_sql)
        return
    # Use raw DDL on PostgreSQL so the naming convention does not double the prefix.
    op.execute(sa.text(f"ALTER TABLE compute_environments DROP CONSTRAINT IF EXISTS {CONSTRAINT}"))
    op.execute(
        sa.text(
            f"ALTER TABLE compute_environments ADD CONSTRAINT {CONSTRAINT} CHECK ({check_sql})"
        )
    )


def upgrade() -> None:
    _swap_check(NEW_CHECK)


def downgrade() -> None:
    op.execute(
        "UPDATE compute_environments SET provider = 'remote_linux' WHERE provider IN "
        "('kaggle', 'runpod', 'vast_ai', 'lambda_labs', 'paperspace', 'lightning_ai', 'custom')"
    )
    _swap_check(OLD_CHECK)
