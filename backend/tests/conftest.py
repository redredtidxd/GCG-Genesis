import os
from types import SimpleNamespace

# Configure the app before any app module reads settings.
os.environ["GENESIS_ENVIRONMENT"] = "test"
os.environ["GENESIS_AUTO_MIGRATE"] = "false"
os.environ["GENESIS_DATABASE_URL"] = "sqlite://"
os.environ["GENESIS_LOG_LEVEL"] = "WARNING"
os.environ["GENESIS_COMPUTE_HEARTBEAT_MIN_INTERVAL_MS"] = "0"
import tempfile

_TEST_ARTIFACT_ROOT = tempfile.mkdtemp(prefix="gcg-genesis-test-artifacts-")
os.environ["GENESIS_ARTIFACT_ROOT"] = _TEST_ARTIFACT_ROOT
_TEST_ADMIN_KEY = os.path.join(tempfile.mkdtemp(prefix="gcg-genesis-test-admin-"), "admin.key")
os.environ["GENESIS_ADMIN_KEY_FILE"] = _TEST_ADMIN_KEY
os.environ["GENESIS_READINESS_LIVE_CHECKS"] = "false"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.services.auth_service import login_throttle, register_limiter, reset_limiter
from app.services.admin_console_service import clear_admin_throttles
from app.services.compute_service import heartbeat_throttle, pairing_limiter
from app.worker.manager import (
    worker_auth_limiter,
    worker_enroll_limiter,
    worker_heartbeat_limiter,
)

OWNER_PAYLOAD = {
    "name": "Ada Lovelace",
    "email": "owner@gcg.example",
    "password": "genesis-foundation-2026",
}

OTHER_PASSWORD = "another-valid-password-42"


@pytest.fixture
def test_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    application = create_app()
    application.dependency_overrides[get_db] = override_get_db
    login_throttle.clear()
    register_limiter.clear()
    reset_limiter.clear()
    heartbeat_throttle.clear()
    pairing_limiter.clear()
    worker_auth_limiter.clear()
    worker_enroll_limiter.clear()
    worker_heartbeat_limiter.clear()
    clear_admin_throttles()

    with TestClient(application) as client:
        yield SimpleNamespace(client=client, session_factory=testing_session)

    application.dependency_overrides.clear()
    login_throttle.clear()
    register_limiter.clear()
    reset_limiter.clear()
    heartbeat_throttle.clear()
    pairing_limiter.clear()
    worker_auth_limiter.clear()
    worker_enroll_limiter.clear()
    worker_heartbeat_limiter.clear()
    clear_admin_throttles()
    engine.dispose()


@pytest.fixture
def client(test_env):
    return test_env.client


@pytest.fixture
def session_factory(test_env):
    return test_env.session_factory


@pytest.fixture
def owner(test_env):
    """Set up the workspace owner and return auth headers carrying the CSRF token."""

    response = test_env.client.post("/api/v1/auth/setup", json=OWNER_PAYLOAD)
    assert response.status_code == 201, response.text
    return {"X-CSRF-Token": response.json()["csrf_token"]}


@pytest.fixture
def project_payload():
    def build(**overrides):
        payload = {
            "name": "uNexus v0.1",
            "identifier": "unexus-v01",
            "description": "Original 240M parameter research model.",
            "objective": "pretraining",
        }
        payload.update(overrides)
        return payload

    return build
