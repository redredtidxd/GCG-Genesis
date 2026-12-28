"""GPU Watcher tests: protocol, GPU detection, stale handling, notifications, jobs."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from app.core.utils import new_id, utcnow
from app.models.audit import AuditEvent
from app.models.compute import ComputeAgentToken, ComputeEnvironment, ComputeEvent, ComputeGpuDevice
from app.models.job import Job
from app.models.notification import Notification
from app.models.user import User
from app.services.compute_service import HeartbeatThrottle, SlidingWindowLimiter
from tests.helpers import (
    create_dataset,
    create_model,
    create_model_version,
    create_project,
    upload_version,
)

API = "/api/v1"


def _owner_id(session_factory) -> str:
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == "owner@gcg.example"))
        assert user is not None
        return user.id


def _create_env(client, owner, *, name="Colab T4", provider="colab"):
    response = client.post(
        f"{API}/compute/environments",
        json={"name": name, "provider": provider},
        headers=owner,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _pair(client, pairing_code, agent_version="test-agent/1.0"):
    return client.post(
        f"{API}/compute/agent/pair",
        json={"pairing_code": pairing_code, "agent_version": agent_version},
    )


def _gpu(device_index=0, name="Tesla T4", memory_total_mb=15360, memory_used_mb=0, utilization_percent=0.0):
    return {
        "device_index": device_index,
        "name": name,
        "memory_total_mb": memory_total_mb,
        "memory_used_mb": memory_used_mb,
        "utilization_percent": utilization_percent,
    }


def _heartbeat_payload(
    *, runtime_status="active", workload_kind="idle", job_id=None, gpus=None
):
    return {
        "agent_version": "test-agent/1.0",
        "runtime_status": runtime_status,
        "workload": {"kind": workload_kind, "job_id": job_id},
        "gpus": [_gpu()] if gpus is None else gpus,
    }


def _heartbeat(client, token, payload=None):
    return client.post(
        f"{API}/compute/agent/heartbeat",
        json=payload or _heartbeat_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )


def _connect(client, owner, *, name="Colab T4", provider="colab", gpus=None, workload_kind="idle"):
    created = _create_env(client, owner, name=name, provider=provider)
    paired = _pair(client, created["pairing_code"])
    assert paired.status_code == 200, paired.text
    token = paired.json()["agent_token"]
    beat = _heartbeat(
        client, token, _heartbeat_payload(gpus=gpus, workload_kind=workload_kind)
    )
    assert beat.status_code == 200, beat.text
    return created["environment"]["id"], token


def _notifications(client, owner):
    response = client.get(f"{API}/notifications?limit=100", headers=owner)
    assert response.status_code == 200, response.text
    return response.json()


def _events(client, owner, environment_id=None):
    suffix = f"?limit=100&environment_id={environment_id}" if environment_id else "?limit=100"
    response = client.get(f"{API}/compute/events{suffix}", headers=owner)
    assert response.status_code == 200, response.text
    return response.json()


def _env(client, owner, environment_id):
    response = client.get(
        f"{API}/compute/environments/{environment_id}", headers=owner
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_connection_pairing_gpu_detection_and_audit(
    client, owner, session_factory
):
    created = _create_env(client, owner)
    assert created["environment"]["status"] == "pending"
    assert created["environment"]["gpus"] == []
    code = created["pairing_code"]
    assert code.startswith("gcg_pair_")
    assert created["pairing_expires_at"]

    paired = _pair(client, code)
    assert paired.status_code == 200, paired.text
    pair_body = paired.json()
    assert pair_body["agent_token"].startswith("gcg_agent_")
    assert pair_body["heartbeat_interval_seconds"] == 15
    assert pair_body["token_ttl_seconds"] == 3600
    token = pair_body["agent_token"]

    # One-time pairing code.
    reused = _pair(client, code)
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "pairing_code_invalid"

    # Missing and invalid bearer tokens are rejected.
    assert client.post(
        f"{API}/compute/agent/heartbeat", json=_heartbeat_payload()
    ).status_code == 401
    bad = client.post(
        f"{API}/compute/agent/heartbeat",
        json=_heartbeat_payload(),
        headers={"Authorization": "Bearer gcg_agent_wrong"},
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "agent_token_invalid"

    beat = _heartbeat(client, token)
    assert beat.status_code == 200, beat.text
    body = beat.json()
    assert body["ok"] is True
    assert body["environment_status"] == "connected"
    assert body["runtime_status"] == "active"

    env = _env(client, owner, created["environment"]["id"])
    assert env["status"] == "connected"
    assert env["runtime_status"] == "active"
    assert env["stale"] is False
    assert env["heartbeat_age_seconds"] is not None
    assert env["agent_version"] == "test-agent/1.0"
    assert env["workload"]["kind"] == "idle"
    assert len(env["gpus"]) == 1
    gpu = env["gpus"][0]
    assert gpu["status"] == "available"
    assert gpu["present"] is True
    assert gpu["name"] == "Tesla T4"
    assert gpu["memory_total_mb"] == 15360
    assert gpu["free_memory_mb"] == 15360
    assert gpu["utilization_percent"] == 0.0

    # Token is stored hashed, never in plaintext.
    with session_factory() as db:
        row = db.scalar(select(ComputeAgentToken))
        assert row is not None
        assert row.token_hash != token
        assert len(row.token_hash) == 64
        assert row.last_used_at is not None
        audit_actions = set(db.scalars(select(AuditEvent.action)).all())
    assert "compute.environment_created" in audit_actions
    assert "compute.agent_paired" in audit_actions
    assert "compute.environment_connected" in audit_actions
    assert "compute.gpu_available" in audit_actions

    events = _events(client, owner, env["id"])
    event_types = [item["event_type"] for item in events["items"]]
    assert "environment.connected" in event_types
    assert "gpu.available" in event_types

    summary = client.get(f"{API}/compute/summary", headers=owner).json()
    assert summary["environments_connected"] == 1
    assert summary["gpus_available"] == 1
    assert summary["gpus_total"] == 1

    notifications = _notifications(client, owner)
    assert notifications["unread_count"] == 2
    titles = [item["title"] for item in notifications["items"]]
    assert "GPU 0 available on Colab T4" in titles
    assert any("Colab T4 connected" in title for title in titles)


def test_hardware_only_reported_after_fresh_heartbeat_and_schema_validation(client, owner):
    created = _create_env(client, owner)
    paired = _pair(client, created["pairing_code"]).json()
    token = paired["agent_token"]

    # First heartbeat with no GPUs reports an empty hardware list; never fake a GPU.
    beat = _heartbeat(client, token, _heartbeat_payload(gpus=[]))
    assert beat.status_code == 200
    env = _env(client, owner, created["environment"]["id"])
    assert env["status"] == "connected"
    assert env["gpus"] == []
    assert client.get(f"{API}/compute/summary", headers=owner).json()["gpus_available"] == 0

    invalid_payloads = [
        _heartbeat_payload(gpus=[_gpu(0), _gpu(0)]),
        _heartbeat_payload(gpus=[_gpu(memory_used_mb=20000)]),
        _heartbeat_payload(workload_kind="idle", job_id="job-1"),
        {
            **_heartbeat_payload(),
            "extra": "field",
        },
        _heartbeat_payload(runtime_status="sleeping"),
    ]
    for payload in invalid_payloads:
        response = _heartbeat(client, token, payload)
        assert response.status_code == 422, payload

    for bad_env in (
        {"name": "A", "provider": "colab"},
        {"name": "Valid name", "provider": "aws"},
        {"name": "Valid name", "provider": "colab", "extra": True},
    ):
        assert (
            client.post(f"{API}/compute/environments", json=bad_env, headers=owner).status_code
            == 422
        )


def test_gpu_available_occupied_workload_and_duplicate_prevention(client, owner):
    env_id, token = _connect(client, owner)
    first_notifications = _notifications(client, owner)
    first_events = _events(client, owner, env_id)

    # Identical heartbeats do not duplicate events or notifications.
    for _ in range(3):
        assert _heartbeat(client, token).status_code == 200
    assert len(_notifications(client, owner)["items"]) == len(first_notifications["items"])
    assert len(_events(client, owner, env_id)["items"]) == len(first_events["items"])

    # Busy metrics under an idle workload make the GPU occupied.
    busy = _heartbeat(
        client, token, _heartbeat_payload(gpus=[_gpu(utilization_percent=85.0, memory_used_mb=2000)])
    )
    assert busy.status_code == 200
    env = _env(client, owner, env_id)
    assert env["gpus"][0]["status"] == "occupied"
    assert env["gpus"][0]["free_memory_mb"] == 13360
    types = [item["event_type"] for item in _events(client, owner, env_id)["items"]]
    assert types.count("gpu.unavailable") == 1
    categories = [item["category"] for item in _notifications(client, owner)["items"]]
    assert categories.count("gpu_unavailable") == 1

    # An active genesis workload keeps the GPU occupied even with idle metrics.
    job = _heartbeat(
        client,
        token,
        _heartbeat_payload(workload_kind="genesis_job", job_id="job-active"),
    )
    assert job.status_code == 200
    env = _env(client, owner, env_id)
    assert env["gpus"][0]["status"] == "occupied"
    assert env["workload"] == {"kind": "genesis_job", "job_id": "job-active"}
    assert (
        [item["event_type"] for item in _events(client, owner, env_id)["items"]].count(
            "gpu.unavailable"
        )
        == 1
    )

    # Missing metrics are unknown, never available.
    unknown = _heartbeat(
        client,
        token,
        _heartbeat_payload(
            gpus=[_gpu(utilization_percent=None, memory_used_mb=None)]
        ),
    )
    assert unknown.status_code == 200
    assert _env(client, owner, env_id)["gpus"][0]["status"] == "unknown"

    # Returning to idle metrics produces a new availability transition.
    assert _heartbeat(client, token).status_code == 200
    env = _env(client, owner, env_id)
    assert env["gpus"][0]["status"] == "available"
    categories = [item["category"] for item in _notifications(client, owner)["items"]]
    assert categories.count("gpu_available") == 2


def test_stale_heartbeat_marks_disconnected_and_unknown(
    client, owner, session_factory
):
    env_id, token = _connect(client, owner)
    with session_factory() as db:
        env = db.scalar(select(ComputeEnvironment).where(ComputeEnvironment.id == env_id))
        assert env is not None
        env.last_heartbeat_at = utcnow() - timedelta(seconds=120)
        db.commit()

    listed = client.get(f"{API}/compute/environments", headers=owner)
    assert listed.status_code == 200
    env = listed.json()["items"][0]
    assert env["status"] == "disconnected"
    assert env["runtime_status"] == "unknown"
    assert env["stale"] is False  # already reconciled to a persisted disconnected state
    assert env["gpus"][0]["status"] == "unknown"
    assert env["gpus"][0]["present"] is False
    assert env["heartbeat_age_seconds"] >= 120

    summary = client.get(f"{API}/compute/summary", headers=owner).json()
    assert summary["environments_connected"] == 0
    assert summary["environments_disconnected"] == 1
    assert summary["gpus_available"] == 0
    assert summary["gpus_total"] == 0

    event_types = [item["event_type"] for item in _events(client, owner, env_id)["items"]]
    assert "environment.disconnected" in event_types
    assert event_types.count("gpu.unavailable") == 1
    notifications = _notifications(client, owner)
    categories = [item["category"] for item in notifications["items"]]
    assert categories.count("session_disconnected") == 1

    # Repeated reads do not create duplicates.
    client.get(f"{API}/compute/environments", headers=owner)
    assert (
        [item["category"] for item in _notifications(client, owner)["items"]].count(
            "session_disconnected"
        )
        == 1
    )

    # A valid new heartbeat recovers the session.
    recovered = _heartbeat(client, token)
    assert recovered.status_code == 200
    env = _env(client, owner, env_id)
    assert env["status"] == "connected"
    assert env["gpus"][0]["status"] == "available"
    event_types = [item["event_type"] for item in _events(client, owner, env_id)["items"]]
    assert "environment.recovered" in event_types
    notifications = _notifications(client, owner)
    assert any(item["event_type"] == "environment.recovered" for item in notifications["items"])


def test_runtime_terminated_disconnect_and_recovery(client, owner):
    env_id, token = _connect(client, owner)

    response = client.post(
        f"{API}/compute/agent/disconnect",
        json={"reason": "colab_runtime_ended", "runtime_status": "terminated"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["environment_status"] == "disconnected"

    env = _env(client, owner, env_id)
    assert env["status"] == "disconnected"
    assert env["runtime_status"] == "terminated"
    assert env["gpus"][0]["status"] == "unknown"
    assert env["gpus"][0]["present"] is False

    events = _events(client, owner, env_id)
    types = [item["event_type"] for item in events["items"]]
    assert "runtime.terminated" in types
    assert "environment.disconnected" in types
    categories = [item["category"] for item in _notifications(client, owner)["items"]]
    assert "runtime_terminated" in categories
    assert "session_disconnected" in categories

    # A terminated heartbeat repeated never duplicates events.
    assert _heartbeat(client, token, _heartbeat_payload(runtime_status="terminated")).status_code == 200
    count_before = _events(client, owner, env_id)["total"]
    assert _heartbeat(client, token, _heartbeat_payload(runtime_status="terminated")).status_code == 200
    assert _events(client, owner, env_id)["total"] == count_before

    # The same valid token can report a recovered runtime.
    assert _heartbeat(client, token).status_code == 200
    env = _env(client, owner, env_id)
    assert env["status"] == "connected"
    assert env["runtime_status"] == "active"
    types = [item["event_type"] for item in _events(client, owner, env_id)["items"]]
    assert "runtime.recovered" in types
    assert "environment.recovered" in types


def test_hardware_change_event_notification_and_removal(client, owner):
    env_id, token = _connect(client, owner)
    beat = _heartbeat(
        client,
        token,
        _heartbeat_payload(
            gpus=[_gpu(name="NVIDIA A100-SXM4-40GB", memory_total_mb=40960)]
        ),
    )
    assert beat.status_code == 200
    env = _env(client, owner, env_id)
    assert env["gpus"][0]["name"] == "NVIDIA A100-SXM4-40GB"
    assert env["gpus"][0]["memory_total_mb"] == 40960
    events = _events(client, owner, env_id)["items"]
    hardware = [item for item in events if item["event_type"] == "hardware.changed"]
    assert len(hardware) == 1
    assert hardware[0]["details"]["current"][0]["name"] == "NVIDIA A100-SXM4-40GB"
    categories = [item["category"] for item in _notifications(client, owner)["items"]]
    assert categories.count("hardware_changed") == 1

    # Removing the GPU marks hardware absent and unavailable, not available.
    gone = _heartbeat(client, token, _heartbeat_payload(gpus=[]))
    assert gone.status_code == 200
    env = _env(client, owner, env_id)
    assert env["gpus"][0]["present"] is False
    assert env["gpus"][0]["status"] == "unknown"
    events = _events(client, owner, env_id)["items"]
    assert [item["event_type"] for item in events].count("hardware.changed") == 2
    assert "gpu.unavailable" in [item["event_type"] for item in events]
    summary = client.get(f"{API}/compute/summary", headers=owner).json()
    assert summary["gpus_available"] == 0
    assert summary["gpus_total"] == 0


def test_expired_token_and_revoked_environment_rejected(
    client, owner, session_factory
):
    env_id, token = _connect(client, owner)
    with session_factory() as db:
        row = db.scalar(select(ComputeAgentToken).where(ComputeAgentToken.environment_id == env_id))
        assert row is not None
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    expired = _heartbeat(client, token)
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "agent_token_invalid"

    revoked = client.post(
        f"{API}/compute/environments/{env_id}/revoke", headers=owner
    )
    assert revoked.status_code == 200, revoked.text
    env = revoked.json()
    assert env["status"] == "revoked"
    assert env["revoked_at"] is not None
    assert env["gpus"][0]["status"] == "unknown"
    with session_factory() as db:
        db_env = db.scalar(select(ComputeEnvironment).where(ComputeEnvironment.id == env_id))
        assert db_env is not None
        assert db_env.pairing_code_hash is None
    assert _heartbeat(client, token).status_code == 401
    # A revoked environment cannot be re-paired.
    retry_code = client.post(
        f"{API}/compute/environments/{env_id}/pairing-code", headers=owner
    )
    assert retry_code.status_code == 409


def test_new_pairing_code_rotates_credentials(client, owner):
    env_id, old_token = _connect(client, owner)
    issued = client.post(
        f"{API}/compute/environments/{env_id}/pairing-code", headers=owner
    )
    assert issued.status_code == 200, issued.text
    body = issued.json()
    assert body["pairing_code"].startswith("gcg_pair_")
    assert body["environment"]["status"] == "disconnected"
    # Old token was revoked immediately.
    assert _heartbeat(client, old_token).status_code == 401
    paired = _pair(client, body["pairing_code"])
    assert paired.status_code == 200
    new_token = paired.json()["agent_token"]
    assert new_token != old_token
    assert _heartbeat(client, new_token).status_code == 200


def test_notification_preferences_suppress_and_resume_categories(client, owner):
    env_id, token = _connect(client, owner)
    initial = client.get(f"{API}/notifications/preferences", headers=owner)
    assert initial.status_code == 200
    prefs = initial.json()
    assert all(prefs[key] is True for key in prefs if key != "updated_at")
    assert prefs["updated_at"] is None

    updated = client.put(
        f"{API}/notifications/preferences",
        json={"gpu_unavailable": False, "gpu_available": False},
        headers=owner,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["gpu_unavailable"] is False
    assert updated.json()["gpu_available"] is False
    assert updated.json()["session_disconnected"] is True

    before = [item["category"] for item in _notifications(client, owner)["items"]]
    assert before.count("gpu_available") == 1

    # Occupying the GPU records the event but no notification while disabled.
    busy = _heartbeat(
        client, token, _heartbeat_payload(gpus=[_gpu(utilization_percent=90.0)])
    )
    assert busy.status_code == 200
    categories = [item["category"] for item in _notifications(client, owner)["items"]]
    assert categories.count("gpu_unavailable") == 0
    assert "gpu.unavailable" in [
        item["event_type"] for item in _events(client, owner, env_id)["items"]
    ]

    # Idle again: gpu_available notification still suppressed.
    assert _heartbeat(client, token).status_code == 200
    assert (
        [item["category"] for item in _notifications(client, owner)["items"]].count(
            "gpu_available"
        )
        == 1
    )

    client.put(
        f"{API}/notifications/preferences",
        json={"gpu_unavailable": True, "gpu_available": True},
        headers=owner,
    )
    assert _heartbeat(
        client, token, _heartbeat_payload(gpus=[_gpu(utilization_percent=90.0)])
    ).status_code == 200
    categories = [item["category"] for item in _notifications(client, owner)["items"]]
    assert categories.count("gpu_unavailable") == 1

    for invalid in ({}, {"unknown": True}):
        assert (
            client.put(
                f"{API}/notifications/preferences", json=invalid, headers=owner
            ).status_code
            == 422
        )


def test_notification_center_mark_read_and_owner_scope(client, owner, session_factory):
    _connect(client, owner)
    listing = _notifications(client, owner)
    assert listing["unread_count"] == 2
    first = listing["items"][0]

    marked = client.post(f"{API}/notifications/{first['id']}/read", headers=owner)
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None
    assert _notifications(client, owner)["unread_count"] == 1

    unread_only = client.get(f"{API}/notifications?unread_only=true", headers=owner).json()
    assert unread_only["total"] == 1
    assert unread_only["items"][0]["read_at"] is None

    read_all = client.post(f"{API}/notifications/read-all", headers=owner)
    assert read_all.status_code == 200
    assert read_all.json() == {"updated": 1, "unread_count": 0}
    assert _notifications(client, owner)["unread_count"] == 0

    missing = client.post(f"{API}/notifications/not-a-real-id/read", headers=owner)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "notification_not_found"

    # Unauthenticated requests cannot read or change notifications.
    from fastapi.testclient import TestClient

    anonymous = TestClient(client.app)
    assert anonymous.get(f"{API}/notifications").status_code == 401
    assert anonymous.get(f"{API}/compute/environments").status_code == 401
    assert anonymous.get(f"{API}/compute/summary").status_code == 401
    assert anonymous.get(f"{API}/compute/events").status_code == 401
    assert anonymous.post(
        f"{API}/compute/environments", json={"name": "Guess", "provider": "colab"}
    ).status_code == 401
    anonymous.close()

    # Agent events belong to the owner and are persisted in compute_events.
    with session_factory() as db:
        assert db.scalar(select(func.count(Notification.id))) == 2
        assert db.scalar(select(func.count(ComputeEvent.id))) >= 2


def test_pending_jobs_compatibility_shows_eligible_without_starting(
    client, owner, session_factory
):
    env_id, token = _connect(
        client,
        owner,
        gpus=[_gpu(name="Small GPU", memory_total_mb=1024, memory_used_mb=900, utilization_percent=80.0)],
    )
    project = create_project(client, owner)
    model = create_model(client, owner, project["id"])
    version = create_model_version(client, owner, model["id"])
    dataset = create_dataset(client, owner, project["id"])
    uploaded = upload_version(client, owner, dataset["id"])
    assert uploaded.status_code == 201, uploaded.text
    dataset_version = uploaded.json()
    owner_id = _owner_id(session_factory)

    def add_job(title, params):
        with session_factory() as db:
            job = Job(
                id=new_id(),
                owner_id=owner_id,
                project_id=project["id"],
                kind="training.run",
                title=title,
                state="queued",
                params=params,
                created_at=utcnow(),
            )
            db.add(job)
            db.commit()
            return job.id

    good_id = add_job(
        "Eligible tiny run",
        {
            "model_version_id": version["id"],
            "dataset_version_id": dataset_version["id"],
            "required_memory_mb": 800,
            "environment_id": env_id,
        },
    )
    too_big_id = add_job(
        "Needs a bigger GPU",
        {
            "model_version_id": version["id"],
            "dataset_version_id": dataset_version["id"],
            "required_memory_mb": 4096,
        },
    )
    missing_dataset_id = add_job(
        "Missing dataset",
        {"model_version_id": version["id"], "dataset_version_id": "missing-dataset-version"},
    )

    # While the GPU is occupied, no job is eligible.
    env = _env(client, owner, env_id)
    assert env["gpus"][0]["status"] == "occupied"
    by_id = {item["job_id"]: item for item in env["eligible_jobs"]}
    assert set(by_id) == {good_id, too_big_id, missing_dataset_id}
    assert all(not item["eligible"] for item in by_id.values())
    assert any("No GPU is currently available" in reason for reason in by_id[good_id]["reasons"])

    # GPU becomes available.
    assert _heartbeat(
        client,
        token,
        _heartbeat_payload(gpus=[_gpu(name="Small GPU", memory_total_mb=1024)]),
    ).status_code == 200
    env = _env(client, owner, env_id)
    assert env["gpus"][0]["status"] == "available"
    by_id = {item["job_id"]: item for item in env["eligible_jobs"]}
    assert by_id[good_id]["eligible"] is True
    assert by_id[good_id]["compatible_gpu_indexes"] == [0]
    assert by_id[good_id]["reasons"] == []
    assert by_id[too_big_id]["eligible"] is False
    assert any("4096 MB" in reason for reason in by_id[too_big_id]["reasons"])
    assert by_id[missing_dataset_id]["eligible"] is False
    assert any("Dataset version is missing" in reason for reason in by_id[missing_dataset_id]["reasons"])

    summary = client.get(f"{API}/compute/summary", headers=owner).json()
    assert summary["queued_training_jobs"] == 3
    assert summary["eligible_jobs"] == 1

    notifications = _notifications(client, owner)
    eligible_notifications = [
        item for item in notifications["items"] if item["category"] == "job_eligible"
    ]
    assert len(eligible_notifications) == 1
    assert eligible_notifications[0]["resource_type"] == "job"
    assert eligible_notifications[0]["resource_id"] == good_id
    assert "did not start it automatically" in eligible_notifications[0]["body"]

    # Explicit proof: no job was started automatically.
    with session_factory() as db:
        training_states = {
            row.id: row.state
            for row in db.scalars(
                select(Job).where(Job.kind == "training.run")
            ).all()
        }
    assert training_states == {
        good_id: "queued",
        too_big_id: "queued",
        missing_dataset_id: "queued",
    }


def test_running_job_interrupted_notification_on_disconnect(
    client, owner, session_factory
):
    env_id, token = _connect(client, owner)
    project = create_project(client, owner)
    owner_id = _owner_id(session_factory)
    with session_factory() as db:
        job = Job(
            id=new_id(),
            owner_id=owner_id,
            project_id=project["id"],
            kind="training.run",
            title="Long pretraining run",
            state="running",
            params={"environment_id": env_id},
            started_at=utcnow(),
            created_at=utcnow(),
        )
        db.add(job)
        db.commit()
        job_id = job.id

    assert client.post(
        f"{API}/compute/agent/disconnect",
        json={"reason": "agent_stopped", "runtime_status": "terminated"},
        headers={"Authorization": f"Bearer {token}"},
    ).status_code == 200
    notifications = _notifications(client, owner)
    interrupted = [item for item in notifications["items"] if item["category"] == "job_interrupted"]
    assert len(interrupted) == 1
    assert interrupted[0]["resource_id"] == job_id
    assert "can no longer continue" in interrupted[0]["body"]


def test_rate_limiters_throttle_heartbeats_and_pairing(client, owner):
    throttle = HeartbeatThrottle()
    assert throttle.allow("env", min_interval_seconds=1.0, now=100.0) == (True, 0)
    allowed, retry_after = throttle.allow("env", min_interval_seconds=1.0, now=100.5)
    assert allowed is False
    assert retry_after >= 1
    assert throttle.allow("env", min_interval_seconds=1.0, now=102.0) == (True, 0)
    assert throttle.allow("other", min_interval_seconds=1.0, now=100.1) == (True, 0)
    assert throttle.allow("env", min_interval_seconds=0, now=102.01) == (True, 0)

    limiter = SlidingWindowLimiter()
    assert limiter.check("ip", limit=2, window_seconds=60, now=100.0) == (True, 0)
    assert limiter.check("ip", limit=2, window_seconds=60, now=101.0) == (True, 0)
    allowed, retry_after = limiter.check("ip", limit=2, window_seconds=60, now=102.0)
    assert allowed is False
    assert retry_after > 0
    assert limiter.check("ip", limit=2, window_seconds=60, now=161.0) == (True, 0)

    # Pairing endpoint is rate limited per client (20 attempts per minute by default).
    for _ in range(20):
        attempt = _pair(client, "gcg_pair_invalid-invalid-invalid")
        assert attempt.status_code == 401
    limited = _pair(client, "gcg_pair_invalid-invalid-invalid")
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert int(limited.headers["retry-after"]) > 0


def test_external_gpu_providers_and_public_agent_downloads(client, owner):
    for provider in (
        "kaggle",
        "runpod",
        "vast_ai",
        "lambda_labs",
        "paperspace",
        "lightning_ai",
        "custom",
    ):
        created = _create_env(client, owner, name=f"GPU {provider}", provider=provider)
        assert created["environment"]["provider"] == provider

    from fastapi.testclient import TestClient

    anonymous = TestClient(client.app)
    script = anonymous.get(f"{API}/compute/agent/script/gpu_watcher_agent.py")
    assert script.status_code == 200
    assert "GPU Watcher" in script.text
    assert "gpu_watcher_agent.py" in script.headers.get("content-disposition", "")
    assert "--list-datasets" in script.text
    assert "Retry-After" in script.text or "retry_after" in script.text
    notebook = anonymous.get(f"{API}/compute/agent/notebook/colab_genesis_agent.ipynb")
    assert notebook.status_code == 200
    assert "gpu_watcher_agent.py" in notebook.text
    assert "/api/v1/compute/agent/script/gpu_watcher_agent.py" in notebook.text
    assert "GENESIS_DATASET_ID" in notebook.text
    assert "drive.readonly" in notebook.text
    assert notebook.json()["nbformat"] == 4


def test_compute_api_imports_without_torch():
    import subprocess
    import sys

    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import app.main, app.api.routes.compute, app.api.routes.notifications, "
            "app.services.compute_service; "
            "print(any(m == 'torch' or m.startswith('torch.') for m in sys.modules))",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "False", probe.stderr
