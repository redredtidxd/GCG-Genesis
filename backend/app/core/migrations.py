from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_DIR, Settings


def run_migrations(settings: Settings) -> None:
    """Upgrade the configured database to the latest Alembic revision."""

    url = settings.database_url
    if url.startswith("sqlite:///") and ":memory:" not in url:
        database_path = url[len("sqlite:///") :]
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    # ConfigParser uses % interpolation, so escape literal percent signs in URLs.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
