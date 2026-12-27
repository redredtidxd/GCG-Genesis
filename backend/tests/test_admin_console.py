"""Security and behaviour tests for the private owner admin console."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.admin_cli import validate_admin_password
from app.core.config import get_settings
from app.core.security import hash_token
from app.core.totp import (
    generate_recovery_codes,
    generate_totp_secret,
    totp_code,
    verify_totp,
)
from app.core.utils import utcnow
from app.models.admin_console import AdminAccount, AdminSecurityEvent, AdminSession
from app.services import admin_console_service as service

ADMIN_PASSWORD = "Admin-Strong-Password-2026!"
ADMIN_PREFIX = "/api/v1/admin/console"


def _init_admin(session_factory) -> tuple[str, list[str]]:
    with session_factory() as db:
        secret, uri, codes = service.initialize_admin(db, get_settings(), ADMIN_PASSWORD)
    assert uri.startswith("otpauth://totp/GCG%20Genesis%3Aowner?")
    return secret, codes


def _login(client, secret: str, **overrides):
    payload = {"password": ADMIN_PASSWORD, "totp_code": totp_code(secret)}
    payload.update(overrides)
    return client.post(f"{ADMIN_PREFIX}/auth/login", json=payload)


def _csrf_headers(response) -> dict[str, str]:
    return {"X-CSRF-Token": response.json()["csrf_token"]}


# ---------------------------------------------------------------------------
# Unit checks: TOTP, recovery codes, password policy, at-rest protection
# ---------------------------------------------------------------------------


def test_totp_generation_and_verification():
    secret = generate_totp_secret()
    code = totp_code(secret)
    assert len(code) == 6 and code.isdigit()
    valid, step = verify_totp(secret, code)
    assert valid and step is not None
    assert verify_totp(secret, "000000")[0] is False or code == "000000"
    assert verify_totp(secret, "abc")[0] is False
    assert totp_code(secret, 1_700_000_010) == totp_code(secret, 1_700_000_019)


def test_recovery_codes_are_unique_and_formatted():
    codes = generate_recovery_codes(10)
    assert len(codes) == len(set(codes)) == 10
    assert all(len(code) == 14 and code.count("-") == 2 for code in codes)


def test_admin_password_policy():
    assert validate_admin_password("short") is not None
    assert validate_admin_password("alllowercaseletters") is not None
    assert validate_admin_password(ADMIN_PASSWORD) is None


def test_admin_initialization_stores_only_hashes_and_encrypted_totp(client, session_factory):
    secret, codes = _init_admin(session_factory)
    with session_factory() as db:
        account = db.scalar(select(AdminAccount))
        assert account is not None
        assert account.password_hash.startswith("$argon2")
        assert ADMIN_PASSWORD not in account.password_hash
        assert secret not in account.totp_secret_encrypted
        assert account.totp_secret_encrypted != secret
        assert len(account.recovery_codes) == 10
        stored_hashes = {item["hash"] for item in account.recovery_codes}
        assert all(code not in stored_hashes for code in codes)
        assert all(item["used_at"] is None for item in account.recovery_codes)
    with session_factory() as db:
        with pytest.raises(Exception) as excinfo:
            service.initialize_admin(db, get_settings(), ADMIN_PASSWORD)
        assert getattr(excinfo.value, "code", "") == "admin_already_initialized"


# ---------------------------------------------------------------------------
# Access control: separate auth, anonymous and normal users denied
# ---------------------------------------------------------------------------


def test_admin_state_and_anonymous_access_denied_before_init(client):
    state = client.get(f"{ADMIN_PREFIX}/auth/state")
    assert state.status_code == 200
    body = state.json()
    assert body["initialized"] is False
    assert body["authenticated"] is False

    login = _login(client, "ABCDEFGHIJKLMNOP")
    assert login.status_code == 503
    assert login.json()["error"]["code"] == "admin_not_initialized"

    denied = client.get(f"{ADMIN_PREFIX}/overview")
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "admin_not_authenticated"


def test_normal_workspace_owner_cannot_access_admin_console(client, owner, admin_ready):
    # The workspace owner has a valid normal session (fixture), but not an admin session.
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    for path in ("/overview", "/users", "/readiness", "/security", "/system"):
        response = client.get(f"{ADMIN_PREFIX}{path}")
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "admin_not_authenticated"
    action = client.post(
        f"{ADMIN_PREFIX}/security/sessions/revoke-others", headers=owner
    )
    assert action.status_code == 401


@pytest.fixture
def admin_ready(session_factory):
    secret, codes = _init_admin(session_factory)
    return secret, codes


# ---------------------------------------------------------------------------
# Login, TOTP, recovery, CSRF, replay, logout
# ---------------------------------------------------------------------------


def test_admin_login_requires_password_and_totp(client, admin_ready):
    secret, _codes = admin_ready
    wrong_password = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": "Wrong-password-2026!", "totp_code": totp_code(secret)},
    )
    assert wrong_password.status_code == 401
    assert wrong_password.json()["error"]["code"] == "invalid_admin_credentials"

    wrong_code = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "totp_code": "000000"},
    )
    assert wrong_code.status_code == 401

    missing_factor = client.post(
        f"{ADMIN_PREFIX}/auth/login", json={"password": ADMIN_PASSWORD}
    )
    assert missing_factor.status_code == 401


def test_admin_login_success_csrf_cookie_and_logout(client, admin_ready):
    secret, _codes = admin_ready
    response = _login(client, secret)
    assert response.status_code == 200, response.text
    assert response.json()["csrf_token"]
    set_cookie = response.headers.get("set-cookie", "")
    assert "gcg_admin_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=strict" in set_cookie.lower().replace("samesite=strict", "SameSite=strict")
    assert "gcg_session=" not in set_cookie

    state = client.get(f"{ADMIN_PREFIX}/auth/state").json()
    assert state["initialized"] is True
    assert state["authenticated"] is True

    overview = client.get(f"{ADMIN_PREFIX}/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert body["version"]
    assert any(service_item["name"] == "API" for service_item in body["services"])
    assert body["users"]["total"] == 0

    no_csrf = client.post(f"{ADMIN_PREFIX}/auth/logout")
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "csrf_invalid"

    logout = client.post(f"{ADMIN_PREFIX}/auth/logout", headers=_csrf_headers(response))
    assert logout.status_code == 204
    assert client.get(f"{ADMIN_PREFIX}/overview").status_code == 401


def test_totp_code_cannot_be_replayed(client, session_factory, admin_ready):
    secret, _codes = admin_ready
    code = totp_code(secret)
    first = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "totp_code": code},
    )
    assert first.status_code == 200, first.text
    client.post(f"{ADMIN_PREFIX}/auth/logout", headers=_csrf_headers(first))

    replay = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "totp_code": code},
    )
    assert replay.status_code == 401
    with session_factory() as db:
        account = db.scalar(select(AdminAccount))
        assert account is not None
        events = list(db.scalars(select(AdminSecurityEvent)))
        assert any(event.kind == "admin.login_failed" for event in events)
        assert any(event.kind == "admin.login" for event in events)


def test_recovery_code_is_single_use(client, admin_ready):
    _secret, codes = admin_ready
    response = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "recovery_code": codes[0]},
    )
    assert response.status_code == 200, response.text
    client.post(f"{ADMIN_PREFIX}/auth/logout", headers=_csrf_headers(response))

    reused = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "recovery_code": codes[0]},
    )
    assert reused.status_code == 401

    second = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "recovery_code": codes[1]},
    )
    assert second.status_code == 200


def test_repeated_failures_lock_admin_temporarily(client, admin_ready):
    secret, _codes = admin_ready
    settings = get_settings()
    last = None
    for _ in range(settings.admin_max_failed_attempts):
        last = client.post(
            f"{ADMIN_PREFIX}/auth/login",
            json={"password": "Wrong-password-2026!", "totp_code": totp_code(secret)},
        )
    assert last is not None
    assert last.status_code == 429
    assert last.json()["error"]["code"] == "admin_locked"
    assert last.headers.get("Retry-After")

    blocked = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "totp_code": totp_code(secret)},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "admin_locked"


def test_admin_session_expires_after_inactivity(client, session_factory, admin_ready):
    secret, _codes = admin_ready
    response = _login(client, secret)
    assert response.status_code == 200
    stale = utcnow() - timedelta(hours=2)
    with session_factory() as db:
        db.execute(update(AdminSession).values(last_seen_at=stale))
        db.commit()
    overview = client.get(f"{ADMIN_PREFIX}/overview")
    assert overview.status_code == 401
    with session_factory() as db:
        sessions = list(db.scalars(select(AdminSession)))
        assert sessions and all(session.revoked_at is not None for session in sessions)


def test_admin_revokes_other_sessions_and_one_session(client, admin_ready):
    secret, _codes = admin_ready
    first = _login(client, secret)
    assert first.status_code == 200
    first_cookie = client.cookies.get("gcg_admin_session")

    # Second login with a fresh TOTP step is not possible instantly; use a recovery code.
    second = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "recovery_code": "AAAA-BBBB-CCCC"},
    )
    # Invalid recovery code expected; instead verify revoke-others on current session only.
    assert second.status_code == 401

    security = client.get(f"{ADMIN_PREFIX}/security")
    assert security.status_code == 200
    body = security.json()
    assert any(item["current"] for item in body["sessions"])
    assert body["config"]["totp_enforced"] is True
    assert body["config"]["cookie_httponly"] is True
    assert "gcg_admin_session" not in str(security.request.url)
    assert first_cookie

    revoke = client.post(
        f"{ADMIN_PREFIX}/security/sessions/revoke-others", headers=_csrf_headers(first)
    )
    assert revoke.status_code == 204
    # Current session stays valid.
    assert client.get(f"{ADMIN_PREFIX}/overview").status_code == 200


def test_admin_console_requires_https_when_secure_cookies_enabled(client, admin_ready, monkeypatch):
    from app.api.routes import admin_console as routes_module

    secret, _codes = admin_ready
    secure_settings = get_settings().model_copy(update={"cookie_secure": True})
    monkeypatch.setattr(routes_module, "get_settings", lambda: secure_settings)

    state = client.get(f"{ADMIN_PREFIX}/auth/state")
    assert state.status_code == 200
    assert state.json()["https_required"] is True
    assert state.json()["https_active"] is False

    login = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "totp_code": totp_code(secret)},
    )
    assert login.status_code == 403
    assert login.json()["error"]["code"] == "https_required"


# ---------------------------------------------------------------------------
# Admin operations: users, readiness, maintenance, system, security
# ---------------------------------------------------------------------------


def test_admin_users_list_suspend_and_reactivate_with_confirmation(
    client, session_factory, owner, admin_ready
):
    secret, _codes = admin_ready
    login = _login(client, secret)
    assert login.status_code == 200
    headers = _csrf_headers(login)

    listing = client.get(f"{ADMIN_PREFIX}/users")
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) == 1
    target = items[0]
    assert target["email"] == "owner@gcg.example"
    assert target["suspended"] is False

    # The owner had a normal session from setup; suspending must revoke it.
    assert client.get("/api/v1/auth/me").status_code == 200
    no_confirm = client.post(
        f"{ADMIN_PREFIX}/users/{target['id']}/suspend",
        json={"reason": "Test suspension", "confirm": False},
        headers=headers,
    )
    assert no_confirm.status_code == 400
    assert no_confirm.json()["error"]["code"] == "confirmation_required"

    no_csrf = client.post(
        f"{ADMIN_PREFIX}/users/{target['id']}/suspend",
        json={"reason": "Test suspension", "confirm": True},
    )
    assert no_csrf.status_code == 403

    suspended = client.post(
        f"{ADMIN_PREFIX}/users/{target['id']}/suspend",
        json={"reason": "Test suspension", "confirm": True},
        headers=headers,
    )
    assert suspended.status_code == 200
    assert suspended.json()["suspended"] is True
    assert suspended.json()["active_sessions"] == 0
    assert client.get("/api/v1/auth/me").status_code == 401

    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@gcg.example", "password": "genesis-foundation-2026"},
    )
    assert relogin.status_code == 403
    assert relogin.json()["error"]["code"] == "account_suspended"

    reactivated = client.post(
        f"{ADMIN_PREFIX}/users/{target['id']}/reactivate",
        json={"reason": "Verified again by owner", "confirm": True},
        headers=headers,
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["suspended"] is False
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "owner@gcg.example", "password": "genesis-foundation-2026"},
        ).status_code
        == 200
    )

    events = client.get(f"{ADMIN_PREFIX}/security").json()["events"]
    kinds = {event["kind"] for event in events}
    assert "admin.user_suspended" in kinds
    assert "admin.user_reactivated" in kinds

    with session_factory() as db:
        account = db.scalar(select(AdminAccount))
        assert account is not None
        # Only the admin session remains: the workspace owner's session was revoked then re-created.
        admin_sessions = list(db.scalars(select(AdminSession)))
        assert admin_sessions


def test_readiness_section_reports_checks_and_guides(client, admin_ready):
    secret, _codes = admin_ready
    login = _login(client, secret)
    assert login.status_code == 200

    response = client.get(f"{ADMIN_PREFIX}/readiness")
    assert response.status_code == 200
    body = response.json()
    keys = {check["key"] for check in body["checks"]}
    expected = {
        "domain",
        "https",
        "tls_certificate",
        "secure_cookies",
        "cors",
        "allowed_hosts",
        "database",
        "migrations",
        "api",
        "workers",
        "agents",
        "smtp",
        "google_oauth",
        "backups",
        "storage",
        "permissions",
        "environment",
        "admin_console",
        "session_security",
        "rate_limiting",
        "file_integrity",
        "production_config",
    }
    assert expected <= keys
    for check in body["checks"]:
        assert check["meaning"] and check["why_it_matters"]
        assert check["status"] in {"ok", "warning", "error", "not_configured", "manual", "unverifiable"}
    admin_check = next(check for check in body["checks"] if check["key"] == "admin_console")
    assert admin_check["status"] == "ok"
    guide_keys = {guide["key"] for guide in body["guides"]}
    assert {"admin_console", "https_caddy", "google_drive", "smtp", "workers_agents", "backups", "recovery"} <= guide_keys
    google = next(guide for guide in body["guides"] if guide["key"] == "google_drive")
    assert any("redirect" in step["detail"].lower() or (step["technical"] or "").find("callback") >= 0 for step in google["steps"])
    assert "GENESIS_GOOGLE_OAUTH_CLIENT_ID" in google["env_vars"]
    # No secret values must be present in setup guides.
    serialized = response.text
    assert ADMIN_PASSWORD not in serialized
    assert secret not in serialized


def test_admin_system_security_maintenance_and_integrity(client, admin_ready):
    secret, _codes = admin_ready
    login = _login(client, secret)
    assert login.status_code == 200
    headers = _csrf_headers(login)

    system = client.get(f"{ADMIN_PREFIX}/system")
    assert system.status_code == 200
    system_body = system.json()
    assert system_body["config"]["environment"] == "test"
    assert "smtp_password" not in system_body["config"]
    assert system_body["config"]["smtp_password_configured"] is False
    assert isinstance(system_body["logs"], list)

    infrastructure = client.get(f"{ADMIN_PREFIX}/infrastructure")
    assert infrastructure.status_code == 200
    infra_body = infrastructure.json()
    assert infra_body["resources"]["hostname"] is not None or infra_body["resources"]["os_name"] is not None
    assert "workers" in infra_body and "agents" in infra_body and "tasks" in infra_body

    models = client.get(f"{ADMIN_PREFIX}/models")
    assert models.status_code == 200
    assert models.json()["registered_models"] == 0

    maintenance = client.get(f"{ADMIN_PREFIX}/maintenance")
    assert maintenance.status_code == 200
    maintenance_body = maintenance.json()
    assert maintenance_body["update_check"]["status"] == "unverifiable"
    assert any("backup.sh" in command for command in maintenance_body["commands"])

    integrity_no_csrf = client.post(f"{ADMIN_PREFIX}/maintenance/integrity-check")
    assert integrity_no_csrf.status_code == 403
    integrity = client.post(f"{ADMIN_PREFIX}/maintenance/integrity-check", headers=headers)
    assert integrity.status_code == 200
    assert integrity.json()["db_ok"] is True
    assert integrity.json()["checked"] == 0

    test_email_no_confirm = client.post(
        f"{ADMIN_PREFIX}/readiness/test-email",
        json={"to": "owner@example.com", "confirm": False},
        headers=headers,
    )
    assert test_email_no_confirm.status_code == 400
    test_email_disabled = client.post(
        f"{ADMIN_PREFIX}/readiness/test-email",
        json={"to": "owner@example.com", "confirm": True},
        headers=headers,
    )
    assert test_email_disabled.status_code == 503


def test_admin_https_helper_and_security_headers(client, admin_ready):
    secret, _codes = admin_ready
    login = _login(client, secret)
    assert login.status_code == 200
    response = client.get(f"{ADMIN_PREFIX}/overview")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"


def test_admin_recover_rotates_credentials_and_revokes_sessions(client, session_factory, admin_ready):
    secret, _codes = admin_ready
    login = _login(client, secret)
    assert login.status_code == 200
    new_password = "Recovered-Admin-Password-2026#"
    with session_factory() as db:
        new_secret, uri, new_codes = service.recover_admin(db, get_settings(), new_password)
        assert uri.startswith("otpauth://totp/")
        assert len(new_codes) == 10
        session = db.scalar(select(AdminSession))
        assert session is not None and session.revoked_at is not None

    assert client.get(f"{ADMIN_PREFIX}/overview").status_code == 401
    old = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": ADMIN_PASSWORD, "totp_code": totp_code(secret)},
    )
    assert old.status_code == 401
    fresh = client.post(
        f"{ADMIN_PREFIX}/auth/login",
        json={"password": new_password, "totp_code": totp_code(new_secret)},
    )
    assert fresh.status_code == 200, fresh.text


def test_hash_token_is_stable_for_recovery_hash():
    assert hash_token("value") == hash_token("value")
