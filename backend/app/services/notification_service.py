"""Internal notification center: persistence, preferences and duplicate prevention."""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.utils import new_id, utcnow
from app.models.notification import Notification, NotificationPreference
from app.schemas.notification import (
    NotificationListResponse,
    NotificationPreferencesResponse,
    NotificationPreferencesUpdate,
    NotificationReadAllResponse,
    NotificationResponse,
)

CATEGORIES = (
    "gpu_available",
    "gpu_unavailable",
    "session_disconnected",
    "environment_recovered",
    "runtime_terminated",
    "job_interrupted",
    "job_eligible",
    "hardware_changed",
)

MAX_PAGE_SIZE = 100


def default_preferences() -> dict[str, bool]:
    return {category: True for category in CATEGORIES}


def _preferences_response(
    row: NotificationPreference | None,
) -> NotificationPreferencesResponse:
    values = default_preferences()
    if row is not None:
        values = {category: bool(getattr(row, category)) for category in CATEGORIES}
    return NotificationPreferencesResponse(
        **values, updated_at=row.updated_at if row is not None else None
    )


def get_preferences(db: Session, owner_id: str) -> NotificationPreferencesResponse:
    row = db.scalar(
        select(NotificationPreference).where(NotificationPreference.owner_id == owner_id)
    )
    return _preferences_response(row)


def _is_enabled(db: Session, owner_id: str, category: str) -> bool:
    if category not in CATEGORIES:
        raise ValueError(f"Unknown notification category: {category}")
    row = db.scalar(
        select(NotificationPreference).where(NotificationPreference.owner_id == owner_id)
    )
    return True if row is None else bool(getattr(row, category))


def update_preferences(
    db: Session, owner_id: str, payload: NotificationPreferencesUpdate
) -> NotificationPreferencesResponse:
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise AppError(
            status_code=422,
            code="notification_preferences_empty",
            message="Provide at least one notification preference to update.",
        )
    row = db.scalar(
        select(NotificationPreference).where(NotificationPreference.owner_id == owner_id)
    )
    now = utcnow()
    if row is None:
        row = NotificationPreference(owner_id=owner_id, updated_at=now)
        for category in CATEGORIES:
            setattr(row, category, changes.get(category, True))
        db.add(row)
    else:
        for category, value in changes.items():
            setattr(row, category, bool(value))
        row.updated_at = now
    db.commit()
    db.refresh(row)
    return _preferences_response(row)


def notify(
    db: Session,
    *,
    owner_id: str,
    event_type: str,
    category: str,
    title: str,
    body: str,
    severity: str = "info",
    environment_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    dedupe_key: str,
    created_at=None,
) -> Notification | None:
    """Stage one notification in the current transaction if the category is enabled.

    ``dedupe_key`` is unique per owner. A duplicate key is silently ignored and
    returns None, so retries and repeated heartbeats never create twin notifications.
    """

    if not _is_enabled(db, owner_id, category):
        return None
    existing = db.scalar(
        select(Notification.id).where(
            Notification.owner_id == owner_id, Notification.dedupe_key == dedupe_key
        )
    )
    if existing is not None:
        return None
    notification = Notification(
        id=new_id(),
        owner_id=owner_id,
        environment_id=environment_id,
        event_type=event_type,
        category=category,
        title=title[:160],
        body=body[:500],
        severity=severity,
        resource_type=resource_type,
        resource_id=resource_id,
        dedupe_key=dedupe_key[:255],
        created_at=created_at or utcnow(),
    )
    db.add(notification)
    return notification


def _response(row: Notification) -> NotificationResponse:
    return NotificationResponse(
        id=row.id,
        environment_id=row.environment_id,
        event_type=row.event_type,
        category=row.category,
        title=row.title,
        body=row.body,
        severity=row.severity,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        read_at=row.read_at,
        created_at=row.created_at,
    )


def list_notifications(
    db: Session,
    owner_id: str,
    *,
    unread_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> NotificationListResponse:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [Notification.owner_id == owner_id]
    if unread_only:
        conditions.append(Notification.read_at.is_(None))
    total = db.scalar(select(func.count(Notification.id)).where(*conditions)) or 0
    unread = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.owner_id == owner_id, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    rows = db.scalars(
        select(Notification)
        .where(*conditions)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return NotificationListResponse(
        items=[_response(row) for row in rows],
        total=total,
        unread_count=unread,
        limit=limit,
        offset=offset,
    )


def _owned_notification(db: Session, owner_id: str, notification_id: str) -> Notification:
    row = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.owner_id == owner_id
        )
    )
    if row is None:
        raise AppError(
            status_code=404, code="notification_not_found", message="Notification not found."
        )
    return row


def mark_read(db: Session, owner_id: str, notification_id: str) -> NotificationResponse:
    row = _owned_notification(db, owner_id, notification_id)
    if row.read_at is None:
        row.read_at = utcnow()
        db.commit()
        db.refresh(row)
    return _response(row)


def mark_all_read(db: Session, owner_id: str) -> NotificationReadAllResponse:
    result = db.execute(
        update(Notification)
        .where(Notification.owner_id == owner_id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    db.commit()
    return NotificationReadAllResponse(updated=int(result.rowcount or 0), unread_count=0)
