from tests.conftest import OWNER_PAYLOAD

API = "/api/v1"


def test_health_and_security_headers(client):
    response = client.get(f"{API}/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "gcg-genesis-api",
        "version": "0.9.0",
        "database": "ok",
        "database_dialect": "sqlite",
    }
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert len(response.headers["x-request-id"]) == 32


def test_api_docs_are_served_without_the_json_csp(client):
    response = client.get(f"{API}/docs")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in response.headers

    schema = client.get(f"{API}/openapi.json")
    assert schema.status_code == 200
    assert schema.json()["info"]["title"] == "GCG Genesis API"


def test_cors_allows_configured_origin_and_blocks_unknown_origin(client):
    allowed = "http://localhost:5173"
    preflight = client.options(
        f"{API}/projects",
        headers={
            "Origin": allowed,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == allowed
    assert preflight.headers["access-control-allow-credentials"] == "true"

    blocked = client.post(
        f"{API}/auth/login",
        json={"email": OWNER_PAYLOAD["email"], "password": OWNER_PAYLOAD["password"]},
        headers={"Origin": "https://evil.example"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "origin_not_allowed"
    assert "access-control-allow-origin" not in blocked.headers

    simple = client.get(f"{API}/health", headers={"Origin": "https://evil.example"})
    assert simple.status_code == 200
    assert "access-control-allow-origin" not in simple.headers


def test_oversized_request_body_is_rejected(client):
    response = client.post(
        f"{API}/auth/login",
        content='{"email":"a@b.co","password":"' + ("x" * 1_000_100) + '"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_login_is_rate_limited_after_repeated_failures(client):
    client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD)
    credentials = {"email": OWNER_PAYLOAD["email"], "password": "wrong-password-value"}
    for _ in range(8):
        response = client.post(f"{API}/auth/login", json=credentials)
        assert response.status_code == 401

    limited = client.post(f"{API}/auth/login", json=credentials)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert int(limited.headers["retry-after"]) > 0


def test_errors_use_a_consistent_envelope(client):
    missing = client.get(f"{API}/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    malformed = client.post(
        f"{API}/auth/login",
        content="{not json",
        headers={"Content-Type": "application/json"},
    )
    assert malformed.status_code == 422
    assert malformed.json()["error"]["code"] == "validation_error"


def test_validation_errors_keep_only_server_field_names(client):
    response = client.post(f"{API}/auth/setup", json={"name": "A", "email": "bad", "password": "short"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["fields"]
    for item in error["fields"]:
        assert set(item) == {"field", "message"}
        assert item["field"] in {"name", "email", "password"}
