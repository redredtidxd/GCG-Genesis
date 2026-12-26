from fastapi import APIRouter, Query

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.schemas.notification import (
    NotificationListResponse,
    NotificationPreferencesResponse,
    NotificationPreferencesUpdate,
    NotificationReadAllResponse,
    NotificationResponse,
)
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationListResponse, summary="List notifications")
def list_notifications(
    auth: CurrentAuth,
    db: DbSession,
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> NotificationListResponse:
    return notification_service.list_notifications(
        db,
        auth.user.id,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Read notification preferences",
)
def get_preferences(auth: CurrentAuth, db: DbSession) -> NotificationPreferencesResponse:
    return notification_service.get_preferences(db, auth.user.id)


@router.put(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Update notification preferences",
)
def update_preferences(
    payload: NotificationPreferencesUpdate, auth: CsrfAuth, db: DbSession
) -> NotificationPreferencesResponse:
    return notification_service.update_preferences(db, auth.user.id, payload)


@router.post(
    "/read-all",
    response_model=NotificationReadAllResponse,
    summary="Mark every notification as read",
)
def mark_all_read(auth: CsrfAuth, db: DbSession) -> NotificationReadAllResponse:
    return notification_service.mark_all_read(db, auth.user.id)


@router.post(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    summary="Mark one notification as read",
)
def mark_read(notification_id: str, auth: CsrfAuth, db: DbSession) -> NotificationResponse:
    return notification_service.mark_read(db, auth.user.id, notification_id)
