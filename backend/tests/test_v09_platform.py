"""v0.9.0 usable platform release tests: accounts, sessions, recovery, data rights, hardware, diagnostics."""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import OTHER_PASSWORD, OWNER_PAYLOAD
from tests.helpers import API, create_project

SECOND_PAYLOAD = {
    "name": "Grace Hopper",
    "email": "grace@gcg.example",
    "password": "genesis-account-2026",
}


def _register(client, payload):
    return client.post(f"{API}/auth/register", json=payload)


def test_register_creates_isolated_account_and_second_owner_cannot_read_first_data(client, owner):
    project = create_project(client, owner, identifier="owner-project", name="Owner Project")

    second = TestClient(client.app)
    created = _register(second, SECOND_PAYLOAD)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["verification_required"] is False
    assert body["user"]["role"] == "member"
    assert body["user"]["email"] == SECOND_PAYLOAD["email"]
    assert body["csrf_token"]
    second_headers = {"X-CSRF-Token": body["csrf_token"]}

    # Data isolation: the new account sees no projects and cannot read the owner's project.
    listed = second.get(f"{API}/projects")
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert second.get(f"{API}/projects/{project['id']}").status_code == 404

    created_project = create_project(
        second, second_headers, identifier="grace-project", name="Grace Project"
    )
    assert created_project["id"] != project["id"]
    # The owner cannot see the new account's project either.
    assert client.get(f"{API}/projects/{created_project['id']}").status_code == 404

    # Duplicate email is rejected.
    duplicate = TestClient(client.app).post(
        f"{API}/auth/register", json={**SECOND_PAYLOAD, "email": SECOND_PAYLOAD["email"].upper()}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_registered"

    # Weak passwords are rejected with field errors.
    weak = TestClient(client.app).post(
        f"{API}/auth/register",
        json={"name": "Weak User", "email": "weak@gcg.example", "password": "short"},
    )
    assert weak.status_code == 422
    assert "password" in {item["field"] for item in weak.json()["error"]["fields"]}


def test_registration_requires_existing_owner_setup(client):
    response = _register(client, SECOND_PAYLOAD)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "setup_required"


def test_email_verification_flow_when_provider_configured(client, owner):
    settings = get_settings()
    previous_delivery = settings.email_delivery
    settings.email_delivery = "console"
    try:
        second = TestClient(client.app)
        email = "verify@gcg.example"
        created = _register(
            second,
            {"name": "Verify User", "email": email, "password": "verify-account-2026"},
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["verification_required"] is True
        assert body["user"] is None
        assert body["dev_verification_token"]

        blocked = second.post(
            f"{API}/auth/login", json={"email": email, "password": "verify-account-2026"}
        )
        assert blocked.status_code == 403
        assert blocked.json()["error"]["code"] == "email_not_verified"

        # Invalid token is rejected.
        bad = second.post(f"{API}/auth/verify-email", json={"token": "x" * 40})
        assert bad.status_code == 400

        verified = second.post(
            f"{API}/auth/verify-email", json={"token": body["dev_verification_token"]}
        )
        assert verified.status_code == 200, verified.text
        assert verified.json()["user"]["email_verified"] is True
        assert second.get(f"{API}/auth/me").status_code == 200

        # Reusing the same token fails.
        reused = TestClient(client.app).post(
            f"{API}/auth/verify-email", json={"token": body["dev_verification_token"]}
        )
        assert reused.status_code == 400
    finally:
        settings.email_delivery = previous_delivery


def test_password_recovery_flow_revokes_sessions_and_changes_password(client, owner):
    settings = get_settings()
    previous_delivery = settings.email_delivery
    settings.email_delivery = "console"
    try:
        requested = TestClient(client.app).post(
            f"{API}/auth/forgot-password", json={"email": OWNER_PAYLOAD["email"]}
        )
        assert requested.status_code == 202, requested.text
        token = requested.json()["dev_token"]
        assert token

        # Unknown email returns the same generic message and no token.
        unknown = TestClient(client.app).post(
            f"{API}/auth/forgot-password", json={"email": "nobody@gcg.example"}
        )
        assert unknown.status_code == 202
        assert unknown.json()["dev_token"] is None

        ws = TestClient(client.app)
        reset = ws.post(
            f"{API}/auth/reset-password",
            json={"token": token, "new_password": OTHER_PASSWORD},
        )
        assert reset.status_code == 204, reset.text

        # The original session is revoked and the old password no longer works.
        assert client.get(f"{API}/auth/me").status_code == 401
        assert ws.post(
            f"{API}/auth/login",
            json={"email": OWNER_PAYLOAD["email"], "password": OWNER_PAYLOAD["password"]},
        ).status_code == 401
        login = ws.post(
            f"{API}/auth/login",
            json={"email": OWNER_PAYLOAD["email"], "password": OTHER_PASSWORD},
        )
        assert login.status_code == 200

        # One-time token cannot be reused.
        reused = ws.post(
            f"{API}/auth/reset-password",
            json={"token": token, "new_password": "yet-another-password-2026"},
        )
        assert reused.status_code == 400
    finally:
        settings.email_delivery = previous_delivery


def test_recovery_reports_when_email_is_not_configured(client, owner):
    response = client.post(
        f"{API}/auth/forgot-password", json={"email": OWNER_PAYLOAD["email"]}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "email_delivery_not_configured"


def test_session_management_lists_and_revokes_other_sessions(client, owner):
    second = TestClient(client.app)
    login = second.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": OWNER_PAYLOAD["password"]},
    )
    assert login.status_code == 200

    listed = client.get(f"{API}/auth/sessions")
    assert listed.status_code == 200
    sessions = listed.json()["sessions"]
    assert len(sessions) == 2
    assert sum(1 for item in sessions if item["current"]) == 1

    revoked = client.post(f"{API}/auth/sessions/revoke-others", headers=owner)
    assert revoked.status_code == 200
    remaining = revoked.json()["sessions"]
    assert len(remaining) == 1
    assert remaining[0]["current"] is True

    assert second.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me").status_code == 200


def test_account_export_and_deletion_remove_personal_data(client, owner):
    create_project(client, owner, identifier="owner-export", name="Owner Export")
    second = TestClient(client.app)
    created = _register(second, SECOND_PAYLOAD)
    headers = {"X-CSRF-Token": created.json()["csrf_token"]}
    project = create_project(second, headers, identifier="grace-export", name="Grace Export")

    export = second.get(f"{API}/auth/account/export")
    assert export.status_code == 200
    assert "attachment" in export.headers.get("content-disposition", "")
    exported = export.json()
    assert exported["format"] == "genesis.account-export.v1"
    assert exported["account"]["email"] == SECOND_PAYLOAD["email"]
    assert any(item["id"] == project["id"] for item in exported["projects"])
    serialized = export.text.lower()
    assert "password_hash" not in serialized
    assert "token_hash" not in serialized
    assert "csrf_token" not in serialized

    # Deletion requires explicit confirmation and the correct password.
    unconfirmed = second.post(
        f"{API}/auth/account/delete",
        json={"password": SECOND_PAYLOAD["password"], "confirm": False},
        headers=headers,
    )
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["error"]["code"] == "confirmation_required"

    wrong = second.post(
        f"{API}/auth/account/delete",
        json={"password": "wrong-password", "confirm": True},
        headers=headers,
    )
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "invalid_password"

    deleted = second.post(
        f"{API}/auth/account/delete",
        json={"password": SECOND_PAYLOAD["password"], "confirm": True},
        headers=headers,
    )
    assert deleted.status_code == 204, deleted.text
    assert second.get(f"{API}/auth/me").status_code == 401

    fresh = TestClient(client.app)
    # The deleted account's email can no longer sign in.
    assert fresh.post(
        f"{API}/auth/login",
        json={"email": SECOND_PAYLOAD["email"], "password": SECOND_PAYLOAD["password"]},
    ).status_code == 401
    # The first account and its data remain untouched.
    assert client.get(f"{API}/auth/me").status_code == 200
    assert client.get(f"{API}/projects").json()["total"] == 1


def test_real_hardware_detection_and_diagnostics(client, owner):
    hardware = client.get(f"{API}/system/hardware")
    assert hardware.status_code == 200, hardware.text
    data = hardware.json()
    assert data["cpu_logical_cores"] >= 1
    assert data["os_name"]
    assert data["ram_total_mb"] is None or data["ram_total_mb"] > 0
    assert data["ram_available_mb"] is None or data["ram_available_mb"] >= 0
    assert data["disk_total_bytes"] is None or data["disk_total_bytes"] > 0
    assert isinstance(data["gpus"], list)
    assert isinstance(data["torch_installed"], bool)
    assert isinstance(data["cuda_available"], bool)
    if data["torch_installed"]:
        assert data["torch_version"]
    if data["cuda_available"]:
        assert data["gpus"], "CUDA reported available without any detected GPU"
    assert data["capabilities"]["fp32"] is True

    diagnostics = client.get(f"{API}/system/diagnostics")
    assert diagnostics.status_code == 200, diagnostics.text
    report = diagnostics.json()
    assert report["version"] == "0.9.0"
    assert report["overall"] in {"ok", "warning", "error"}
    keys = {check["key"] for check in report["checks"]}
    assert {"database", "storage", "local_hardware", "workers", "compute", "email"} <= keys
    database_check = next(check for check in report["checks"] if check["key"] == "database")
    assert database_check["status"] == "ok"

    # Diagnostics and hardware are owner-scoped protected endpoints.
    anonymous = TestClient(client.app)
    assert anonymous.get(f"{API}/system/hardware").status_code == 401
    assert anonymous.get(f"{API}/system/diagnostics").status_code == 401
