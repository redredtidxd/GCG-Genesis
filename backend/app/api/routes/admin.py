from fastapi import APIRouter

from app.api.deps import DbSession, OwnerAuth, OwnerCsrfAuth
from app.schemas.admin import AdminUserListResponse, AdminUserResponse, UserRoleUpdateRequest
from app.services import admin_service

router = APIRouter(prefix="/admin", tags=["Administration"])


@router.get(
    "/users",
    response_model=AdminUserListResponse,
    summary="Owner only: list workspace accounts and their roles",
)
def list_users(auth: OwnerAuth, db: DbSession) -> AdminUserListResponse:
    return admin_service.list_users(db)


@router.patch(
    "/users/{user_id}/role",
    response_model=AdminUserResponse,
    summary="Owner only: set an account role to user or admin",
)
def update_user_role(
    user_id: str,
    payload: UserRoleUpdateRequest,
    auth: OwnerCsrfAuth,
    db: DbSession,
) -> AdminUserResponse:
    return admin_service.update_user_role(db, auth.user, user_id, payload.role)
