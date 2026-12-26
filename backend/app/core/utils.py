from datetime import datetime, timezone
from uuid import uuid4


def utcnow() -> datetime:
    """Return the current time as timezone-aware UTC.

    Database columns use UTCDateTime, so values read from SQLite and PostgreSQL are
    both aware UTC and can be compared directly.
    """

    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid4())
