"""Private owner admin console: independent auth, TOTP, sessions and operations."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.core.admin_security import decrypt_secret, encrypt_secret, ensure_admin_key
from app.core.config import Settings, get_settings
from app.core.errors import AppError, field_error
from app.core.security import (
    constant_time_equal,
    hash_password,
    hash_token,
    new_token,
    verify_dummy_password,
    verify_password,
)
from app.core.totp import (
    generate_recovery_codes,
    generate_totp_secret,
    normalize_recovery_code,
    provisioning_uri,
    verify_totp,
)
from app.core.utils import new_id, utcnow
from app.models.admin_console import AdminAccount, AdminSecurityEvent, AdminSession
from app.models.artifact import Artifact
from app.models.compute import ComputeEnvironment
from app.models.google_drive import GoogleDriveConnection
from app.models.model import ModelVersion, RegisteredModel
from app.models.training import TrainingJob
from app.models.user import User, UserSession
from app.models.worker import RemoteComputeJob, Worker
from app.schemas.admin_console import (
    AdminAlert,
    AdminCounts,
    AdminInfrastructureResponse,
    AdminMaintenanceResponse,
    AdminModelsResponse,
    AdminOverviewResponse,
    AdminSecurityEventResponse,
    AdminSecurityResponse,
    AdminSessionResponse,
    AdminStateResponse,
    AdminSystemResponse,
    ArtifactStats,
    BackupFile,
    ConsoleUserListResponse,
    ConsoleUserResponse,
    InfrastructureAgent,
    InfrastructureWorker,
    IntegrityCheckResponse,
    ReadinessResponse,
    ServiceState,
    TaskCounts,
    TestEmailRequest,
    TrainingCounts,
    TrainingRow,
    UserPasswordResetRequest,
    UserPasswordResetResponse,
    UserSuspendRequest,
    WorkerCounts,
)
from app.core.logging import redact_text
from app.core.rate_limit import redis_status
from app.services import auth_service, email_service
from app.services.agent_release_service import agent_distribution_state
from app.services.auth_service import LoginThrottle
from app.services.readiness_service import (
    BACKUP_DEFAULT_DIR,
    _backup_check,
    _is_public_host,
    _public_host,
    build_readiness,
    database_version,
    migrations_state,
    public_https_probe,
    systemd_state,
)

logger = logging.getLogger("genesis.admin")

STARTED_AT = utcnow()
STARTED_MONOTONIC = time.monotonic()

admin_ip_throttle = LoginThrottle("admin_login", max_failures=10, window_seconds=900)


def clear_admin_throttles() -> None:
    admin_ip_throttle.clear()


# ---------------------------------------------------------------------------
# Initialization / recovery (CLI)
# ---------------------------------------------------------------------------


def admin_initialized(db: Session) -> bool:
    return db.scalar(select(AdminAccount.id).limit(1)) is not None


def _hash_recovery_code(code: str) -> str:
    return hash_token(f"admin-recovery:{normalize_recovery_code(code)}")


def _new_recovery_records(codes: list[str]) -> list[dict[str, Any]]:
    return [{"hash": _hash_recovery_code(code), "used_at": None} for code in codes]


def initialize_admin(db: Session, settings: Settings, password: str) -> tuple[str, str, list[str]]:
    """Create the single admin account. Returns (totp_secret, otpauth_uri, recovery_codes)."""

    if admin_initialized(db):
        raise AppError(
            status_code=409,
            code="admin_already_initialized",
            message="The admin console is already initialized. Use the recover command to reset access.",
        )
    ensure_admin_key(settings)
    secret = generate_totp_secret()
    recovery_codes = generate_recovery_codes()
    now = utcnow()
    account = AdminAccount(
        id=new_id(),
        password_hash=hash_password(password),
        totp_secret_encrypted=encrypt_secret(settings, secret),
        recovery_codes=_new_recovery_records(recovery_codes),
        failed_attempts=0,
        password_changed_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(account)
    db.add(
        AdminSecurityEvent(
            id=new_id(),
            kind="admin.initialized",
            summary="Admin console account initialized from the server CLI.",
            details={},
            created_at=now,
        )
    )
    db.commit()
    return secret, provisioning_uri(secret), recovery_codes


def recover_admin(db: Session, settings: Settings, password: str) -> tuple[str, str, list[str]]:
    """Reset admin password, TOTP and recovery codes. Revokes every admin session."""

    account = db.scalar(select(AdminAccount).limit(1))
    if account is None:
        raise AppError(
            status_code=404,
            code="admin_not_initialized",
            message="The admin console is not initialized. Run the init command instead.",
        )
    ensure_admin_key(settings)
    secret = generate_totp_secret()
    recovery_codes = generate_recovery_codes()
    now = utcnow()
    account.password_hash = hash_password(password)
    account.totp_secret_encrypted = encrypt_secret(settings, secret)
    account.totp_last_used_step = None
    account.recovery_codes = _new_recovery_records(recovery_codes)
    account.failed_attempts = 0
    account.locked_until = None
    account.password_changed_at = now
    account.updated_at = now
    db.execute(
        update(AdminSession)
        .where(AdminSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.add(
        AdminSecurityEvent(
            id=new_id(),
            kind="admin.password_reset",
            summary="Admin credentials recovered from the server CLI; all admin sessions revoked.",
            details={},
            created_at=now,
        )
    )
    db.commit()
    return secret, provisioning_uri(secret), recovery_codes


# ---------------------------------------------------------------------------
# Login, sessions, CSRF
# ---------------------------------------------------------------------------


def _client_meta(ip_address: str | None, user_agent: str | None) -> tuple[str | None, str | None]:
    return ((ip_address or "")[:64] or None), ((user_agent or "")[:300] or None)


def _event(
    db: Session,
    *,
    kind: str,
    summary: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AdminSecurityEvent(
            id=new_id(),
            kind=kind,
            ip_address=(ip_address or "")[:64] or None,
            user_agent=(user_agent or "")[:300] or None,
            summary=summary[:300],
            details=details or {},
            created_at=utcnow(),
        )
    )


def _record_failure(
    db: Session,
    settings: Settings,
    account: AdminAccount,
    *,
    ip_address: str | None,
    user_agent: str | None,
    reason: str,
) -> AppError:
    now = utcnow()
    account.failed_attempts = (account.failed_attempts or 0) + 1
    account.updated_at = now
    locked = False
    if account.failed_attempts >= settings.admin_max_failed_attempts:
        account.locked_until = now + timedelta(minutes=settings.admin_lockout_minutes)
        locked = True
        _event(
            db,
            kind="admin.locked",
            summary=(
                f"Admin login locked for {settings.admin_lockout_minutes} minutes after "
                f"{account.failed_attempts} failed attempts."
            ),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reason": reason},
        )
    else:
        _event(
            db,
            kind="admin.login_failed",
            summary=f"Failed admin login attempt ({reason}).",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reason": reason, "attempt": account.failed_attempts},
        )
    db.commit()
    if locked:
        return AppError(
            status_code=429,
            code="admin_locked",
            message="Too many failed attempts. The admin console is temporarily locked. Try again later.",
            headers={"Retry-After": str(settings.admin_lockout_minutes * 60)},
        )
    return AppError(
        status_code=401,
        code="invalid_admin_credentials",
        message="Invalid administrative credentials.",
    )


def authenticate_admin(
    db: Session,
    settings: Settings,
    *,
    password: str,
    totp_code: str | None,
    recovery_code: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> tuple[str, AdminSession]:
    ip_address, user_agent = _client_meta(ip_address, user_agent)
    throttle_key = f"admin:{ip_address or 'unknown'}"
    retry = admin_ip_throttle.retry_after(throttle_key)
    if retry > 0:
        raise AppError(
            status_code=429,
            code="rate_limited",
            message="Too many admin sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry)},
        )

    account = db.scalar(select(AdminAccount).limit(1))
    if account is None:
        verify_dummy_password(password)
        raise AppError(
            status_code=503,
            code="admin_not_initialized",
            message="The admin console is not initialized. Run the admin init command on the server.",
        )

    now = utcnow()
    if account.locked_until is not None and account.locked_until > now:
        remaining = max(1, int((account.locked_until - now).total_seconds()) + 1)
        admin_ip_throttle.record_failure(throttle_key)
        raise AppError(
            status_code=429,
            code="admin_locked",
            message="Too many failed attempts. The admin console is temporarily locked. Try again later.",
            headers={"Retry-After": str(remaining)},
        )

    if not verify_password(password, account.password_hash):
        admin_ip_throttle.record_failure(throttle_key)
        raise _record_failure(
            db, settings, account, ip_address=ip_address, user_agent=user_agent, reason="password"
        )

    matched_step: int | None = None
    if recovery_code:
        normalized_hash = _hash_recovery_code(recovery_code)
        records: list[dict[str, Any]] = list(account.recovery_codes or [])
        matched_index = next(
            (
                index
                for index, item in enumerate(records)
                if not item.get("used_at") and constant_time_equal(str(item.get("hash")), normalized_hash)
            ),
            None,
        )
        if matched_index is None:
            admin_ip_throttle.record_failure(throttle_key)
            raise _record_failure(
                db, settings, account, ip_address=ip_address, user_agent=user_agent, reason="recovery_code"
            )
        records[matched_index] = {
            **records[matched_index],
            "used_at": now.isoformat().replace("+00:00", "Z"),
        }
        account.recovery_codes = records
    else:
        try:
            secret = decrypt_secret(settings, account.totp_secret_encrypted)
        except AppError:
            raise
        valid, matched_step = verify_totp(secret, totp_code or "")
        if not valid or matched_step is None:
            admin_ip_throttle.record_failure(throttle_key)
            raise _record_failure(
                db, settings, account, ip_address=ip_address, user_agent=user_agent, reason="totp"
            )
        if account.totp_last_used_step is not None and matched_step <= account.totp_last_used_step:
            admin_ip_throttle.record_failure(throttle_key)
            raise _record_failure(
                db, settings, account, ip_address=ip_address, user_agent=user_agent, reason="totp_replay"
            )

    admin_ip_throttle.reset(throttle_key)
    account.failed_attempts = 0
    account.locked_until = None
    account.last_login_at = now
    account.updated_at = now
    if matched_step is not None:
        account.totp_last_used_step = matched_step

    db.execute(update(AdminSession).where(AdminSession.expires_at < now, AdminSession.revoked_at.is_(None)).values(revoked_at=now))
    raw_token = new_token()
    session = AdminSession(
        id=new_id(),
        token_hash=hash_token(raw_token),
        csrf_token=new_token(),
        ip_address=ip_address,
        user_agent=user_agent,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(hours=settings.admin_session_ttl_hours),
    )
    db.add(session)
    _event(
        db,
        kind="admin.login",
        summary="Admin signed in to the console.",
        ip_address=ip_address,
        user_agent=user_agent,
        details={"second_factor": "recovery_code" if recovery_code else "totp", "session_id": session.id},
    )
    db.commit()
    return raw_token, session


def _idle_deadline(session: AdminSession, settings: Settings) -> datetime:
    return session.last_seen_at + timedelta(minutes=settings.admin_session_idle_minutes)


def resolve_admin_session(db: Session, raw_token: str | None, settings: Settings) -> AdminSession | None:
    if not raw_token or len(raw_token) > 512:
        return None
    session = db.scalar(
        select(AdminSession).where(
            AdminSession.token_hash == hash_token(raw_token),
            AdminSession.revoked_at.is_(None),
        )
    )
    if session is None:
        return None
    now = utcnow()
    if session.expires_at <= now or _idle_deadline(session, settings) <= now:
        session.revoked_at = now
        db.commit()
        return None
    session.last_seen_at = now
    db.commit()
    return session


def admin_login_throttle_key(ip_address: str | None) -> str:
    return f"admin:{ip_address or 'unknown'}"


def logout_admin(
    db: Session, session: AdminSession, *, ip_address: str | None, user_agent: str | None
) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        ip_address, user_agent = _client_meta(ip_address, user_agent)
        _event(
            db,
            kind="admin.logout",
            summary="Admin signed out.",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"session_id": session.id},
        )
        db.commit()


def list_admin_sessions(db: Session, current_id: str | None) -> list[AdminSessionResponse]:
    now = utcnow()
    rows = list(
        db.scalars(
            select(AdminSession)
            .where(AdminSession.revoked_at.is_(None), AdminSession.expires_at > now)
            .order_by(AdminSession.created_at.desc())
            .limit(50)
        )
    )
    settings = get_settings()
    result: list[AdminSessionResponse] = []
    for row in rows:
        if row.last_seen_at + timedelta(minutes=settings.admin_session_idle_minutes) <= now:
            continue
        result.append(
            AdminSessionResponse(
                id=row.id,
                created_at=row.created_at,
                expires_at=row.expires_at,
                last_seen_at=row.last_seen_at,
                ip_address=row.ip_address,
                user_agent=row.user_agent,
                current=row.id == current_id,
            )
        )
    return result


def revoke_admin_session(
    db: Session, session_id: str, current_id: str, *, ip_address: str | None, user_agent: str | None
) -> bool:
    target = db.get(AdminSession, session_id)
    if target is None:
        raise AppError(status_code=404, code="session_not_found", message="Session not found.")
    if target.revoked_at is None:
        target.revoked_at = utcnow()
        ip_address, user_agent = _client_meta(ip_address, user_agent)
        _event(
            db,
            kind="admin.session_revoked",
            summary="Revoked one admin session.",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"session_id": session_id},
        )
        db.commit()
    return target.id == current_id


def revoke_other_admin_sessions(
    db: Session, current_id: str, *, ip_address: str | None, user_agent: str | None
) -> None:
    now = utcnow()
    result = db.execute(
        update(AdminSession)
        .where(AdminSession.revoked_at.is_(None), AdminSession.id != current_id)
        .values(revoked_at=now)
    )
    ip_address, user_agent = _client_meta(ip_address, user_agent)
    _event(
        db,
        kind="admin.session_revoked_others",
        summary=f"Revoked {int(result.rowcount or 0)} other admin session(s).",
        ip_address=ip_address,
        user_agent=user_agent,
        details={"revoked_count": int(result.rowcount or 0)},
    )
    db.commit()


def build_admin_state(
    db: Session, settings: Settings, raw_token: str | None, https_active: bool
) -> AdminStateResponse:
    initialized = admin_initialized(db)
    session = resolve_admin_session(db, raw_token, settings) if initialized else None
    return AdminStateResponse(
        initialized=initialized,
        authenticated=session is not None,
        csrf_token=session.csrf_token if session else None,
        idle_timeout_minutes=settings.admin_session_idle_minutes,
        https_required=settings.is_production or settings.cookie_secure,
        https_active=https_active,
    )


# ---------------------------------------------------------------------------
# Overview, users, infrastructure, models, system, security, maintenance
# ---------------------------------------------------------------------------


def _service(name: str, status: str, detail: str) -> ServiceState:
    return ServiceState(name=name, status=status, detail=detail)  # type: ignore[arg-type]


def _status_counts(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(TrainingJob.status, func.count(TrainingJob.id)).group_by(TrainingJob.status)
    ).all()
    return {str(status): int(count) for status, count in rows}


def _worker_status(settings: Settings) -> ServiceState:
    state, detail = systemd_state("genesis-worker", settings)
    return _service("genesis-worker", state, detail)


def _db_service(db: Session) -> ServiceState:
    try:
        db.execute(select(func.count(User.id)))
        dialect = db.bind.dialect.name if db.bind is not None else "unknown"
        return _service("Database", "ok", f"Connected ({dialect}).")
    except SQLAlchemyError:
        db.rollback()
        return _service("Database", "error", "The database is not reachable.")


def _migration_service(db: Session) -> ServiceState:
    state, detail, _ = migrations_state(db)
    return _service("Migrations", state, detail)


def _caddy_service(settings: Settings) -> ServiceState:
    state, detail = systemd_state("caddy", settings)
    return _service("Caddy", state, detail)


def _https_service(settings: Settings) -> ServiceState:
    probe = public_https_probe(settings)
    return _service("HTTPS", str(probe["status"]), str(probe["detail"]))


def _user_counts(db: Session) -> AdminCounts:
    now = utcnow()
    total = int(db.scalar(select(func.count(User.id))) or 0)
    suspended = int(db.scalar(select(func.count(User.id)).where(User.suspended_at.is_not(None))) or 0)
    recent = int(
        db.scalar(select(func.count(User.id)).where(User.created_at > now - timedelta(days=30))) or 0
    )
    return AdminCounts(total=total, active=max(0, total - suspended), suspended=suspended, recent=recent)


def _worker_counts(db: Session) -> WorkerCounts:
    now = utcnow()
    total = int(db.scalar(select(func.count(Worker.id))) or 0)
    # A worker is online only when its status is online AND its heartbeat is fresh.
    online = int(
        db.scalar(
            select(func.count(Worker.id)).where(
                Worker.status == "online",
                Worker.heartbeat_expires_at.is_not(None),
                Worker.heartbeat_expires_at > now,
            )
        )
        or 0
    )
    return WorkerCounts(total=total, online=online)


def _training_counts(db: Session) -> TrainingCounts:
    counts = _status_counts(db)
    return TrainingCounts(
        running=counts.get("running", 0),
        queued=counts.get("queued", 0),
        failed=counts.get("failed", 0),
        completed=counts.get("completed", 0),
    )


def build_overview(db: Session, settings: Settings) -> AdminOverviewResponse:
    readiness = build_readiness(db, settings)
    services = [
        _service("API", "ok", f"Running GCG Genesis {__version__}."),
        _db_service(db),
        _migration_service(db),
        _worker_status(settings),
        _caddy_service(settings),
        _https_service(settings),
    ]
    alerts: list[AdminAlert] = []
    for check in readiness.checks:
        if check.status == "error":
            alerts.append(AdminAlert(severity="error", title=check.name, detail=check.missing or check.meaning))
        elif check.status in {"warning", "not_configured", "manual"}:
            alerts.append(AdminAlert(severity="warning", title=check.name, detail=check.missing or check.meaning))
    alerts = alerts[:12]
    if not alerts:
        alerts.append(AdminAlert(severity="info", title="No open alerts", detail="All production readiness checks are ok."))
    return AdminOverviewResponse(
        version=__version__,
        environment=settings.environment,
        uptime_seconds=int(time.monotonic() - STARTED_MONOTONIC),
        started_at=STARTED_AT,
        public_app_url=settings.public_app_url,
        services=services,
        users=_user_counts(db),
        workers=_worker_counts(db),
        training=_training_counts(db),
        alerts=alerts,
        readiness=readiness.summary,
    )


def _console_user(row: User, active_sessions: int) -> ConsoleUserResponse:
    return ConsoleUserResponse(
        id=row.id,
        email=row.email,
        name=row.name,
        role=row.role,
        email_verified=row.email_verified,
        suspended=row.suspended_at is not None,
        suspended_at=row.suspended_at,
        suspended_reason=row.suspended_reason,
        created_at=row.created_at,
        last_login_at=row.last_login_at,
        active_sessions=active_sessions,
    )


def list_console_users(
    db: Session, *, search: str = "", limit: int = 50, offset: int = 0
) -> ConsoleUserListResponse:
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    conditions = []
    needle = search.strip().lower()
    if needle:
        pattern = f"%{needle}%"
        conditions.append(or_(func.lower(User.email).like(pattern), func.lower(User.name).like(pattern)))
    total = int(db.scalar(select(func.count(User.id)).where(*conditions)) or 0)
    rows = list(
        db.scalars(
            select(User)
            .where(*conditions)
            .order_by(User.created_at.desc(), User.id.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    now = utcnow()
    session_counts = dict(
        db.execute(
            select(UserSession.user_id, func.count(UserSession.id))
            .where(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
            .group_by(UserSession.user_id)
        ).all()
    )
    return ConsoleUserListResponse(
        items=[_console_user(row, int(session_counts.get(row.id, 0))) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def set_user_suspended(
    db: Session,
    user_id: str,
    payload: UserSuspendRequest,
    *,
    suspend: bool,
    ip_address: str | None,
    user_agent: str | None,
) -> ConsoleUserResponse:
    if not payload.confirm:
        raise AppError(
            status_code=400,
            code="confirmation_required",
            message="Confirm this account action before continuing.",
            fields=[field_error("confirm", "Confirm that you want to change this account.")],
        )
    user = db.get(User, user_id)
    if user is None:
        raise AppError(status_code=404, code="user_not_found", message="User not found.")
    now = utcnow()
    ip_address, user_agent = _client_meta(ip_address, user_agent)
    if suspend:
        user.suspended_at = now
        user.suspended_reason = payload.reason[:300]
        user.updated_at = now
        db.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        _event(
            db,
            kind="admin.user_suspended",
            summary=f"Suspended user {user.email}.",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"user_id": user.id, "reason": payload.reason[:300]},
        )
    else:
        user.suspended_at = None
        user.suspended_reason = None
        user.updated_at = now
        _event(
            db,
            kind="admin.user_reactivated",
            summary=f"Reactivated user {user.email}.",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"user_id": user.id},
        )
    db.commit()
    db.refresh(user)
    active = int(
        db.scalar(
            select(func.count(UserSession.id)).where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
        )
        or 0
    )
    return _console_user(user, active)


def start_user_password_reset(
    db: Session,
    settings: Settings,
    user_id: str,
    payload: UserPasswordResetRequest,
    *,
    ip_address: str | None,
    user_agent: str | None,
) -> UserPasswordResetResponse:
    """Start a secure password reset for any workspace account (including owner).

    Revokes active sessions, creates a single-use expiring token and forces a
    password change. When SMTP works the link is emailed and never returned; when
    email is unavailable the link is shown once to the authenticated admin so it
    can be delivered by another trusted channel. Existing passwords are never read.
    """

    if not payload.confirm:
        raise AppError(
            status_code=400,
            code="confirmation_required",
            message="Confirm this password reset before continuing.",
            fields=[field_error("confirm", "Confirm that you want to reset this password.")],
        )
    user = db.get(User, user_id)
    if user is None:
        raise AppError(status_code=404, code="user_not_found", message="User not found.")
    ip_address, user_agent = _client_meta(ip_address, user_agent)
    token, expires_at = auth_service.create_admin_password_reset_token(db, user)
    link = email_service.account_reset_url(settings, token)
    email_sent = False
    email_error: str | None = None
    if email_service.delivery_configured(settings):
        try:
            email_service.send_password_reset_email(settings, to=user.email, token=token)
            email_sent = True
        except AppError as exc:
            email_error = exc.message
    _event(
        db,
        kind="admin.user_password_reset",
        summary=(
            f"Admin started a password reset for {user.email}; sessions revoked and change forced."
            + (" Reset email sent." if email_sent else f" Email not sent: {email_error}")
            if email_error
            else f"Admin started a password reset for {user.email}; sessions revoked and change forced."
            + (" Reset email sent." if email_sent else " No email provider configured.")
        ),
        ip_address=ip_address,
        user_agent=user_agent,
        details={
            "user_id": user.id,
            "reason": payload.reason[:300],
            "email_sent": email_sent,
            "link_returned": not email_sent,
        },
    )
    db.commit()
    message = (
        f"Reset email sent to {user.email}. The link works once and expires automatically."
        if email_sent
        else (
            f"A one-time reset link was generated for {user.email}. "
            "Copy it now: it is shown only once and is not stored in plain text."
            + (f" Email delivery failed: {email_error}" if email_error else "")
        )
    )
    return UserPasswordResetResponse(
        user_id=user.id,
        email=user.email,
        message=message,
        reset_link=None if email_sent else link,
        email_sent=email_sent,
        expires_at=expires_at,
        must_change_password=True,
    )


def _owner_emails(db: Session) -> dict[str, str]:
    return {user_id: email for user_id, email in db.execute(select(User.id, User.email)).all()}


def _infra_workers(db: Session, limit: int = 50) -> list[InfrastructureWorker]:
    emails = _owner_emails(db)
    now = utcnow()
    rows = list(db.scalars(select(Worker).order_by(Worker.created_at.desc()).limit(limit)))
    items: list[InfrastructureWorker] = []
    for row in rows:
        fresh = bool(row.heartbeat_expires_at is not None and row.heartbeat_expires_at > now)
        if row.status == "online":
            connection = "online" if fresh else "stale"
        else:
            connection = row.status
        items.append(
            InfrastructureWorker(
                id=row.id,
                name=row.display_name or row.name,
                owner_email=emails.get(row.owner_id),
                status=row.status,
                enabled=row.enabled,
                last_heartbeat_at=row.last_heartbeat_at,
                heartbeat_fresh=fresh,
                connection_status=connection,
                cpu_count=row.cpu_count,
                ram_total_mb=row.ram_total_mb,
                gpu_info=row.gpu_info,
            )
        )
    return items


def _infra_agents(db: Session, limit: int = 50) -> list[InfrastructureAgent]:
    emails = _owner_emails(db)
    rows = list(
        db.scalars(select(ComputeEnvironment).order_by(ComputeEnvironment.created_at.desc()).limit(limit))
    )
    return [
        InfrastructureAgent(
            id=row.id,
            name=row.name,
            owner_email=emails.get(row.owner_id),
            provider=row.provider,
            status=row.status,
            runtime_status=row.runtime_status,
            agent_version=row.agent_version,
            last_heartbeat_at=row.last_heartbeat_at,
        )
        for row in rows
    ]


def build_infrastructure(db: Session, settings: Settings) -> AdminInfrastructureResponse:
    from app.services.system_service import detect_local_hardware

    services = [
        _service("API", "ok", f"FastAPI process running version {__version__}."),
        _db_service(db),
        _migration_service(db),
        _caddy_service(settings),
        _worker_status(settings),
        _https_service(settings),
    ]
    counts = _status_counts(db)
    tasks = TaskCounts(
        queued=counts.get("queued", 0),
        running=counts.get("running", 0),
        completed=counts.get("completed", 0),
        failed=counts.get("failed", 0),
        cancelled=counts.get("cancelled", 0),
    )
    return AdminInfrastructureResponse(
        services=services,
        resources=detect_local_hardware(db),
        database=_db_service(db),
        migrations=_migration_service(db),
        https=_https_service(settings),
        workers=_infra_workers(db),
        agents=_infra_agents(db),
        tasks=tasks,
    )


def build_models(db: Session, settings: Settings) -> AdminModelsResponse:
    emails = _owner_emails(db)
    counts = _status_counts(db)
    rows = db.execute(
        select(TrainingJob, RegisteredModel.name)
        .outerjoin(RegisteredModel, RegisteredModel.id == TrainingJob.model_id)
        .order_by(TrainingJob.created_at.desc())
        .limit(25)
    ).all()
    recent = [
        TrainingRow(
            id=job.id,
            model_name=model_name or "(deleted model)",
            owner_email=emails.get(job.owner_id),
            status=job.status,
            strategy=job.strategy,
            current_step=job.current_step,
            max_steps=job.max_steps,
            train_loss=job.train_loss,
            error_message=job.error_message,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )
        for job, model_name in rows
    ]
    workers = _worker_counts(db)
    return AdminModelsResponse(
        registered_models=int(db.scalar(select(func.count(RegisteredModel.id))) or 0),
        model_versions=int(db.scalar(select(func.count(ModelVersion.id))) or 0),
        running=counts.get("running", 0),
        queued=counts.get("queued", 0),
        failed=counts.get("failed", 0),
        completed=counts.get("completed", 0),
        cancelled=counts.get("cancelled", 0),
        workers_total=workers.total,
        workers_online=workers.online,
        remote_jobs_queued=int(
            db.scalar(select(func.count(RemoteComputeJob.id)).where(RemoteComputeJob.status == "queued")) or 0
        ),
        remote_jobs_running=int(
            db.scalar(select(func.count(RemoteComputeJob.id)).where(RemoteComputeJob.status == "running")) or 0
        ),
        workers=_infra_workers(db, limit=25),
        recent_trainings=recent,
    )


_SECRET_LINE = re.compile(
    r"(?i)(password|passwd|secret|token|authorization|cookie|api[_-]?key|totp)\s*([=:])\s*\S+"
)
_TOKEN_VALUE = re.compile(r"\bgcg_[A-Za-z0-9_\-\.]{8,}")


def redact_log_line(line: str) -> str:
    return redact_text(line)[:400]


def _read_app_logs(settings: Settings, max_lines: int = 80) -> tuple[list[str], ServiceState] | None:
    """Read rotating application log files. Does not need journald permissions."""

    log_dir = settings.log_dir or ("/var/log/genesis" if os.name != "nt" else "")
    if not log_dir or settings.environment == "test":
        return None
    directory = Path(log_dir)
    if not directory.is_dir():
        return None
    lines: list[str] = []
    sources: list[str] = []
    for name in ("api.log", "worker.log"):
        path = directory / name
        if not path.is_file():
            continue
        sources.append(name)
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                tail = handle.readlines()[-max_lines:]
            for raw in tail:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    record = json.loads(raw)
                    level = str(record.get("level") or "info").upper()
                    logger_name = str(record.get("logger") or "genesis")
                    message = str(record.get("message") or "")
                    stamp = str(record.get("timestamp") or "")
                    lines.append(redact_log_line(f"{stamp} {level} {logger_name} {message}"))
                except ValueError:
                    lines.append(redact_log_line(raw))
        except OSError:
            continue
    if not sources:
        return None
    return (
        lines[-max_lines:],
        _service(
            "Logs",
            "ok",
            f"Read {len(sources)} application log file(s) from {directory} (secrets redacted, rotation enabled).",
        ),
    )


def filtered_logs(settings: Settings) -> tuple[list[str], ServiceState]:
    app_logs = _read_app_logs(settings)
    if app_logs is not None:
        return app_logs
    if settings.environment == "test" or os.name == "nt":
        return (
            ["Filtered logs are not available from this environment."],
            _service("Logs", "unverifiable", "Application log files are not available in this environment."),
        )
    executable = shutil.which("journalctl")
    if not executable:
        return (
            ["No application log files found and journalctl is not installed."],
            _service("Logs", "unverifiable", "No application log files found and journalctl is not installed."),
        )
    try:
        result = subprocess.run(
            [executable, "-u", "genesis-api", "-n", "60", "--no-pager", "-o", "cat"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return (
            ["Could not read the genesis-api journal."],
            _service("Logs", "unverifiable", "Could not read the genesis-api journal."),
        )
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        message = detail[0] if detail else "journalctl returned an error."
        return (
            [
                "Application log files were not found. The systemd journal is not readable by the "
                "genesis service user (no journal access, no elevated permissions granted).",
                f"Detail: {message[:160]}",
            ],
            _service(
                "Logs",
                "unverifiable",
                "No application log files in the configured log directory; journald is not readable by the service user. Configure GENESIS_LOG_DIR and restart.",
            ),
        )
    lines = [redact_log_line(line) for line in (result.stdout or "").splitlines()[-60:] if line.strip()]
    return lines, _service("Logs", "ok", f"Last {len(lines)} line(s) of genesis-api journal (secrets redacted).")


def build_system(db: Session, settings: Settings) -> AdminSystemResponse:
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    redis_ok, _redis_detail = redis_status()
    config: dict[str, Any] = {
        "environment": settings.environment,
        "public_app_url": settings.public_app_url,
        "allowed_origins": settings.allowed_origins_list,
        "allowed_hosts": settings.allowed_hosts_list,
        "cookie_secure": settings.cookie_secure,
        "allow_insecure_http": settings.allow_insecure_http,
        "expose_docs": settings.expose_docs,
        "registration_enabled": settings.registration_enabled,
        "email_delivery": settings.email_delivery,
        "smtp_host": settings.smtp_host or None,
        "smtp_port": settings.smtp_port,
        "smtp_starttls": settings.smtp_starttls,
        "smtp_username_configured": bool(settings.smtp_username),
        "smtp_password_configured": bool(settings.smtp_password),
        "google_oauth_client_id_configured": bool(settings.google_oauth_client_id),
        "google_oauth_client_secret_configured": bool(settings.google_oauth_client_secret),
        "google_drive_redirect_uri": settings.google_drive_redirect_uri
        or f"{settings.public_app_url.rstrip('/')}{settings.api_prefix}/integrations/google-drive/callback",
        "integration_encryption_key_configured": bool(settings.integration_encryption_key),
        "database_dialect": dialect,
        "database_revision": database_version(db),
        "session_ttl_hours": settings.session_ttl_hours,
        "admin_session_idle_minutes": settings.admin_session_idle_minutes,
        "admin_session_ttl_hours": settings.admin_session_ttl_hours,
        "training_inline_execution": settings.training_inline_execution,
        "evaluation_inline_execution": settings.evaluation_inline_execution,
        "pipeline_inline_execution": settings.pipeline_inline_execution,
        "artifact_root": settings.artifact_root,
        "backup_dir": settings.backup_dir or BACKUP_DEFAULT_DIR,
        "backup_encryption_configured": bool(settings.backup_encryption_key),
        "backup_retention_count": settings.backup_retention_count,
        "log_dir": settings.log_dir or ("/var/log/genesis" if os.name != "nt" else None),
        "redis_configured": bool(settings.redis_url),
        "redis_shared_limits": redis_ok,
        "agent_dist_dir": settings.agent_dist_dir or None,
        "max_upload_bytes": settings.max_upload_bytes,
        "max_storage_bytes": settings.max_storage_bytes,
        "version": __version__,
    }
    logs, logs_service = filtered_logs(settings)
    drive_connections = int(db.scalar(select(func.count(GoogleDriveConnection.id))) or 0)
    agent_status, agent_detail = agent_distribution_state(settings)
    integrations = [
        _service(
            "SMTP",
            "ok" if settings.email_delivery == "smtp" and settings.smtp_host else "not_configured",
            "SMTP is configured (send a test email to verify delivery)." if settings.email_delivery == "smtp" and settings.smtp_host else "Email delivery is not configured.",
        ),
        _service(
            "Google Drive",
            "ok" if settings.google_oauth_client_id and settings.google_oauth_client_secret and settings.integration_encryption_key else "not_configured",
            f"{drive_connections} connected Drive account(s)."
            if settings.google_oauth_client_id and settings.google_oauth_client_secret
            else "Google OAuth credentials are not configured.",
        ),
        _service("Compute agents", agent_status, agent_detail),
        _service(
            "Admin console",
            "ok" if admin_initialized(db) else "not_configured",
            "Private admin account initialized." if admin_initialized(db) else "Admin account not initialized (run the CLI).",
        ),
    ]
    services = [
        _service("API", "ok", f"GCG Genesis {__version__}."),
        _db_service(db),
        _migration_service(db),
        _caddy_service(settings),
        _worker_status(settings),
        logs_service,
    ]
    return AdminSystemResponse(
        version=__version__,
        environment=settings.environment,
        config=config,
        services=services,
        logs=logs,
        integrations=integrations,
    )


def _event_response(row: AdminSecurityEvent) -> AdminSecurityEventResponse:
    return AdminSecurityEventResponse(
        id=row.id,
        kind=row.kind,
        ip_address=row.ip_address,
        user_agent=row.user_agent,
        summary=row.summary,
        details=row.details,
        created_at=row.created_at,
    )


def build_security(db: Session, settings: Settings, current_session_id: str | None) -> AdminSecurityResponse:
    now = utcnow()
    events = list(
        db.scalars(
            select(AdminSecurityEvent)
            .order_by(AdminSecurityEvent.created_at.desc(), AdminSecurityEvent.id.desc())
            .limit(100)
        )
    )
    failed_recent = int(
        db.scalar(
            select(func.count(AdminSecurityEvent.id)).where(
                AdminSecurityEvent.kind == "admin.login_failed",
                AdminSecurityEvent.created_at > now - timedelta(hours=24),
            )
        )
        or 0
    )
    account = db.scalar(select(AdminAccount).limit(1))
    return AdminSecurityResponse(
        sessions=list_admin_sessions(db, current_session_id),
        events=[_event_response(row) for row in events],
        failed_attempts_recent=failed_recent,
        account_failed_attempts=int(account.failed_attempts) if account else 0,
        locked_until=account.locked_until if account else None,
        config={
            "https_required_for_admin": settings.is_production or settings.cookie_secure,
            "cookie_secure": settings.cookie_secure,
            "cookie_httponly": True,
            "cookie_samesite_admin": "strict",
            "cookie_samesite_user": "lax",
            "csrf_enabled": True,
            "totp_enforced": True,
            "totp_step_seconds": 30,
            "totp_replay_protection": True,
            "recovery_codes_total": len(account.recovery_codes or []) if account else 0,
            "recovery_codes_remaining": sum(
                1 for item in (account.recovery_codes or []) if not item.get("used_at")
            )
            if account
            else 0,
            "idle_timeout_minutes": settings.admin_session_idle_minutes,
            "session_ttl_hours": settings.admin_session_ttl_hours,
            "max_failed_attempts": settings.admin_max_failed_attempts,
            "lockout_minutes": settings.admin_lockout_minutes,
            "admin_key_file": str(Path(settings.admin_key_file)),
            "admin_key_exists": Path(settings.admin_key_file).is_file(),
            "origin_validation": True,
            "rate_limit_backend": "redis" if redis_status()[0] else "in_memory",
            "rate_limit_redis_configured": bool(settings.redis_url),
            "csp": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'self' ws: wss:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        },
    )


def _parse_version(value: str) -> tuple[int, ...]:
    digits = re.findall(r"\d+", value or "")
    return tuple(int(part) for part in digits[:3]) if digits else (0,)


def _update_check(settings: Settings) -> ServiceState:
    """Compare only backend releases with the API version.

    GitHub releases also carry agent packages tagged ``agent-vX.Y.Z``. Those are
    a separate component (Compute Agent) and must never be reported as a newer
    backend release.
    """

    if settings.environment == "test" or not settings.readiness_live_checks:
        return _service(
            "Update check",
            "unverifiable",
            "Live update check is disabled in this environment. Current version: " + __version__,
        )
    url = f"https://api.github.com/repos/{settings.agent_github_repo}/releases?per_page=30"
    try:
        request = urllib.request.Request(  # noqa: S310
            url,
            headers={"User-Agent": f"GCG-Genesis/{__version__}", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(request, timeout=4) as response:  # noqa: S310
            payload = json.loads(response.read().decode("utf-8", errors="ignore") or "[]")
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
        return _service(
            "Update check",
            "unverifiable",
            f"Could not reach GitHub releases ({type(exc).__name__}). Current version: {__version__}",
        )
    releases = payload if isinstance(payload, list) else []
    backend_tags: list[str] = []
    agent_tags: list[str] = []
    for item in releases:
        if not isinstance(item, dict):
            continue
        tag = str(item.get("tag_name") or "").strip()
        if not tag:
            continue
        if tag.lower().startswith("agent-v"):
            agent_tags.append(tag)
        else:
            backend_tags.append(tag)
    agent_note = f" Latest agent release: {agent_tags[0]} (separate component; update agents from the Workers page)." if agent_tags else ""
    if not backend_tags:
        return _service(
            "Update check",
            "ok",
            f"No newer backend release published on GitHub. Installed backend: {__version__}." + agent_note,
        )
    newest = max(backend_tags, key=_parse_version)
    if _parse_version(newest) > _parse_version(__version__):
        return _service(
            "Update check",
            "warning",
            f"Newer backend release available: {newest} (installed {__version__})." + agent_note,
        )
    return _service(
        "Update check",
        "ok",
        f"Installed backend {__version__} is up to date with the latest backend release ({newest})." + agent_note,
    )


def build_maintenance(db: Session, settings: Settings) -> AdminMaintenanceResponse:
    backup_status, backups = _backup_check(settings)
    artifact_count = int(db.scalar(select(func.count(Artifact.id))) or 0)
    artifact_bytes = int(db.scalar(select(func.coalesce(func.sum(Artifact.size_bytes), 0))) or 0)
    return AdminMaintenanceResponse(
        version=__version__,
        update_check=_update_check(settings),
        backups=[
            BackupFile(name=item["name"], size_bytes=int(item["size_bytes"]), modified_at=item["modified_at"])
            for item in backups
        ],
        backup_status=_service("Backups", backup_status.status, backup_status.details or backup_status.meaning),
        artifacts=ArtifactStats(count=artifact_count, total_bytes=artifact_bytes),
        commands=[
            "sudo systemctl restart genesis-api genesis-worker",
            "sudo systemctl status genesis-api genesis-worker caddy postgresql --no-pager",
            "sudo -u genesis /opt/genesis/backend/.venv/bin/python -m alembic upgrade head",
            "sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis",
            "sudo journalctl -u genesis-api -n 100 --no-pager",
            "sudo journalctl -u genesis-worker -n 100 --no-pager",
        ],
    )


def run_integrity_check(
    db: Session,
    settings: Settings,
    *,
    ip_address: str | None,
    user_agent: str | None,
) -> IntegrityCheckResponse:
    root = Path(settings.artifact_root).resolve()
    try:
        db.execute(select(func.count(User.id)))
        db_ok = True
    except SQLAlchemyError:
        db.rollback()
        db_ok = False
    rows = list(
        db.execute(
            select(Artifact.id, Artifact.storage_key, Artifact.sha256, Artifact.size_bytes)
            .order_by(Artifact.created_at.desc())
            .limit(200)
        )
    )
    missing = 0
    mismatched = 0
    for _id, storage_key, sha256, size_bytes in rows:
        candidate = (root / storage_key).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            missing += 1
            continue
        if not candidate.is_file():
            missing += 1
            continue
        try:
            if candidate.stat().st_size != int(size_bytes):
                mismatched += 1
                continue
            digest = hashlib.sha256()
            with candidate.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != sha256:
                mismatched += 1
        except OSError:
            missing += 1
    if not db_ok:
        detail = "Database check failed."
    elif missing or mismatched:
        detail = f"Checked {len(rows)} artifact file(s): {missing} missing, {mismatched} mismatched."
    else:
        detail = f"Checked {len(rows)} artifact file(s): all present and matching their SHA-256 checksum."
    now = utcnow()
    ip_address, user_agent = _client_meta(ip_address, user_agent)
    _event(
        db,
        kind="admin.integrity_check",
        summary=detail,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"checked": len(rows), "missing": missing, "mismatched": mismatched, "db_ok": db_ok},
    )
    db.commit()
    return IntegrityCheckResponse(
        checked=len(rows),
        missing=missing,
        mismatched=mismatched,
        db_ok=db_ok,
        detail=detail,
        checked_at=now,
    )


def send_test_email(
    db: Session,
    settings: Settings,
    payload: TestEmailRequest,
    *,
    ip_address: str | None,
    user_agent: str | None,
) -> str:
    if not payload.confirm:
        raise AppError(
            status_code=400,
            code="confirmation_required",
            message="Confirm that you want to send a real test email.",
            fields=[field_error("confirm", "Confirm the test email.")],
        )
    try:
        recipient = TypeAdapter(EmailStr).validate_python(payload.to.strip())
    except ValidationError:
        raise AppError(
            status_code=422,
            code="invalid_email",
            message="Enter a valid email address.",
            fields=[field_error("to", "Enter a valid email address.")],
        ) from None
    ip_address, user_agent = _client_meta(ip_address, user_agent)
    try:
        email_service.send_email(
            settings,
            to=str(recipient),
            subject="GCG Genesis admin test email",
            body=(
                "This is a test email sent from the GCG Genesis admin console.\n\n"
                f"Public URL: {settings.public_app_url}\n"
                "If you received this message, SMTP delivery works."
            ),
        )
    except AppError:
        _event(
            db,
            kind="admin.test_email",
            summary=f"Test email to {recipient} failed.",
            ip_address=ip_address,
            user_agent=user_agent,
            details={"to": str(recipient), "success": False},
        )
        db.commit()
        raise
    _event(
        db,
        kind="admin.test_email",
        summary=f"Test email sent to {recipient}.",
        ip_address=ip_address,
        user_agent=user_agent,
        details={"to": str(recipient), "success": True},
    )
    db.commit()
    return f"SMTP accepted the test message for {recipient}. Check the recipient inbox and spam folder."


def build_readiness_response(db: Session, settings: Settings) -> ReadinessResponse:
    return build_readiness(db, settings)


def admin_console_https_active(request_scheme: str, settings: Settings, forwarded_proto: str | None = None) -> bool:
    if request_scheme == "https":
        return True
    if forwarded_proto and forwarded_proto.split(",")[0].strip().lower() == "https":
        return True
    return bool(settings.public_app_url.lower().startswith("https://") and not settings.is_production and False)


def admin_console_requires_https(settings: Settings) -> bool:
    return settings.is_production or settings.cookie_secure
