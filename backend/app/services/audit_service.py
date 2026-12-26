from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.user import User
from app.schemas.platform import AuditEventResponse, AuditListResponse

MAX_PAGE_SIZE = 100


def record(
    db: Session,
    *,
    owner_id: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    summary: str,
    details: dict | None = None,
) -> AuditEvent:
    """Stage an audit event in the current transaction. The caller commits."""

    event = AuditEvent(
        owner_id=owner_id,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        summary=summary[:300],
        details=details,
    )
    db.add(event)
    return event


def list_events(
    db: Session,
    owner_id: str,
    *,
    limit: int = 50,
    offset: int = 0,
    resource_type: str | None = None,
) -> AuditListResponse:
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [AuditEvent.owner_id == owner_id]
    if resource_type:
        conditions.append(AuditEvent.resource_type == resource_type)

    total = db.scalar(select(func.count(AuditEvent.id)).where(*conditions)) or 0
    rows = db.execute(
        select(AuditEvent, User.name)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .where(*conditions)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        AuditEventResponse(
            id=event.id,
            actor_id=event.actor_id,
            actor_name=actor_name or "Unknown",
            action=event.action,
            resource_type=event.resource_type,
            resource_id=event.resource_id,
            summary=event.summary,
            details=event.details,
            created_at=event.created_at,
        )
        for event, actor_name in rows
    ]
    return AuditListResponse(items=items, total=total, limit=limit, offset=offset)
