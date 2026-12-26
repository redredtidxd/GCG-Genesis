from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import constant_time_equal
from app.db.session import get_db
from app.models.user import User, UserSession
from app.services.auth_service import resolve_session

DbSession = Annotated[Session, Depends(get_db)]


@dataclass
class AuthContext:
    user: User
    session: UserSession


def get_current_auth(request: Request, db: DbSession) -> AuthContext:
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    resolved = resolve_session(db, raw_token)
    if resolved is None:
        raise AppError(status_code=401, code="not_authenticated", message="Sign in to continue.")
    user, session = resolved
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
