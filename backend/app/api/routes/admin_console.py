"""Private owner admin console API (/api/v1/admin/console).

Authentication is completely separate from workspace user accounts: password +
TOTP (or single-use recovery code), its own Strict HttpOnly cookie, CSRF token,
idle expiry, persistent lockout and audit trail.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import DbSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import constant_time_equal
from app.models.admin_console import AdminSession
from app.schemas.admin_console import (
    AdminAuthResponse,
    AdminInfrastructureResponse,
    AdminLoginRequest,
    AdminMaintenanceResponse,
    AdminModelsResponse,
    AdminOverviewResponse,
    AdminSecurityResponse,
    AdminStateResponse,
    AdminSystemResponse,
    ConsoleUserListResponse,
    ConsoleUserResponse,
    IntegrityCheckResponse,
    ReadinessResponse,
    TestEmailRequest,
    UserPasswordResetRequest,
    UserPasswordResetResponse,
    UserSuspendRequest,
)
from app.services import admin_console_service as service

router = APIRouter(prefix="/admin/console", tags=["Owner admin console"])


@dataclass
class AdminAuthContext:
    session: AdminSession


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _client_agent(request: Request) -> str | None:
    return request.headers.get("user-agent")


def _https_required() -> bool:
    settings = get_settings()
    return settings.is_production or settings.cookie_secure


def _require_https(request: Request) -> None:
    if _https_required() and request.url.scheme != "https":
        raise AppError(
            status_code=403,
            code="https_required",
            message="The admin console is only available over HTTPS.",
        )


def _set_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.admin_session_cookie_name,
        value=raw_token,
        max_age=settings.admin_session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.admin_session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def get_admin_auth(request: Request, db: DbSession) -> AdminAuthContext:
    _require_https(request)
    settings = get_settings()
    raw_token = request.cookies.get(settings.admin_session_cookie_name)
    session = service.resolve_admin_session(db, raw_token, settings)
    if session is None:
        raise AppError(
            status_code=401,
            code="admin_not_authenticated",
            message="Sign in to the admin console.",
        )
    return AdminAuthContext(session=session)


AdminAuth = Annotated[AdminAuthContext, Depends(get_admin_auth)]


def require_admin_csrf(request: Request, auth: AdminAuth) -> AdminAuthContext:
    provided = request.headers.get("X-CSRF-Token")
    if not constant_time_equal(provided, auth.session.csrf_token):
        raise AppError(
            status_code=403,
            code="csrf_invalid",
            message="The administrative security token is missing or invalid. Reload the console and try again.",
        )
    return auth


AdminCsrf = Annotated[AdminAuthContext, Depends(require_admin_csrf)]


@router.get(
    "/auth/state",
    response_model=AdminStateResponse,
    summary="Read admin console initialization and session state",
)
def admin_state(request: Request, response: Response, db: DbSession) -> AdminStateResponse:
    settings = get_settings()
    raw_token = request.cookies.get(settings.admin_session_cookie_name)
    state = service.build_admin_state(db, settings, raw_token, request.url.scheme == "https")
    if not state.authenticated and raw_token:
        _clear_cookie(response)
    return state


@router.post(
    "/auth/login",
    response_model=AdminAuthResponse,
    summary="Sign in to the admin console with password and TOTP or recovery code",
)
def admin_login(
    payload: AdminLoginRequest, request: Request, response: Response, db: DbSession
) -> AdminAuthResponse:
    _require_https(request)
    settings = get_settings()
    raw_token, session = service.authenticate_admin(
        db,
        settings,
        password=payload.password,
        totp_code=payload.totp_code,
        recovery_code=payload.recovery_code,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )
    _set_cookie(response, raw_token)
    return AdminAuthResponse(
        csrf_token=session.csrf_token,
        idle_timeout_minutes=settings.admin_session_idle_minutes,
    )


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out of the admin console",
)
def admin_logout(auth: AdminCsrf, request: Request, db: DbSession, response: Response) -> Response:
    service.logout_admin(
        db,
        auth.session,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )
    _clear_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/overview", response_model=AdminOverviewResponse, summary="Admin overview")
def admin_overview(auth: AdminAuth, db: DbSession) -> AdminOverviewResponse:
    return service.build_overview(db, get_settings())


@router.get("/users", response_model=ConsoleUserListResponse, summary="List workspace accounts")
def admin_users(
    auth: AdminAuth,
    db: DbSession,
    search: str = "",
    limit: int = 50,
    offset: int = 0,
) -> ConsoleUserListResponse:
    return service.list_console_users(db, search=search, limit=limit, offset=offset)


@router.post(
    "/users/{user_id}/suspend",
    response_model=ConsoleUserResponse,
    summary="Suspend an account and revoke its sessions",
)
def admin_suspend_user(
    user_id: str,
    payload: UserSuspendRequest,
    auth: AdminCsrf,
    request: Request,
    db: DbSession,
) -> ConsoleUserResponse:
    return service.set_user_suspended(
        db,
        user_id,
        payload,
        suspend=True,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )


@router.post(
    "/users/{user_id}/reactivate",
    response_model=ConsoleUserResponse,
    summary="Reactivate a suspended account",
)
def admin_reactivate_user(
    user_id: str,
    payload: UserSuspendRequest,
    auth: AdminCsrf,
    request: Request,
    db: DbSession,
) -> ConsoleUserResponse:
    return service.set_user_suspended(
        db,
        user_id,
        payload,
        suspend=False,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )


@router.post(
    "/users/{user_id}/password-reset",
    response_model=UserPasswordResetResponse,
    summary="Start a secure password reset for any account, including the owner",
)
def admin_reset_user_password(
    user_id: str,
    payload: UserPasswordResetRequest,
    auth: AdminCsrf,
    request: Request,
    db: DbSession,
) -> UserPasswordResetResponse:
    return service.start_user_password_reset(
        db,
        get_settings(),
        user_id,
        payload,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )


@router.get(
    "/infrastructure",
    response_model=AdminInfrastructureResponse,
    summary="Infrastructure, resources, workers and agents",
)
def admin_infrastructure(auth: AdminAuth, db: DbSession) -> AdminInfrastructureResponse:
    return service.build_infrastructure(db, get_settings())


@router.get(
    "/models",
    response_model=AdminModelsResponse,
    summary="Models and training overview",
)
def admin_models(auth: AdminAuth, db: DbSession) -> AdminModelsResponse:
    return service.build_models(db, get_settings())


@router.get("/system", response_model=AdminSystemResponse, summary="Operational system status")
def admin_system(auth: AdminAuth, db: DbSession) -> AdminSystemResponse:
    return service.build_system(db, get_settings())


@router.get("/security", response_model=AdminSecurityResponse, summary="Admin security events and sessions")
def admin_security(auth: AdminAuth, db: DbSession) -> AdminSecurityResponse:
    return service.build_security(db, get_settings(), auth.session.id)


@router.post(
    "/security/sessions/{session_id}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke one admin session",
)
def admin_revoke_session(
    session_id: str, auth: AdminCsrf, request: Request, db: DbSession, response: Response
) -> Response:
    is_current = service.revoke_admin_session(
        db,
        session_id,
        auth.session.id,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )
    if is_current:
        _clear_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post(
    "/security/sessions/revoke-others",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke every other admin session",
)
def admin_revoke_other_sessions(
    auth: AdminCsrf, request: Request, db: DbSession
) -> Response:
    service.revoke_other_admin_sessions(
        db,
        auth.session.id,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/readiness",
    response_model=ReadinessResponse,
    summary="Production Readiness checks and setup guides",
)
def admin_readiness(auth: AdminAuth, db: DbSession) -> ReadinessResponse:
    return service.build_readiness_response(db, get_settings())


@router.post(
    "/readiness/test-email",
    summary="Send a real SMTP test email",
)
def admin_test_email(
    payload: TestEmailRequest, auth: AdminCsrf, request: Request, db: DbSession
) -> dict[str, str]:
    message = service.send_test_email(
        db,
        get_settings(),
        payload,
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )
    return {"message": message}


@router.get(
    "/maintenance",
    response_model=AdminMaintenanceResponse,
    summary="Updates, backups, artifacts and maintenance commands",
)
def admin_maintenance(auth: AdminAuth, db: DbSession) -> AdminMaintenanceResponse:
    return service.build_maintenance(db, get_settings())


@router.post(
    "/maintenance/integrity-check",
    response_model=IntegrityCheckResponse,
    summary="Verify artifact files against stored SHA-256 checksums",
)
def admin_integrity_check(
    auth: AdminCsrf, request: Request, db: DbSession
) -> IntegrityCheckResponse:
    return service.run_integrity_check(
        db,
        get_settings(),
        ip_address=_client_ip(request),
        user_agent=_client_agent(request),
    )
