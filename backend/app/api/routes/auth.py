import json

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.deps import CsrfAuth, CurrentAuth, DbSession
from app.core.config import get_settings
from app.schemas.auth import (
    AccountDeleteRequest,
    AuthResponse,
    AuthStateResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    PasswordResetResponse,
    ProfileUpdateRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    ResendVerificationRequest,
    SessionListResponse,
    SetupRequest,
    UserResponse,
    VerifyEmailRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _client_key(request: Request) -> str:
    # Trust the direct peer. Configure a trusted proxy before relying on
    # X-Forwarded-For in a multi-instance production deployment.
    return request.client.host if request.client else "unknown"


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    agent = request.headers.get("user-agent")
    ip = request.client.host if request.client else None
    return ((agent or "")[:300] or None), ((ip or "")[:64] or None)


@router.get(
    "/state",
    response_model=AuthStateResponse,
    summary="Read workspace setup and sign-in state",
)
def read_auth_state(request: Request, response: Response, db: DbSession) -> AuthStateResponse:
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    common = {
        "registration_enabled": settings.registration_enabled,
        "email_verification_required": auth_service.email_verification_required(settings),
    }

    if not auth_service.workspace_has_owner(db):
        if raw_token:
            auth_service.clear_session_cookie(response, settings)
        return AuthStateResponse(setup_required=True, authenticated=False, **common)

    resolved = auth_service.resolve_session(db, raw_token)
    if resolved is None:
        if raw_token:
            auth_service.clear_session_cookie(response, settings)
        return AuthStateResponse(setup_required=False, authenticated=False, **common)

    user, session = resolved
    return AuthStateResponse(
        setup_required=False,
        authenticated=True,
        user=UserResponse.model_validate(user),
        csrf_token=session.csrf_token,
        **common,
    )


@router.post(
    "/setup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create the first workspace owner",
    responses={409: {"description": "The workspace already has an owner."}},
)
def setup_workspace(payload: SetupRequest, request: Request, response: Response, db: DbSession) -> AuthResponse:
    user, raw_token, csrf_token = auth_service.setup_owner(
        db, payload, user_agent=_client_meta(request)[0], ip_address=_client_meta(request)[1]
    )
    auth_service.set_session_cookie(response, raw_token, get_settings())
    return AuthResponse(
        user=UserResponse.model_validate(user),
        csrf_token=csrf_token,
    )


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new account",
    responses={409: {"description": "Email already registered or setup required."}},
)
def register_account(
    payload: RegisterRequest, request: Request, response: Response, db: DbSession
) -> RegisterResponse:
    agent, ip = _client_meta(request)
    user, raw_token, csrf_token, verification_required, dev_token = auth_service.register_user(
        db, payload, _client_key(request), user_agent=agent, ip_address=ip
    )
    if raw_token:
        auth_service.set_session_cookie(response, raw_token, get_settings())
    return RegisterResponse(
        verification_required=verification_required,
        message=(
            "Account created. Verify your email address to sign in."
            if verification_required
            else "Account created and signed in."
        ),
        email=user.email,
        user=None if verification_required else UserResponse.model_validate(user),
        csrf_token=None if verification_required else csrf_token,
        dev_verification_token=dev_token,
    )


@router.post("/login", response_model=AuthResponse, summary="Sign in with email and password")
def login(payload: LoginRequest, request: Request, response: Response, db: DbSession) -> AuthResponse:
    agent, ip = _client_meta(request)
    user, raw_token, csrf_token = auth_service.login_user(
        db, payload, _client_key(request), user_agent=agent, ip_address=ip
    )
    auth_service.set_session_cookie(response, raw_token, get_settings())
    return AuthResponse(
        user=UserResponse.model_validate(user),
        csrf_token=csrf_token,
        force_credential_change=bool(user.must_change_password),
    )


@router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="End the current session")
def logout(auth: CsrfAuth, db: DbSession, response: Response) -> Response:
    auth_service.logout_user(db, auth.user, auth.session)
    auth_service.clear_session_cookie(response, get_settings())
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=AuthResponse, summary="Read the signed-in account")
def read_me(auth: CurrentAuth) -> AuthResponse:
    return AuthResponse(
        user=UserResponse.model_validate(auth.user),
        csrf_token=auth.session.csrf_token,
        force_credential_change=bool(auth.user.must_change_password),
    )


@router.patch("/profile", response_model=UserResponse, summary="Update the account display name")
def update_profile(payload: ProfileUpdateRequest, auth: CsrfAuth, db: DbSession) -> UserResponse:
    user = auth_service.update_profile(db, auth.user, payload.name)
    return UserResponse.model_validate(user)


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change the password and revoke other sessions",
)
def change_password(payload: ChangePasswordRequest, auth: CsrfAuth, db: DbSession) -> None:
    auth_service.change_password(db, auth.user, auth.session, payload)


@router.post(
    "/forgot-password",
    response_model=PasswordResetResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a one-time password recovery link",
)
def forgot_password(
    payload: ForgotPasswordRequest, request: Request, db: DbSession
) -> PasswordResetResponse:
    message, dev_token = auth_service.request_password_reset(db, payload, _client_key(request))
    return PasswordResetResponse(message=message, dev_token=dev_token)


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Set a new password with a one-time recovery token",
)
def reset_password(payload: ResetPasswordRequest, db: DbSession) -> None:
    auth_service.reset_password(db, payload)


@router.post(
    "/verify-email",
    response_model=AuthResponse,
    summary="Verify an email address with a one-time token and sign in",
)
def verify_email(payload: VerifyEmailRequest, request: Request, response: Response, db: DbSession) -> AuthResponse:
    agent, ip = _client_meta(request)
    user, raw_token, csrf_token = auth_service.verify_email(
        db, payload, user_agent=agent, ip_address=ip
    )
    auth_service.set_session_cookie(response, raw_token, get_settings())
    return AuthResponse(
        user=UserResponse.model_validate(user),
        csrf_token=csrf_token,
        force_credential_change=bool(user.must_change_password),
    )


@router.post(
    "/resend-verification",
    response_model=PasswordResetResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send a new email verification link",
)
def resend_verification(
    payload: ResendVerificationRequest, request: Request, db: DbSession
) -> PasswordResetResponse:
    message, dev_token = auth_service.resend_verification(db, payload, _client_key(request))
    return PasswordResetResponse(message=message, dev_token=dev_token)


@router.get(
    "/sessions",
    response_model=SessionListResponse,
    summary="List active sessions for the signed-in account",
)
def list_sessions(auth: CurrentAuth, db: DbSession) -> SessionListResponse:
    return auth_service.list_sessions(db, auth.user, auth.session.id)


@router.post(
    "/sessions/revoke-others",
    response_model=SessionListResponse,
    summary="Sign out every other active session",
)
def revoke_other_sessions(auth: CsrfAuth, db: DbSession) -> SessionListResponse:
    return auth_service.revoke_other_sessions(db, auth.user, auth.session)


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke one active session owned by the account",
)
def revoke_session(session_id: str, auth: CsrfAuth, db: DbSession, response: Response) -> Response:
    was_current = auth_service.revoke_session_by_id(
        db, auth.user, session_id, auth.session.id
    )
    if was_current:
        auth_service.clear_session_cookie(response, get_settings())
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get(
    "/account/export",
    summary="Export personal account data as a JSON download",
)
def export_account(auth: CurrentAuth, db: DbSession) -> JSONResponse:
    payload = auth_service.export_account_data(db, auth.user)
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": 'attachment; filename="genesis-account-export.json"',
        },
    )


@router.post(
    "/account/delete",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete the account and all data owned by it",
)
def delete_account(
    payload: AccountDeleteRequest, auth: CsrfAuth, db: DbSession, response: Response
) -> Response:
    auth_service.delete_account(db, auth.user, payload)
    auth_service.clear_session_cookie(response, get_settings())
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
