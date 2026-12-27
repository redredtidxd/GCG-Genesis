from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.permissions import Permission, role_has_permission
from app.core.security import constant_time_equal
from app.db.session import get_db
from app.models.user import User, UserSession
from app.services.auth_service import resolve_session

DbSession = Annotated[Session, Depends(get_db)]


@dataclass
class AuthContext:
    user: User
    session: UserSession


# Endpoints a signed-in account may use while a password change is required.
_PASSWORD_CHANGE_ALLOWED_PATHS = {
    "/auth/state",
    "/auth/me",
    "/auth/change-password",
    "/auth/logout",
}


def get_current_auth(request: Request, db: DbSession) -> AuthContext:
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    resolved = resolve_session(db, raw_token)
    if resolved is None:
        raise AppError(status_code=401, code="not_authenticated", message="Sign in to continue.")
    user, session = resolved
    if user.must_change_password:
        path = request.url.path
        prefix = settings.api_prefix.rstrip("/")
        relative = path[len(prefix) :] if path.startswith(prefix) else path
        if relative not in _PASSWORD_CHANGE_ALLOWED_PATHS:
            raise AppError(
                status_code=403,
                code="password_change_required",
                message="Choose a new password before using Genesis.",
            )
    return AuthContext(user=user, session=session)


CurrentAuth = Annotated[AuthContext, Depends(get_current_auth)]


def require_csrf(request: Request, auth: CurrentAuth) -> AuthContext:
    provided = request.headers.get("X-CSRF-Token")
    if not constant_time_equal(provided, auth.session.csrf_token):
        raise AppError(
            status_code=403,
            code="csrf_invalid",
            message="The security token is missing or invalid. Refresh the page and try again.",
        )
    return auth


CsrfAuth = Annotated[AuthContext, Depends(require_csrf)]


def _deny() -> AppError:
    return AppError(
        status_code=403,
        code="permission_denied",
        message="You do not have permission to access this resource.",
    )


def require_permission(permission: Permission):
    """Return a dependency that requires an authenticated role with a permission."""

    def dependency(auth: CurrentAuth) -> AuthContext:
        if not role_has_permission(auth.user.role, permission):
            raise _deny()
        return auth

    return dependency


def require_csrf_permission(permission: Permission):
    """Return a dependency for state-changing routes with a permission check."""

    def dependency(auth: CsrfAuth) -> AuthContext:
        if not role_has_permission(auth.user.role, permission):
            raise _deny()
        return auth

    return dependency


SystemDiagnosticsAuth = Annotated[
    AuthContext, Depends(require_permission(Permission.SYSTEM_DIAGNOSTICS))
]
AdminPanelAuth = Annotated[AuthContext, Depends(require_permission(Permission.ADMIN_PANEL))]
OwnerAuth = Annotated[AuthContext, Depends(require_permission(Permission.USERS_MANAGE))]
DriveAuth = Annotated[AuthContext, Depends(require_permission(Permission.INTEGRATIONS_DRIVE))]
DriveCsrfAuth = Annotated[
    AuthContext, Depends(require_csrf_permission(Permission.INTEGRATIONS_DRIVE))
]
OwnerCsrfAuth = Annotated[
    AuthContext, Depends(require_csrf_permission(Permission.USERS_MANAGE))
]
