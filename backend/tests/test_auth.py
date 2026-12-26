from fastapi.testclient import TestClient

from tests.conftest import OTHER_PASSWORD, OWNER_PAYLOAD

API = "/api/v1"


def test_initial_state_requires_setup(client):
    response = client.get(f"{API}/auth/state")
    assert response.status_code == 200
    assert response.json() == {
        "setup_required": True,
        "authenticated": False,
        "user": None,
        "csrf_token": None,
        "registration_enabled": True,
        "email_verification_required": False,
    }


def test_setup_creates_owner_and_secure_session(client):
    response = client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD)
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == OWNER_PAYLOAD["email"]
    assert body["user"]["role"] == "owner"
    assert len(body["csrf_token"]) >= 32
    assert "password" not in str(body).lower()

    cookie_header = response.headers.get("set-cookie", "")
    assert "HttpOnly" in cookie_header
    assert "SameSite=lax" in cookie_header.lower() or "samesite=lax" in cookie_header.lower()
    assert client.cookies.get("gcg_session")

    state = client.get(f"{API}/auth/state").json()
    assert state["setup_required"] is False
    assert state["authenticated"] is True
    assert state["user"]["name"] == OWNER_PAYLOAD["name"]
    assert state["csrf_token"] == body["csrf_token"]

    me = client.get(f"{API}/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["id"] == body["user"]["id"]


def test_setup_cannot_run_twice(client):
    assert client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD).status_code == 201
    second = client.post(
        f"{API}/auth/setup",
        json={"name": "Second Owner", "email": "second@gcg.example", "password": OTHER_PASSWORD},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "setup_complete"


def test_setup_validates_password_and_email(client):
    response = client.post(
        f"{API}/auth/setup",
        json={"name": "Ada Lovelace", "email": "not-an-email", "password": "short"},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    fields = {item["field"] for item in error["fields"]}
    assert {"email", "password"} <= fields


def test_login_is_case_insensitive_and_rejects_wrong_password(client):
    client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD)
    headers = {"X-CSRF-Token": client.get(f"{API}/auth/state").json()["csrf_token"]}
    assert client.post(f"{API}/auth/logout", headers=headers).status_code == 204

    wrong = client.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": "not-the-right-password"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_credentials"
    assert "gcg_session" not in client.cookies

    correct = client.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"].upper(), "password": OWNER_PAYLOAD["password"]},
    )
    assert correct.status_code == 200
    assert client.get(f"{API}/auth/me").status_code == 200


def test_logout_requires_csrf_and_revokes_session(client, owner):
    assert client.post(f"{API}/auth/logout").status_code == 403

    bad = client.post(f"{API}/auth/logout", headers={"X-CSRF-Token": "wrong"})
    assert bad.status_code == 403
    assert bad.json()["error"]["code"] == "csrf_invalid"

    ok = client.post(f"{API}/auth/logout", headers=owner)
    assert ok.status_code == 204
    assert client.get(f"{API}/auth/me").status_code == 401


def test_profile_update_trims_name(client, owner):
    response = client.patch(f"{API}/auth/profile", json={"name": "  Ada Byron  "}, headers=owner)
    assert response.status_code == 200
    assert response.json()["name"] == "Ada Byron"
    assert client.get(f"{API}/auth/me").json()["user"]["name"] == "Ada Byron"

    invalid = client.patch(f"{API}/auth/profile", json={"name": " A "}, headers=owner)
    assert invalid.status_code == 422


def test_change_password_revokes_other_sessions(client, owner):
    # Create a second, independent signed-in session.
    second = TestClient(client.app)
    login = second.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": OWNER_PAYLOAD["password"]},
    )
    assert login.status_code == 200
    assert second.get(f"{API}/auth/me").status_code == 200

    wrong_current = client.post(
        f"{API}/auth/change-password",
        json={"current_password": "not-current-password", "new_password": OTHER_PASSWORD},
        headers=owner,
    )
    assert wrong_current.status_code == 400
    assert wrong_current.json()["error"]["fields"][0]["field"] == "current_password"

    same_password = client.post(
        f"{API}/auth/change-password",
        json={
            "current_password": OWNER_PAYLOAD["password"],
            "new_password": OWNER_PAYLOAD["password"],
        },
        headers=owner,
    )
    assert same_password.status_code == 422
    assert same_password.json()["error"]["code"] == "password_unchanged"

    changed = client.post(
        f"{API}/auth/change-password",
        json={"current_password": OWNER_PAYLOAD["password"], "new_password": OTHER_PASSWORD},
        headers=owner,
    )
    assert changed.status_code == 204

    # The session that changed the password stays valid. The other one is revoked.
    assert client.get(f"{API}/auth/me").status_code == 200
    assert second.get(f"{API}/auth/me").status_code == 401

    old_login = second.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": OWNER_PAYLOAD["password"]},
    )
    assert old_login.status_code == 401

    new_login = second.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": OTHER_PASSWORD},
    )
    assert new_login.status_code == 200


def test_protected_route_requires_session(client):
    response = client.get(f"{API}/overview")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"

