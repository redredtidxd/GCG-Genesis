"""Owner-only account role administration."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.permissions import Role, normalize_role
from app.core.utils import utcnow
from app.models.user import User
from app.schemas.admin import AdminUserListResponse, AdminUserResponse
from app.services import audit_service


def _response(user: User) -> AdminUserResponse:
    return AdminUserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        role=str(normalize_role(user.role)),
        email_verified=user.email_verified,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def list_users(db: Session) -> AdminUserListResponse:
    rows = list(db.scalars(select(User).order_by(User.created_at.asc(), User.id.asc())))
    return AdminUserListResponse(items=[_response(user) for user in rows], total=len(rows))


def update_user_role(
    db: Session, actor: User, user_id: str, role_value: str
) -> AdminUserResponse:
    if normalize_role(actor.role) is not Role.OWNER:
        raise AppError(
            status_code=403,
            code="permission_denied",
            message="Only the workspace owner can manage user roles.",
        )
    target = db.get(User, user_id)
    if target is None:
        raise AppError(status_code=404, code="user_not_found", message="User not found.")
    new_role = normalize_role(role_value)
    if new_role is Role.OWNER:
        raise AppError(
            status_code=400,
            code="invalid_role",
            message="Use one of: user, admin.",
            fields=[field_error("role", "Choose user or admin.")],
        )
    if target.id == actor.id:
        raise AppError(
            status_code=400,
            code="cannot_change_own_role",
            message="The workspace owner cannot change their own role.",
            fields=[field_error("role", "The owner role stays assigned to this account.")],
        )
    old_role = normalize_role(target.role)
    if old_role is new_role:
        return _response(target)
    target.role = str(new_role)
    target.updated_at = utcnow()
    audit_service.record(
        db,
        owner_id=actor.id,
        actor_id=actor.id,
        action="admin.user_role_changed",
        resource_type="user",
        resource_id=target.id,
        summary=f"Changed role of {target.email} from {old_role} to {new_role}.",
        details={"from": str(old_role), "to": str(new_role)},
    )
    db.commit()
    db.refresh(target)
    return _response(target)
