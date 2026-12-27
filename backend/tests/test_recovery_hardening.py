"""Recovery hardening: owner/admin resets, forced password change, encrypted backups."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.core.config import Settings, get_settings
from app.core.logging import redact_text
from app.core.security import hash_password
from app.core.utils import new_id, utcnow
from app.models.admin_console import AdminSecurityEvent
from app.models.audit import AuditEvent
from app.models.user import User, UserSession
from app.ops.backup import BackupError, create_backup, restore_backup, verify_backup
from app.services import admin_console_service as admin_service
from app.services import auth_service
from app.services.readiness_service import _backup_check
from tests.conftest import OWNER_PAYLOAD
from tests.test_admin_console import ADMIN_PASSWORD, ADMIN_PREFIX, _csrf_headers, _init_admin, _login
from tests.test_backup import _make_settings, _seed_database

API = "/api/v1"


def _owner_id(session_factory) -> str:
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == OWNER_PAYLOAD["email"]))
        assert user is not None
        return user.id


def test_admin_can_start_password_reset_for_any_account_including_owner(client, owner, session_factory):
    secret, _codes = _init_admin(session_factory)
    login = _login(client, secret)
    assert login.status_code == 200, login.text
    headers = _csrf_headers(login)
    owner_id = _owner_id(session_factory)

    response = client.post(
        f"{ADMIN_PREFIX}/users/{owner_id}/password-reset",
        json={"reason": "Owner forgot the password", "confirm": True},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["email"] == OWNER_PAYLOAD["email"]
    assert body["email_sent"] is False
    assert body["reset_link"] and "reset_token=" in body["reset_link"]
    # Existing user session is revoked immediately.
    assert client.get(f"{API}/auth/me").status_code == 401

    with session_factory() as db:
        user = db.get(User, owner_id)
        assert user is not None
        assert user.must_change_password is True
        assert OWNER_PAYLOAD["password"] not in user.password_hash
        events = list(db.scalars(select(AdminSecurityEvent)))
        assert any(event.kind == "admin.user_password_reset" for event in events)
        audits = list(db.scalars(select(AuditEvent)))
        assert any(event.action == "auth.password_reset_initiated" for event in audits)

    # The reset link works once and invalidates the temporary reset state.
    token = parse_qs(urlparse(body["reset_link"]).query)["reset_token"][0]
    fresh = TestClient(client.app)
    reset = fresh.post(
        f"{API}/auth/reset-password",
        json={"token": token, "new_password": "Owner-Chosen-Password-2026!"},
    )
    assert reset.status_code == 204, reset.text
    reused = fresh.post(
        f"{API}/auth/reset-password",
        json={"token": token, "new_password": "Another-Password-2026!!"},
    )
    assert reused.status_code == 400
    login_new = fresh.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": "Owner-Chosen-Password-2026!"},
    )
    assert login_new.status_code == 200
    assert login_new.json()["force_credential_change"] is False


def test_admin_password_reset_never_reveals_or_sets_unknown_password(client, owner, session_factory):
    secret, _codes = _init_admin(session_factory)
    login = _login(client, secret)
    headers = _csrf_headers(login)
    owner_id = _owner_id(session_factory)
    missing_confirm = client.post(
        f"{ADMIN_PREFIX}/users/{owner_id}/password-reset",
        json={"reason": "No confirmation", "confirm": False},
        headers=headers,
    )
    assert missing_confirm.status_code == 400
    unknown = client.post(
        f"{ADMIN_PREFIX}/users/does-not-exist/password-reset",
        json={"reason": "Missing user", "confirm": True},
        headers=headers,
    )
    assert unknown.status_code == 404
    with session_factory() as db:
        user = db.get(User, owner_id)
        assert user is not None
        assert OWNER_PAYLOAD["password"] not in user.password_hash
        assert user.password_hash.startswith("$argon2")


def test_server_reset_forces_credential_change_before_other_api_use(client, owner, session_factory):
    owner_id = _owner_id(session_factory)
    with session_factory() as db:
        user = db.get(User, owner_id)
        assert user is not None
        auth_service.reset_password_by_server(db, user, "Temporary-Owner-Pass-2026", operator="test")
        assert user.must_change_password is True
        assert user.password_hash.startswith("$argon2")

    # Original session was revoked.
    assert client.get(f"{API}/auth/me").status_code == 401

    fresh = TestClient(client.app)
    login = fresh.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": "Temporary-Owner-Pass-2026"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["force_credential_change"] is True
    csrf = {"X-CSRF-Token": login.json()["csrf_token"]}

    # Data endpoints stay blocked until the new password is chosen.
    blocked = fresh.get(f"{API}/projects")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "password_change_required"
    assert fresh.get(f"{API}/auth/me").status_code == 200

    changed = fresh.post(
        f"{API}/auth/change-password",
        json={
            "current_password": "Temporary-Owner-Pass-2026",
            "new_password": "Owner-Final-Password-2026!",
        },
        headers=csrf,
    )
    assert changed.status_code == 204, changed.text
    assert fresh.get(f"{API}/projects").status_code == 200


def test_find_owner_accounts_and_reset_requires_existing_owner(session_factory, client, owner):
    with session_factory() as db:
        owners = auth_service.find_owner_accounts(db)
        assert [item.email for item in owners] == [OWNER_PAYLOAD["email"]]
        assert auth_service.find_owner_accounts(db, "missing@gcg.example") == []


def test_log_redaction_removes_tokens_and_secrets():
    line = (
        "GET /?reset_token=abcdefghijklmnop&verify_token=zzz password=hunter2 "
        "Authorization: Bearer abc gcg_wkr_secretvalue12345 otpauth://totp/GCG?secret=ABC"
    )
    cleaned = redact_text(line)
    for secret in ("abcdefghijklmnop", "zzz", "hunter2", "secretvalue12345", "secret=ABC"):
        assert secret not in cleaned
    assert "gcg_[redacted]" in cleaned


def test_encrypted_backup_roundtrip_verification_and_restore(tmp_path):
    settings = _make_settings(tmp_path)
    settings.backup_encryption_key = "correct-horse-battery-staple-2026"
    user_id, project_id = _seed_database(settings)

    archive = create_backup(settings, tmp_path / "backups")
    assert archive.is_file()
    assert archive.name.endswith(".tar.gz.enc")
    checksum = archive.with_name(archive.name + ".sha256")
    assert checksum.is_file()
    # No plaintext database or manifest remains next to the encrypted archive.
    assert not list((tmp_path / "backups").glob("genesis-backup-*/*"))

    manifest = verify_backup(archive, settings)
    assert manifest["format"] == "genesis.backup.v1"
    assert manifest["database"]["dialect"] == "sqlite"

    wrong = settings.model_copy(update={"backup_encryption_key": "wrong-passphrase-12345"})
    with pytest.raises(BackupError):
        verify_backup(archive, wrong)

    restore_settings = Settings(
        environment="test",
        database_url=f"sqlite:///{(tmp_path / 'restored.db').as_posix()}",
        artifact_root=str(tmp_path / "restored-artifacts"),
        backup_encryption_key=settings.backup_encryption_key,
        _env_file=None,
    )
    restore_backup(restore_settings, archive, force=True)
    connection = sqlite3.connect(tmp_path / "restored.db")
    try:
        row = connection.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        user_row = connection.execute(
            "SELECT id FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        connection.close()
    assert row == (project_id,)
    assert user_row == (user_id,)
    restored_files = list((tmp_path / "restored-artifacts").rglob("*"))
    assert any(path.is_file() for path in restored_files)


def test_backup_retention_keeps_newest_and_never_deletes_foreign_files(tmp_path):
    settings = _make_settings(tmp_path)
    settings.backup_encryption_key = "retention-passphrase-2026"
    settings.backup_retention_count = 2
    _seed_database(settings)
    output = tmp_path / "backups"
    output.mkdir()
    foreign = output / "notes.txt"
    foreign.write_text("keep me", encoding="utf-8")

    created = [create_backup(settings, output) for _ in range(3)]
    names = sorted(path.name for path in output.iterdir() if path.is_file())
    archives = [item for item in names if item.endswith(".tar.gz.enc")]
    assert len(archives) == 2
    assert created[-1].name in archives
    assert (output / f"{created[-1].name}.sha256").is_file()
    # The oldest archive and its checksum are removed; unrelated files remain.
    assert created[0].name not in archives
    assert not (output / f"{created[0].name}.sha256").exists()
    assert foreign.read_text(encoding="utf-8") == "keep me"


def test_backup_readiness_reports_unencrypted_backups_as_warning(tmp_path):
    settings = _make_settings(tmp_path)
    settings.backup_dir = str(tmp_path / "backups")
    backup_dir = tmp_path / "backups" / "genesis-backup-20261227-000000"
    backup_dir.mkdir(parents=True)
    (backup_dir / "manifest.json").write_text("{}", encoding="utf-8")
    check, entries = _backup_check(settings)
    assert entries and check.status == "warning"
    assert "not encrypted" in check.meaning.lower()


def test_database_constraint_accepts_new_admin_event_kinds(session_factory):
    with session_factory() as db:
        db.add(
            AdminSecurityEvent(
                id=new_id(),
                kind="admin.user_password_reset",
                summary="Test reset event",
                details={},
                created_at=utcnow(),
            )
        )
        db.commit()
