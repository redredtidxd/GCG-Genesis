import json
import logging
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.core.errors import AppError, field_error
from app.core.rate_limit import RedisError, backend as rate_limit_backend
from app.core.security import (
    hash_password,
    hash_token,
    new_token,
    normalize_email,
    verify_dummy_password,
    verify_password,
)
from app.core.utils import new_id, utcnow
from app.models.artifact import Artifact
from app.models.audit import AuditEvent
from app.models.checkpoint import Checkpoint
from app.models.compute import ComputeEnvironment
from app.models.dataset import Dataset, DatasetVersion
from app.models.google_drive import GoogleDriveImport
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.source_import import ImportedResource, SourceImport
from app.models.tokenizer import Tokenizer
from app.models.training import TrainingJob
from app.models.tutorial import TutorialProgress
from app.models.user import AuthToken, User, UserSession
from app.models.worker import Worker
from app.schemas.auth import (
    AccountDeleteRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    ResendVerificationRequest,
    SessionListResponse,
    SessionResponse,
    SetupRequest,
    VerifyEmailRequest,
)
from app.services import audit_service, email_service

logger = logging.getLogger("genesis.auth")

_SENSITIVE_COLUMNS = {
    "password_hash",
    "token_hash",
    "csrf_token",
    "enrollment_token_hash",
}


class LoginThrottle:
    """Failed-attempt limiter shared through Redis when configured.

    Falls back to per-process memory when GENESIS_REDIS_URL is empty or Redis is
    unreachable, so authentication stays available during a Redis outage.
    """

    def __init__(
        self,
        name: str = "login",
        max_failures: int = 8,
        window_seconds: int = 900,
        max_keys: int = 5000,
    ) -> None:
        self.name = name
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._failures: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        attempts = [stamp for stamp in self._failures.get(key, []) if now - stamp < self.window_seconds]
        if attempts:
            self._failures[key] = attempts
            self._failures.move_to_end(key)
        else:
            self._failures.pop(key, None)
        return attempts

    def retry_after(self, key: str) -> int:
        store = rate_limit_backend()
        if store is not None:
            try:
                count, ttl = store.count(f"{self.name}:{key}")
                return max(1, ttl) if count >= self.max_failures else 0
            except RedisError:
                pass
        with self._lock:
            now = time.monotonic()
            attempts = self._prune(key, now)
            if len(attempts) < self.max_failures:
                return 0
            return max(1, int(self.window_seconds - (now - attempts[0])) + 1)

    def record_failure(self, key: str) -> None:
        store = rate_limit_backend()
        if store is not None:
            try:
                store.increment(f"{self.name}:{key}", self.window_seconds)
                # Keep a local window too so a Redis failure mid-window degrades safely.
            except RedisError:
                pass
        with self._lock:
            now = time.monotonic()
            attempts = self._prune(key, now)
            attempts.append(now)
            self._failures[key] = attempts
            self._failures.move_to_end(key)
            while len(self._failures) > self.max_keys:
                self._failures.popitem(last=False)

    def reset(self, key: str) -> None:
        store = rate_limit_backend()
        if store is not None:
            try:
                store.delete(f"{self.name}:{key}")
            except RedisError:
                pass
        with self._lock:
            self._failures.pop(key, None)

    def clear(self) -> None:
        store = rate_limit_backend()
        if store is not None:
            try:
                store.delete_prefix(f"{self.name}:")
            except RedisError:
                pass
        with self._lock:
            self._failures.clear()


login_throttle = LoginThrottle("login")
register_limiter = LoginThrottle("register", max_failures=20, window_seconds=900)
reset_limiter = LoginThrottle("reset", max_failures=20, window_seconds=900)


def _new_session(
    db: Session,
    user: User,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[str, UserSession]:
    settings = get_settings()
    raw_token = new_token()
    now = utcnow()
    session = UserSession(
        id=new_id(),
        user_id=user.id,
        token_hash=hash_token(raw_token),
        csrf_token=new_token(),
        user_agent=(user_agent or "")[:300] or None,
        ip_address=(ip_address or "")[:64] or None,
        last_seen_at=now,
        created_at=now,
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    return raw_token, session


def _issue_auth_token(db: Session, user: User, purpose: str, ttl: timedelta) -> str:
    now = utcnow()
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw = new_token(32)
    db.add(
        AuthToken(
            id=new_id(),
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            created_at=now,
            expires_at=now + ttl,
        )
    )
    return raw


def _consume_auth_token(db: Session, raw_token: str, purpose: str) -> AuthToken | None:
    token = db.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == hash_token(raw_token),
            AuthToken.purpose == purpose,
        )
    )
    now = utcnow()
    if token is None or token.used_at is not None or token.expires_at <= now:
        return None
    token.used_at = now
    return token


def set_session_cookie(response, raw_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def workspace_has_owner(db: Session) -> bool:
    return (db.scalar(select(func.count()).select_from(User)) or 0) > 0


def email_verification_required(settings: Settings | None = None) -> bool:
    return email_service.delivery_configured(settings or get_settings())


def _registration_disabled() -> AppError:
    return AppError(
        status_code=403,
        code="registration_disabled",
        message="Account registration is disabled on this Genesis instance.",
    )


def setup_owner(
    db: Session, payload: SetupRequest, *, user_agent: str | None = None, ip_address: str | None = None
) -> tuple[User, str, str]:
    if workspace_has_owner(db):
        raise AppError(
            status_code=409,
            code="setup_complete",
            message="This workspace already has an owner account. Sign in instead.",
        )

    now = utcnow()
    user = User(
        id=new_id(),
        email=normalize_email(payload.email),
        name=payload.name,
        password_hash=hash_password(payload.password),
        role="owner",
        email_verified_at=now,
        last_login_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        db.flush()
        raw_token, session = _new_session(
            db, user, user_agent=user_agent, ip_address=ip_address
        )
        db.add(session)
        db.commit()
    except IntegrityError:
        db.rollback()
        if workspace_has_owner(db):
            raise AppError(
                status_code=409,
                code="setup_complete",
                message="This workspace already has an owner account. Sign in instead.",
            ) from None
        raise AppError(
            status_code=409,
            code="setup_conflict",
            message="The workspace could not be set up. Try again.",
        ) from None

    db.refresh(user)
    return user, raw_token, session.csrf_token


def register_user(
    db: Session,
    payload: RegisterRequest,
    client_key: str,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str | None, str | None, bool, str | None]:
    """Create an account.

    Returns ``(user, raw_session_token, csrf_token, verification_required, dev_token)``.
    An account created while email delivery is disabled is signed in directly.
    When email delivery is configured, the address must be verified first.
    """

    settings = get_settings()
    if not settings.registration_enabled:
        raise _registration_disabled()
    if not workspace_has_owner(db):
        raise AppError(
            status_code=409,
            code="setup_required",
            message="Complete the first-run owner setup before creating more accounts.",
        )
    key = f"register:{client_key}"
    retry = register_limiter.retry_after(key)
    if retry > 0:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Too many account requests. Try again later.",
            headers={"Retry-After": str(retry)},
        )
    register_limiter.record_failure(key)

    email = normalize_email(payload.email)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise AppError(
            status_code=409,
            code="email_registered",
            message="An account with this email already exists. Sign in instead.",
            fields=[field_error("email", "This email is already registered.")],
        )

    now = utcnow()
    verification_required = email_verification_required(settings)
    user = User(
        id=new_id(),
        email=email,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role="member",
        email_verified_at=None if verification_required else now,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.flush()

    dev_token: str | None = None
    raw_token: str | None = None
    csrf_token: str | None = None
    if verification_required:
        token = _issue_auth_token(
            db,
            user,
            "email_verify",
            timedelta(hours=settings.email_verification_ttl_hours),
        )
        audit_service.record(
            db,
            owner_id=user.id,
            actor_id=user.id,
            action="auth.registered",
            resource_type="user",
            resource_id=user.id,
            summary=f"Registered account {user.email}; email verification pending.",
            details={"email_verification_required": True},
        )
        db.commit()
        try:
            email_service.send_verification_email(settings, to=user.email, token=token)
        except AppError:
            # The account and token exist; the owner can request another email later.
            logger.exception("verification_email_failed")
        if settings.environment != "production" and settings.email_delivery == "console":
            dev_token = token
    else:
        raw_token, session = _new_session(
            db, user, user_agent=user_agent, ip_address=ip_address
        )
        csrf_token = session.csrf_token
        user.last_login_at = now
        audit_service.record(
            db,
            owner_id=user.id,
            actor_id=user.id,
            action="auth.registered",
            resource_type="user",
            resource_id=user.id,
            summary=f"Registered account {user.email}.",
            details={},
        )
        db.commit()

    db.refresh(user)
    return user, raw_token, csrf_token, verification_required, dev_token


def login_user(
    db: Session,
    payload: LoginRequest,
    client_key: str,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, str]:
    settings = get_settings()
    email = normalize_email(payload.email)
    throttle_key = f"{client_key}:{email}"
    retry_after = login_throttle.retry_after(throttle_key)
    if retry_after > 0:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Too many sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_dummy_password(payload.password)
        login_throttle.record_failure(throttle_key)
        raise AppError(
            status_code=401,
            code="invalid_credentials",
            message="Email or password is incorrect.",
        )

    if not verify_password(payload.password, user.password_hash):
        login_throttle.record_failure(throttle_key)
        raise AppError(
            status_code=401,
            code="invalid_credentials",
            message="Email or password is incorrect.",
        )

    if user.suspended_at is not None:
        login_throttle.record_failure(throttle_key)
        raise AppError(
            status_code=403,
            code="account_suspended",
            message="This account is suspended. Contact the administrator.",
        )

    if email_verification_required(settings) and user.email_verified_at is None:
        raise AppError(
            status_code=403,
            code="email_not_verified",
            message="Verify your email address before signing in. Request a new verification email if needed.",
        )

    login_throttle.reset(throttle_key)
    # Housekeeping: expired sessions can no longer authenticate.
    db.execute(delete(UserSession).where(UserSession.expires_at < utcnow()))
    now = utcnow()
    user.last_login_at = now
    raw_token, session = _new_session(
        db, user, user_agent=user_agent, ip_address=ip_address
    )
    db.add(session)
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        summary=f"Signed in as {user.email}.",
        details={"ip_address": session.ip_address, "user_agent": (session.user_agent or "")[:120]},
    )
    db.commit()
    return user, raw_token, session.csrf_token


def resolve_session(db: Session, raw_token: str | None) -> tuple[User, UserSession] | None:
    if not raw_token or len(raw_token) > 512:
        return None

    session = db.scalar(
        select(UserSession)
        .options(joinedload(UserSession.user))
        .where(
            UserSession.token_hash == hash_token(raw_token),
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None or session.expires_at <= utcnow():
        return None
    if session.user.suspended_at is not None:
        return None
    return session.user, session


def revoke_session(db: Session, session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        db.commit()


def logout_user(db: Session, user: User, session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        audit_service.record(
            db,
            owner_id=user.id,
            actor_id=user.id,
            action="auth.logout",
            resource_type="user",
            resource_id=user.id,
            summary=f"Signed out {user.email}.",
            details={"session_id": session.id},
        )
        db.commit()


def update_profile(db: Session, user: User, name: str) -> User:
    if user.name != name:
        user.name = name
        user.updated_at = utcnow()
        db.commit()
        db.refresh(user)
    return user


def change_password(db: Session, user: User, session: UserSession, payload: ChangePasswordRequest) -> None:
    if not verify_password(payload.current_password, user.password_hash):
        raise AppError(
            status_code=400,
            code="invalid_current_password",
            message="Current password is incorrect.",
            fields=[field_error("current_password", "Current password is incorrect.")],
        )

    if verify_password(payload.new_password, user.password_hash):
        raise AppError(
            status_code=422,
            code="password_unchanged",
            message="The new password must be different from the current password.",
            fields=[field_error("new_password", "Choose a password that differs from the current one.")],
        )

    now = utcnow()
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.updated_at = now
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.id != session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.password_changed",
        resource_type="user",
        resource_id=user.id,
        summary="Changed account password and revoked other sessions.",
        details={},
    )
    db.commit()
    db.refresh(user)
    email_service.send_password_changed_email(get_settings(), to=user.email)


def request_password_reset(
    db: Session, payload: ForgotPasswordRequest, client_key: str
) -> tuple[str, str | None]:
    settings = get_settings()
    if not email_service.delivery_configured(settings):
        raise AppError(
            status_code=503,
            code="email_delivery_not_configured",
            message=(
                "Password recovery needs an email provider. Ask the administrator to configure SMTP."
            ),
        )
    key = f"reset:{client_key}"
    retry = reset_limiter.retry_after(key)
    if retry > 0:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Too many recovery requests. Try again later.",
            headers={"Retry-After": str(retry)},
        )
    reset_limiter.record_failure(key)

    message = (
        "If an account exists for that email, a password reset link has been sent. "
        "The link expires soon and can be used once."
    )
    email = normalize_email(payload.email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        return message, None

    token = _issue_auth_token(
        db, user, "password_reset", timedelta(minutes=settings.password_reset_ttl_minutes)
    )
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.password_reset_requested",
        resource_type="user",
        resource_id=user.id,
        summary=f"Requested a password reset for {user.email}.",
        details={},
    )
    db.commit()
    try:
        email_service.send_password_reset_email(settings, to=user.email, token=token)
    except AppError:
        # Keep the same generic response so delivery failures do not reveal accounts.
        logger.exception("password_reset_email_failed")
    dev_token = (
        token
        if settings.environment != "production" and settings.email_delivery == "console"
        else None
    )
    return message, dev_token


def reset_password(db: Session, payload: ResetPasswordRequest) -> None:
    token = _consume_auth_token(db, payload.token, "password_reset")
    if token is None:
        raise AppError(
            status_code=400,
            code="invalid_reset_token",
            message="This password reset link is invalid, expired, or already used. Request a new one.",
        )
    user = db.get(User, token.user_id)
    if user is None:
        raise AppError(
            status_code=400,
            code="invalid_reset_token",
            message="This password reset link is invalid, expired, or already used. Request a new one.",
        )
    if verify_password(payload.new_password, user.password_hash):
        raise AppError(
            status_code=422,
            code="password_unchanged",
            message="The new password must be different from the current password.",
            fields=[field_error("new_password", "Choose a password that differs from the current one.")],
        )
    now = utcnow()
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.updated_at = now
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == "password_reset",
            AuthToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.password_reset",
        resource_type="user",
        resource_id=user.id,
        summary=f"Completed password reset for {user.email}; all sessions were revoked.",
        details={},
    )
    db.commit()
    email_service.send_password_changed_email(get_settings(), to=user.email)


def verify_email(
    db: Session,
    payload: VerifyEmailRequest,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, str]:
    token = _consume_auth_token(db, payload.token, "email_verify")
    if token is None:
        raise AppError(
            status_code=400,
            code="invalid_verification_token",
            message="This verification link is invalid, expired, or already used.",
        )
    user = db.get(User, token.user_id)
    if user is None:
        raise AppError(
            status_code=400,
            code="invalid_verification_token",
            message="This verification link is invalid, expired, or already used.",
        )
    now = utcnow()
    user.email_verified_at = now
    user.last_login_at = now
    raw_token, session = _new_session(
        db, user, user_agent=user_agent, ip_address=ip_address
    )
    db.add(session)
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.email_verified",
        resource_type="user",
        resource_id=user.id,
        summary=f"Verified email for {user.email}.",
        details={},
    )
    db.commit()
    db.refresh(user)
    return user, raw_token, session.csrf_token


def resend_verification(
    db: Session, payload: ResendVerificationRequest, client_key: str
) -> tuple[str, str | None]:
    settings = get_settings()
    if not email_service.delivery_configured(settings):
        raise AppError(
            status_code=503,
            code="email_delivery_not_configured",
            message="Email verification needs an email provider. Ask the administrator to configure SMTP.",
        )
    key = f"reset:{client_key}"
    retry = reset_limiter.retry_after(key)
    if retry > 0:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Too many requests. Try again later.",
            headers={"Retry-After": str(retry)},
        )
    reset_limiter.record_failure(key)
    message = "If an unverified account exists for that email, a new verification link has been sent."
    user = db.scalar(select(User).where(User.email == normalize_email(payload.email)))
    if user is None or user.email_verified_at is not None:
        return message, None
    token = _issue_auth_token(
        db,
        user,
        "email_verify",
        timedelta(hours=settings.email_verification_ttl_hours),
    )
    db.commit()
    try:
        email_service.send_verification_email(settings, to=user.email, token=token)
    except AppError:
        logger.exception("verification_email_failed")
    dev_token = (
        token
        if settings.environment != "production" and settings.email_delivery == "console"
        else None
    )
    return message, dev_token


# ---------------------------------------------------------------------------
# Server-side and admin-initiated password recovery
# ---------------------------------------------------------------------------


def _revoke_all_sessions_and_reset_tokens(db: Session, user: User, now: datetime) -> int:
    result = db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.execute(
        update(AuthToken)
        .where(AuthToken.user_id == user.id, AuthToken.used_at.is_(None))
        .values(used_at=now)
    )
    return int(result.rowcount or 0)


def create_admin_password_reset_token(db: Session, user: User) -> tuple[str, datetime]:
    """Issue a single-use reset token, revoke sessions and require a password change.

    Called from the private admin console. The raw token is returned once and is
    stored only as a SHA-256 hash. It is never logged.
    """

    settings = get_settings()
    now = utcnow()
    _revoke_all_sessions_and_reset_tokens(db, user, now)
    raw = new_token(32)
    expires_at = now + timedelta(minutes=settings.password_reset_ttl_minutes)
    db.add(
        AuthToken(
            id=new_id(),
            user_id=user.id,
            purpose="password_reset",
            token_hash=hash_token(raw),
            created_at=now,
            expires_at=expires_at,
        )
    )
    user.must_change_password = True
    user.updated_at = now
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.password_reset_initiated",
        resource_type="user",
        resource_id=user.id,
        summary=f"Administrator initiated a password reset for {user.email}; sessions revoked.",
        details={"sessions_revoked": True, "must_change_password": True},
    )
    db.commit()
    return raw, expires_at


def reset_password_by_server(
    db: Session,
    user: User,
    new_password: str,
    *,
    operator: str = "server-cli",
) -> None:
    """Reset a workspace account password from the server CLI (owner recovery).

    The operator sets a new password interactively; it is stored only as an
    Argon2id hash. The account must choose another password on next sign-in.
    """

    now = utcnow()
    user.password_hash = hash_password(new_password)
    user.must_change_password = True
    user.password_changed_at = now
    user.updated_at = now
    revoked = _revoke_all_sessions_and_reset_tokens(db, user, now)
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.password_reset_server",
        resource_type="user",
        resource_id=user.id,
        summary=f"Password reset for {user.email} from the server CLI ({operator}); forced change pending.",
        details={"operator": operator, "sessions_revoked": revoked, "must_change_password": True},
    )
    db.commit()
    logger.warning(
        "account_password_reset_server user_id=%s sessions_revoked=%s",
        user.id,
        revoked,
    )


def find_owner_accounts(db: Session, email: str | None = None) -> list[User]:
    """Find workspace owner accounts for recovery. Optionally narrow by exact email."""

    query = select(User).where(User.role == "owner")
    if email:
        query = select(User).where(User.email == normalize_email(email))
    return list(db.scalars(query.order_by(User.created_at.asc(), User.id.asc()).limit(20)))


# ---------------------------------------------------------------------------
# Active session management
# ---------------------------------------------------------------------------


def list_sessions(db: Session, user: User, current_session_id: str | None) -> SessionListResponse:
    now = utcnow()
    rows = list(
        db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .order_by(UserSession.created_at.desc())
            .limit(100)
        )
    )
    return SessionListResponse(
        sessions=[
            SessionResponse(
                id=row.id,
                created_at=row.created_at,
                expires_at=row.expires_at,
                last_seen_at=row.last_seen_at,
                ip_address=row.ip_address,
                user_agent=row.user_agent,
                current=row.id == current_session_id,
            )
            for row in rows
        ]
    )


def revoke_other_sessions(db: Session, user: User, current_session: UserSession) -> SessionListResponse:
    now = utcnow()
    result = db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.id != current_session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    audit_service.record(
        db,
        owner_id=user.id,
        actor_id=user.id,
        action="auth.sessions_revoked",
        resource_type="user",
        resource_id=user.id,
        summary=f"Signed out {int(result.rowcount or 0)} other session(s).",
        details={"revoked_count": int(result.rowcount or 0)},
    )
    db.commit()
    return list_sessions(db, user, current_session.id)


def revoke_session_by_id(
    db: Session, user: User, session_id: str, current_session_id: str
) -> bool:
    target = db.scalar(
        select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user.id)
    )
    if target is None:
        raise AppError(status_code=404, code="session_not_found", message="Session not found.")
    if target.revoked_at is None:
        target.revoked_at = utcnow()
        audit_service.record(
            db,
            owner_id=user.id,
            actor_id=user.id,
            action="auth.session_revoked",
            resource_type="user",
            resource_id=user.id,
            summary="Signed out one session.",
            details={"session_id": target.id},
        )
        db.commit()
    return target.id == current_session_id


# ---------------------------------------------------------------------------
# Personal data export and account deletion
# ---------------------------------------------------------------------------


def _serialize(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, (list, dict)):
        return json.loads(json.dumps(value, default=str))
    return value


def _export_table(db: Session, model: Any, owner_id: str) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(model).where(model.owner_id == owner_id)))
    result: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {}
        for column in model.__table__.columns:
            if column.name in _SENSITIVE_COLUMNS:
                continue
            item[column.name] = _serialize(getattr(row, column.name))
        result.append(item)
    return result


def export_account_data(db: Session, user: User) -> dict[str, Any]:
    """Build a portable JSON export of the account's personal workspace data.

    Secrets (password hash, session tokens, CSRF tokens, enrollment secrets) and
    artifact file bytes are never included. Artifact metadata and checksums are
    included so the owner can identify stored files.
    """

    return {
        "format": "genesis.account-export.v1",
        "generated_at": _serialize(utcnow()),
        "account": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
            "email_verified": user.email_verified,
            "created_at": _serialize(user.created_at),
            "last_login_at": _serialize(user.last_login_at),
        },
        "projects": _export_table(db, Project, user.id),
        "models": _export_table(db, RegisteredModel, user.id),
        "model_versions": _export_table(db, ModelVersion, user.id)
        if hasattr(ModelVersion, "owner_id")
        else [
            {
                "id": version.id,
                "model_id": version.model_id,
                "version": version.version,
                "param_count": version.param_count,
                "created_at": _serialize(version.created_at),
            }
            for version in db.scalars(
                select(ModelVersion).where(
                    ModelVersion.model_id.in_(
                        select(RegisteredModel.id).where(RegisteredModel.owner_id == user.id)
                    )
                )
            )
        ],
        "datasets": _export_table(db, Dataset, user.id),
        "dataset_versions": _export_table(db, DatasetVersion, user.id)
        if hasattr(DatasetVersion, "owner_id")
        else [
            {
                "id": version.id,
                "dataset_id": version.dataset_id,
                "version": version.version,
                "record_count": version.record_count,
                "created_at": _serialize(version.created_at),
            }
            for version in db.scalars(
                select(DatasetVersion).where(
                    DatasetVersion.dataset_id.in_(
                        select(Dataset.id).where(Dataset.owner_id == user.id)
                    )
                )
            )
        ],
        "tokenizers": _export_table(db, Tokenizer, user.id),
        "training_jobs": _export_table(db, TrainingJob, user.id),
        "checkpoints": _export_table(db, Checkpoint, user.id),
        "workers": _export_table(db, Worker, user.id),
        "compute_environments": _export_table(db, ComputeEnvironment, user.id),
        "source_imports": _export_table(db, SourceImport, user.id),
        "imported_resources": _export_table(db, ImportedResource, user.id),
        "artifacts": _export_table(db, Artifact, user.id),
        "audit_events": _export_table(db, AuditEvent, user.id),
        "tutorial_progress": _export_table(db, TutorialProgress, user.id),
        "google_drive_imports": _export_table(db, GoogleDriveImport, user.id),
        "sessions": [
            {
                "id": session.id,
                "created_at": _serialize(session.created_at),
                "expires_at": _serialize(session.expires_at),
                "revoked_at": _serialize(session.revoked_at),
                "user_agent": session.user_agent,
                "ip_address": session.ip_address,
            }
            for session in db.scalars(
                select(UserSession).where(UserSession.user_id == user.id)
            )
        ],
    }


def delete_account(
    db: Session, user: User, payload: AccountDeleteRequest
) -> None:
    if not payload.confirm:
        raise AppError(
            status_code=400,
            code="confirmation_required",
            message="Confirm account deletion before continuing.",
            fields=[field_error("confirm", "Confirm that you want to delete the account.")],
        )
    if not verify_password(payload.password, user.password_hash):
        raise AppError(
            status_code=400,
            code="invalid_password",
            message="Password is incorrect.",
            fields=[field_error("password", "Password is incorrect.")],
        )

    from app.core.storage import ArtifactStore
    from app.core.config import get_settings as _settings

    storage_keys = list(
        db.scalars(select(Artifact.storage_key).where(Artifact.owner_id == user.id))
    )
    was_owner = user.role == "owner"
    user_id = user.id

    db.delete(user)
    db.flush()
    if was_owner:
        successor = db.scalar(
            select(User).order_by(User.created_at.asc(), User.id.asc()).limit(1)
        )
        if successor is not None:
            successor.role = "owner"
    db.commit()

    store = ArtifactStore(_settings().artifact_root)
    for key in set(storage_keys):
        remaining = (
            db.scalar(select(func.count(Artifact.id)).where(Artifact.storage_key == key)) or 0
        )
        if remaining == 0:
            try:
                store.remove(key)
            except ValueError:
                continue
    logger.info("account_deleted user_id=%s", user_id)
