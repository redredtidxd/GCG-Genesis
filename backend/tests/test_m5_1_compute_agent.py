"""M5.1 Genesis Compute Agent tests: releases, pairing, jobs, compatibility, security."""

from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.utils import utcnow
from app.models.worker import RemoteComputeJob, Worker, WorkerToken
from tests.helpers import API
from tests.test_training_api import _login_second_user, _make_second_user

WORKER_HEARTBEAT = {
    "utilization": {
        "cpu_utilization_percent": 7.5,
        "ram_used_mb": 2048,
        "ram_available_mb": 14336,
        "disk_free_mb": 50000,
        "disk_total_mb": 100000,
        "gpus": [],
        "process_status": "idle",
    }
}


def _caps(
    *,
    cuda=False,
    torch=True,
    gpu=False,
    ram=16384,
    cpu=8,
    gpu_mb=8192,
    **overrides,
):
    gpus = []
    if gpu:
        gpus = [
            {
                "index": 0,
                "name": "NVIDIA RTX Test",
                "memory_total_mb": gpu_mb,
                "memory_used_mb": 512,
                "utilization_percent": 4.0,
                "temperature_c": 41.0,
                "cuda_capability": "8.9",
                "driver_version": "610.88",
                "available": bool(cuda and torch),
            }
        ]
    caps = {
        "worker_version": "1.0.0",
        "os_name": "Windows",
        "os_version": "11",
        "architecture": "AMD64",
        "cpu_model": "Test CPU",
        "cpu_count": cpu,
        "ram_total_mb": ram,
        "gpu_info": gpus,
        "cuda_available": bool(cuda and torch),
        "cuda_version": "12.6" if (cuda and torch) else None,
        "cuda_capability": "8.9" if (cuda and torch) else None,
        "torch_installed": torch,
        "torch_version": "2.14.1+cu126" if torch else None,
        "precisions": ["fp32", "bf16", "fp16"] if (torch and cuda) else (["fp32", "bf16"] if torch else []),
        "supported_architectures": ["decoder_only_transformer"] if torch else [],
        "supported_strategies": ["causal_lm", "sft"] if torch else [],
    }
    caps.update(overrides)
    return caps


def _create_worker(client, headers, *, name="gpu-box", **extra):
    payload = {
        "name": name,
        "display_name": extra.pop("display_name", name.replace("-", " ").title()),
        "environment": extra.pop("environment", "remote"),
        "description": extra.pop("description", "Owner workstation"),
        "tags": extra.pop("tags", ["gpu", "office"]),
    }
    payload.update(extra)
    response = client.post(f"{API}/workers", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _enroll(client, code, caps=None):
    return client.post(
        f"{API}/workers/enroll",
        json={"enrollment_token": code, "capabilities": caps or _caps(cuda=True, gpu=True)},
    )


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _heartbeat(client, token, payload=None):
    return client.post(f"{API}/workers/heartbeat", json=payload or WORKER_HEARTBEAT, headers=_auth(token))


def _setup_worker(client, owner, *, name="gpu-box", caps=None, heartbeat=True):
    created = _create_worker(client, owner, name=name)
    enrolled = _enroll(client, created["enrollment_token"], caps)
    assert enrolled.status_code == 200, enrolled.text
    data = enrolled.json()
    if heartbeat:
        response = _heartbeat(client, data["worker_token"])
        assert response.status_code == 200, response.text
    return {
        "id": data["worker_id"],
        "token": data["worker_token"],
        "created": created,
    }


# ---------------------------------------------------------------------------
# Release catalog and verified artifact download
# ---------------------------------------------------------------------------
def test_agent_release_catalog_and_verified_download(client, tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_dist_dir", str(tmp_path))

    catalog = client.get(f"{API}/agent/releases/latest")
    assert catalog.status_code == 200, catalog.text
    release = catalog.json()
    assert release["name"] == "Genesis Compute Agent"
    assert release["version"] == "1.0.0"
    assert release["tag"] == "agent-v1.0.0"
    assert release["released_at"]
    assert release["requirements"] and release["changelog"] and release["os_support"]
    assert release["available"] is False
    assets = {asset["key"]: asset for asset in release["assets"]}
    assert {
        "windows-x64-installer",
        "windows-x64-zip",
        "linux-amd64-deb",
        "linux-amd64-tar",
    } <= set(assets)
    zip_asset = assets["windows-x64-zip"]
    assert zip_asset["os"] == "windows" and zip_asset["arch"] == "x64"
    assert zip_asset["install_steps"] and zip_asset["requirements"]
    assert zip_asset["available"] is False
    assert zip_asset["sha256"] is None and zip_asset["download_url"] is None
    assert zip_asset["github_url"].endswith(zip_asset["filename"])

    missing = client.get(f"{API}/agent/download/windows-x64-zip")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "agent_asset_unavailable"
    assert client.get(f"{API}/agent/download/not-a-real-asset").status_code == 404

    payload = b"verified-agent-artifact-bytes\x00\x01"
    target = tmp_path / zip_asset["filename"]
    target.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()

    refreshed = client.get(f"{API}/agent/releases/latest").json()
    assert refreshed["available"] is True
    asset = next(item for item in refreshed["assets"] if item["key"] == "windows-x64-zip")
    assert asset["available"] is True
    assert asset["size_bytes"] == len(payload)
    assert asset["sha256"] == expected
    assert asset["download_url"] == "/api/v1/agent/download/windows-x64-zip"

    download = client.get(asset["download_url"])
    assert download.status_code == 200
    assert download.content == payload
    assert download.headers["x-checksum-sha256"] == expected
    assert download.headers["x-agent-artifact"] == asset["filename"]
    assert download.headers["cache-control"] == "no-store"

    # Per-asset availability: other assets stay unavailable until hosted.
    assert next(item for item in refreshed["assets"] if item["key"] == "windows-x64-installer")["available"] is False


def test_release_asset_paths_cannot_escape_distribution_dir(tmp_path, monkeypatch):
    from app.services import agent_release_service

    settings = get_settings()
    monkeypatch.setattr(settings, "agent_dist_dir", str(tmp_path / "dist"))
    (tmp_path / "dist").mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"secret")
    # A traversal key is never served.
    try:
        path, _ = agent_release_service.resolve_asset_file("../outside.bin")
    except Exception as exc:  # noqa: BLE001
        assert getattr(exc, "status_code", 404) == 404
    else:
        assert path.is_relative_to(tmp_path / "dist")


# ---------------------------------------------------------------------------
# Pairing code lifecycle, enrollment, reconnect, revocation
# ---------------------------------------------------------------------------
def test_pairing_wizard_fields_issue_expire_reissue_and_single_use(client, owner, session_factory):
    # display_name defaults to name; description and tags persist.
    created_response = client.post(
        f"{API}/workers",
        json={
            "name": "laptop-01",
            "environment": "remote",
            "description": "Studio laptop",
            "tags": ["rtx", "studio"],
        },
        headers=owner,
    )
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    assert created["status"] == "pending"
    assert created["enrollment_token"].startswith("gcg_wkr_enroll_")
    worker_id = created["worker_id"]

    detail = client.get(f"{API}/workers/{worker_id}", headers=owner).json()
    assert detail["display_name"] == "laptop-01"
    assert detail["description"] == "Studio laptop"
    assert detail["tags"] == ["rtx", "studio"]
    assert detail["connection_status"] == "pending"
    assert detail["enrollment_expires_at"]

    # Invalid tags are rejected at validation.
    bad = client.post(
        f"{API}/workers",
        json={"name": "bad-tag", "tags": ["bad tag!"]},
        headers=owner,
    )
    assert bad.status_code == 422

    first_code = created["enrollment_token"]
    issued = client.post(f"{API}/workers/{worker_id}/pairing-code", headers=owner)
    assert issued.status_code == 200, issued.text
    issued_data = issued.json()
    second_code = issued_data["enrollment_token"]
    assert second_code != first_code
    assert issued_data["worker_id"] == worker_id
    assert issued_data["status"] == "pending"
    # Regenerating invalidates the older code.
    assert _enroll(client, first_code).status_code == 401

    # Expired pairing code is rejected, and a fresh one recovers the worker.
    with session_factory() as db:
        worker = db.get(Worker, worker_id)
        worker.enrollment_expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    expired = _enroll(client, second_code)
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "worker_enrollment_invalid"

    third = client.post(f"{API}/workers/{worker_id}/pairing-code", headers=owner).json()
    third_code = third["enrollment_token"]
    enrolled = _enroll(client, third_code)
    assert enrolled.status_code == 200, enrolled.text
    token = enrolled.json()["worker_token"]
    assert token.startswith("gcg_wkr_") and token != third_code

    # Single use: same pairing code cannot be replayed after enrollment.
    replay = _enroll(client, third_code)
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "worker_enrollment_invalid"

    detail = client.get(f"{API}/workers/{worker_id}", headers=owner).json()
    assert detail["connection_status"] == "online"
    assert detail["enrollment_expires_at"] is None
    assert detail["hardware"]["gpus"][0]["driver_version"] == "610.88"
    assert detail["hardware"]["gpus"][0]["cuda_capability"] == "8.9"
    assert detail["hardware"]["cuda_available"] is True
    assert detail["hardware"]["torch_version"] == "2.14.1+cu126"

    # No plaintext credential or pairing code is ever returned in owner views.
    listing = client.get(f"{API}/workers", headers=owner)
    assert listing.status_code == 200
    assert token not in listing.text and third_code not in listing.text
    assert "gcg_wkr" not in listing.text
    with session_factory() as db:
        stored = db.scalar(select(WorkerToken).where(WorkerToken.worker_id == worker_id))
        assert stored is not None and stored.token_hash != token
        assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()

    # Online workers cannot be issued another pairing code.
    while_online = client.post(f"{API}/workers/{worker_id}/pairing-code", headers=owner)
    assert while_online.status_code == 409
    assert while_online.json()["error"]["code"] == "worker_already_online"

    # Graceful disconnect marks offline; issuing a new code revokes old credentials.
    offline = client.post(
        f"{API}/workers/me/offline",
        json={"reason": "user_disconnected"},
        headers=_auth(token),
    )
    assert offline.status_code == 200, offline.text
    assert offline.json()["status"] == "offline"
    assert offline.json()["connection_status"] == "offline"
    reconnect = client.post(f"{API}/workers/{worker_id}/pairing-code", headers=owner)
    assert reconnect.status_code == 200, reconnect.text
    assert _heartbeat(client, token).status_code == 401
    new_token = _enroll(client, reconnect.json()["enrollment_token"]).json()["worker_token"]
    assert new_token != token
    assert _heartbeat(client, new_token).status_code == 200

    # Revocation invalidates the credential and blocks future pairing.
    revoked = client.post(f"{API}/workers/{worker_id}/revoke", headers=owner)
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert _heartbeat(client, new_token).status_code == 401
    blocked = client.post(f"{API}/workers/{worker_id}/pairing-code", headers=owner)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "worker_revoked"


def test_collaborator_cannot_access_or_control_another_owners_worker(
    client, owner, session_factory
):
    worker = _setup_worker(client, owner, name="owner-gpu")
    _make_second_user(session_factory, email="other-compute@gcg.example")
    other, other_headers = _login_second_user(client, email="other-compute@gcg.example")

    assert other.get(f"{API}/workers", headers=other_headers).json()["total"] == 0
    assert other.get(f"{API}/workers/{worker['id']}", headers=other_headers).status_code == 404
    assert (
        other.post(f"{API}/workers/{worker['id']}/pairing-code", headers=other_headers).status_code
        == 404
    )
    assert (
        other.post(f"{API}/workers/{worker['id']}/revoke", headers=other_headers).status_code
        == 404
    )
    assert (
        other.post(
            f"{API}/workers/{worker['id']}/remote-jobs",
            json={"kind": "hardware_test"},
            headers=other_headers,
        ).status_code
        == 404
    )
    assert other.get(f"{API}/workers/{worker['id']}/events", headers=other_headers).status_code == 404
    compatibility = other.get(f"{API}/workers/compatibility", headers=other_headers).json()
    assert compatibility["total"] == 0

    # A second owner can register and enroll their own independent worker.
    own = _setup_worker(other, other_headers, name="other-gpu")
    listed = other.get(f"{API}/workers", headers=other_headers).json()
    assert listed["total"] == 1 and listed["items"][0]["id"] == own["id"]
    assert client.get(f"{API}/workers", headers=owner).json()["total"] == 1

    # Anonymous and regular non-owner sessions cannot manage workers.
    from fastapi.testclient import TestClient

    from tests.conftest import OTHER_PASSWORD

    anonymous = TestClient(client.app)
    assert anonymous.get(f"{API}/workers").status_code == 401
    member = TestClient(client.app)
    registered = member.post(
        f"{API}/auth/register",
        json={
            "name": "Member User",
            "email": "member-compute@gcg.example",
            "password": OTHER_PASSWORD,
        },
    )
    assert registered.status_code == 201, registered.text
    member_headers = {"X-CSRF-Token": registered.json()["csrf_token"]}
    # A collaborator gets an isolated owner-scoped list and cannot touch the owner's workers.
    member_list = member.get(f"{API}/workers")
    assert member_list.status_code == 200
    assert member_list.json()["total"] == 0
    member_created = member.post(
        f"{API}/workers",
        json={"name": "collaborator-worker"},
        headers=member_headers,
    )
    assert member_created.status_code == 201, member_created.text
    member_workers = member.get(f"{API}/workers").json()
    assert member_workers["total"] == 1
    assert member_workers["items"][0]["id"] == member_created.json()["worker_id"]
    assert member.get(f"{API}/workers/{worker['id']}", headers=member_headers).status_code == 404
    assert (
        member.post(
            f"{API}/workers/{worker['id']}/remote-jobs",
            json={"kind": "hardware_test"},
            headers=member_headers,
        ).status_code
        == 404
    )
    assert client.get(f"{API}/workers/{worker['id']}", headers=owner).status_code == 200


# ---------------------------------------------------------------------------
# Remote isolated jobs
# ---------------------------------------------------------------------------
def _valid_hardware_result():
    return {
        "test_passed": True,
        "duration_ms": 1234.5,
        "cpu_iterations": 50000,
        "sha256_sample": "a" * 64,
        "device": "cpu",
        "torch_used": False,
        "torch_version": None,
        "gpu_name": None,
        "memory_peak_mb": 64,
    }


def _valid_smoke_result():
    return {
        "test_passed": True,
        "steps_completed": 20,
        "loss_start": 4.5,
        "loss_end": 3.1,
        "device": "cpu",
        "torch_version": "2.14.1+cu126",
        "duration_ms": 2000.0,
        "parameter_count": 12000,
    }


def test_remote_job_hardware_test_lifecycle_progress_and_result_validation(
    client, owner, session_factory
):
    worker = _setup_worker(client, owner, name="remote-gpu")
    created = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs",
        json={"kind": "hardware_test", "duration_seconds": 3, "steps": 5, "device": "auto"},
        headers=owner,
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "queued" and job["progress"] == 0
    job_id = job["id"]

    # Only one active remote job per worker; unknown payload fields rejected.
    assert (
        client.post(
            f"{API}/workers/{worker['id']}/remote-jobs",
            json={"kind": "hardware_test"},
            headers=owner,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{API}/workers/{worker['id']}/remote-jobs",
            json={"kind": "hardware_test", "command": "whoami"},
            headers=owner,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{API}/workers/{worker['id']}/remote-jobs",
            json={"kind": "hardware_test", "duration_seconds": 61},
            headers=owner,
        ).status_code
        == 422
    )

    assignment = client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"]))
    assert assignment.status_code == 200, assignment.text
    assigned = assignment.json()
    assert assigned["id"] == job_id and assigned["kind"] == "hardware_test"
    assert assigned["payload"]["operation"] == "hardware_test"
    limits = assigned["payload"]["limits"]
    assert limits == {
        "timeout_seconds": 33,
        "duration_seconds": 3,
        "steps": 5,
        "device": "auto",
        "cpu_threads": 2,
        "memory_limit_mb": 1024,
        "disk_limit_mb": 256,
    }
    assert "command" not in str(assigned["payload"]).lower()
    # Nothing else is queued.
    assert client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"])).json() is None

    listed = client.get(f"{API}/workers/{worker['id']}/remote-jobs", headers=owner).json()
    assert listed["total"] == 1 and listed["items"][0]["status"] == "running"

    progress = client.post(
        f"{API}/workers/me/jobs/{job_id}/progress",
        json={"progress": 55, "message": "CPU benchmark running"},
        headers=_auth(worker["token"]),
    )
    assert progress.status_code == 200, progress.text
    assert progress.json()["progress"] == 55
    assert progress.json()["progress_message"] == "CPU benchmark running"

    # Heartbeat reports the active remote job and the cancel flag.
    beat = _heartbeat(
        client,
        worker["token"],
        {**WORKER_HEARTBEAT, "current_job_id": job_id, "current_task_kind": "remote_job"},
    )
    assert beat.status_code == 200, beat.text
    assert beat.json()["cancel_requested_for_current_job"] is False
    detail = client.get(f"{API}/workers/{worker['id']}", headers=owner).json()
    assert detail["current_job_id"] == job_id
    assert detail["current_task_kind"] == "remote_job"

    # Malformed or invented results are rejected by the backend schema.
    bad = client.post(
        f"{API}/workers/me/jobs/{job_id}/result",
        json={"status": "completed", "result": {"test_passed": True}},
        headers=_auth(worker["token"]),
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "remote_job_result_invalid"
    still_running = client.get(
        f"{API}/workers/{worker['id']}/remote-jobs/{job_id}", headers=owner
    ).json()
    assert still_running["status"] == "running"

    result = client.post(
        f"{API}/workers/me/jobs/{job_id}/result",
        json={"status": "completed", "result": _valid_hardware_result()},
        headers=_auth(worker["token"]),
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["status"] == "completed"
    assert body["progress"] == 100
    assert body["result"]["sha256_sample"] == "a" * 64
    assert body["finished_at"]

    # Results cannot be submitted twice; finished jobs cannot be cancelled.
    assert (
        client.post(
            f"{API}/workers/me/jobs/{job_id}/result",
            json={"status": "completed", "result": _valid_hardware_result()},
            headers=_auth(worker["token"]),
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{API}/workers/{worker['id']}/remote-jobs/{job_id}/cancel", headers=owner
        ).status_code
        == 409
    )
    events = client.get(
        f"{API}/workers/{worker['id']}/events", params={"limit": 50}, headers=owner
    ).json()["items"]
    event_types = {event["event_type"] for event in events}
    assert {"remote_job.queued", "remote_job.started", "remote_job.completed"} <= event_types


def test_remote_job_training_smoke_requirements_and_cuda_gating(client, owner):
    # Worker without PyTorch: both torch jobs and CUDA are rejected.
    cpu = _setup_worker(client, owner, name="cpu-only", caps=_caps(torch=False))
    torch_missing = client.post(
        f"{API}/workers/{cpu['id']}/remote-jobs",
        json={"kind": "training_smoke"},
        headers=owner,
    )
    assert torch_missing.status_code == 422
    assert torch_missing.json()["error"]["code"] == "worker_torch_missing"
    cuda_missing = client.post(
        f"{API}/workers/{cpu['id']}/remote-jobs",
        json={"kind": "hardware_test", "device": "cuda"},
        headers=owner,
    )
    assert cuda_missing.status_code == 422
    assert cuda_missing.json()["error"]["code"] == "worker_gpu_unavailable"

    # CPU PyTorch worker can run a training smoke probe, but not CUDA.
    torch_cpu = _setup_worker(
        client, owner, name="torch-cpu", caps=_caps(torch=True, cuda=False, gpu=False)
    )
    cuda_rejected = client.post(
        f"{API}/workers/{torch_cpu['id']}/remote-jobs",
        json={"kind": "training_smoke", "device": "cuda"},
        headers=owner,
    )
    assert cuda_rejected.status_code == 422
    assert cuda_rejected.json()["error"]["code"] == "worker_gpu_unavailable"

    smoke = client.post(
        f"{API}/workers/{torch_cpu['id']}/remote-jobs",
        json={"kind": "training_smoke", "steps": 200, "device": "auto"},
        headers=owner,
    )
    assert smoke.status_code == 201, smoke.text
    job_id = smoke.json()["id"]
    assigned = client.get(f"{API}/workers/me/jobs/next", headers=_auth(torch_cpu["token"])).json()
    assert assigned["kind"] == "training_smoke"
    assert assigned["payload"]["limits"]["steps"] == 200
    assert assigned["payload"]["limits"]["timeout_seconds"] == 30

    # Garbage result kind is rejected by schema when status=completed.
    invalid_smoke = client.post(
        f"{API}/workers/me/jobs/{job_id}/result",
        json={"status": "completed", "result": _valid_hardware_result()},
        headers=_auth(torch_cpu["token"]),
    )
    assert invalid_smoke.status_code == 422
    result = client.post(
        f"{API}/workers/me/jobs/{job_id}/result",
        json={"status": "completed", "result": _valid_smoke_result()},
        headers=_auth(torch_cpu["token"]),
    )
    assert result.status_code == 200, result.text
    assert result.json()["result"]["steps_completed"] == 20

    # Verified GPU worker accepts explicit CUDA hardware probe.
    gpu = _setup_worker(client, owner, name="cuda-gpu", caps=_caps(cuda=True, torch=True, gpu=True))
    cuda_job = client.post(
        f"{API}/workers/{gpu['id']}/remote-jobs",
        json={"kind": "hardware_test", "device": "cuda", "duration_seconds": 2},
        headers=owner,
    )
    assert cuda_job.status_code == 201, cuda_job.text
    claimed = client.get(f"{API}/workers/me/jobs/next", headers=_auth(gpu["token"])).json()
    assert claimed["payload"]["limits"]["device"] == "cuda"
    assert claimed["payload"]["limits"]["timeout_seconds"] == 32


def test_remote_job_cancel_queued_running_and_offline_guard(client, owner):
    worker = _setup_worker(client, owner, name="cancel-box")

    # Cancel while still queued: it is never handed to the agent.
    queued = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs",
        json={"kind": "hardware_test", "duration_seconds": 2},
        headers=owner,
    ).json()
    cancelled = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs/{queued['id']}/cancel", headers=owner
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["error_code"] == "cancelled_by_owner"
    assert client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"])).json() is None

    # Cancel while running: heartbeat carries the cancel flag; completed report is coerced to cancelled.
    running = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs",
        json={"kind": "hardware_test", "duration_seconds": 2},
        headers=owner,
    ).json()
    claimed = client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"])).json()
    assert claimed["id"] == running["id"]
    cancel_running = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs/{running['id']}/cancel", headers=owner
    )
    assert cancel_running.status_code == 200
    assert cancel_running.json()["status"] == "running"
    assert cancel_running.json()["cancel_requested"] is True
    beat = _heartbeat(
        client,
        worker["token"],
        {**WORKER_HEARTBEAT, "current_job_id": running["id"], "current_task_kind": "remote_job"},
    )
    assert beat.status_code == 200
    assert beat.json()["cancel_requested_for_current_job"] is True
    final = client.post(
        f"{API}/workers/me/jobs/{running['id']}/result",
        json={"status": "completed", "result": _valid_hardware_result()},
        headers=_auth(worker["token"]),
    )
    assert final.status_code == 200
    assert final.json()["status"] == "cancelled"
    assert final.json()["result"] is None

    # Graceful offline prevents new jobs until the agent reconnects.
    offline = client.post(
        f"{API}/workers/me/offline", json={"reason": "paused_by_user"}, headers=_auth(worker["token"])
    )
    assert offline.status_code == 200
    denied = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs", json={"kind": "hardware_test"}, headers=owner
    )
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "worker_not_online"
    # Existing token reconnects with a heartbeat (network blip recovery).
    assert _heartbeat(client, worker["token"]).status_code == 200
    allowed = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs", json={"kind": "hardware_test"}, headers=owner
    )
    assert allowed.status_code == 201, allowed.text


def test_remote_job_owner_isolation_and_wrong_worker_reporting(
    client, owner, session_factory
):
    worker = _setup_worker(client, owner, name="isolated-box")
    job = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs",
        json={"kind": "hardware_test", "duration_seconds": 2},
        headers=owner,
    ).json()
    client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"]))

    _make_second_user(session_factory, email="other-jobs@gcg.example")
    other, other_headers = _login_second_user(client, email="other-jobs@gcg.example")
    other_worker = _setup_worker(other, other_headers, name="other-box")

    # Another owner cannot read or cancel the job or route it to their worker.
    assert (
        client.get(
            f"{API}/workers/{other_worker['id']}/remote-jobs/{job['id']}",
            headers=other_headers,
        ).status_code
        == 404
    )
    assert (
        other.post(
            f"{API}/workers/{other_worker['id']}/remote-jobs/{job['id']}/cancel",
            headers=other_headers,
        ).status_code
        == 404
    )
    # A different worker's credential cannot report progress or results for this job.
    for suffix, body in (
        ("progress", {"progress": 10, "message": "hijack"}),
        ("result", {"status": "completed", "result": _valid_hardware_result()}),
    ):
        hijack = other.post(
            f"{API}/workers/me/jobs/{job['id']}/{suffix}",
            json=body,
            headers=_auth(other_worker["token"]),
        )
        assert hijack.status_code == 404
        assert hijack.json()["error"]["code"] == "remote_job_not_found"
    # Worker can only claim its own owner's queue (empty for other worker).
    assert other.get(f"{API}/workers/me/jobs/next", headers=_auth(other_worker["token"])).json() is None
    # Job still visible to its real owner and unchanged.
    current = client.get(
        f"{API}/workers/{worker['id']}/remote-jobs/{job['id']}", headers=owner
    ).json()
    assert current["status"] == "running" and current["progress"] == 1


def test_heartbeat_timeout_lease_expiry_and_offline_recovery(client, owner, session_factory):
    worker = _setup_worker(client, owner, name="timeout-box")
    job = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs",
        json={"kind": "hardware_test", "duration_seconds": 2},
        headers=owner,
    ).json()
    claimed = client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"])).json()
    assert claimed["id"] == job["id"]

    # Lease expiry is enforced the next time the agent asks for work.
    with session_factory() as db:
        row = db.get(RemoteComputeJob, job["id"])
        row.lease_expires_at = utcnow() - timedelta(seconds=10)
        db.commit()
    assert client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"])).json() is None
    expired = client.get(
        f"{API}/workers/{worker['id']}/remote-jobs/{job['id']}", headers=owner
    ).json()
    assert expired["status"] == "failed"
    assert expired["error_code"] == "agent_lease_expired"

    # Heartbeat timeout marks the worker offline and fails its running job.
    second = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs",
        json={"kind": "hardware_test", "duration_seconds": 2},
        headers=owner,
    ).json()
    assert client.get(f"{API}/workers/me/jobs/next", headers=_auth(worker["token"])).json()["id"] == second["id"]
    with session_factory() as db:
        row = db.get(Worker, worker["id"])
        row.heartbeat_expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    # Any owner read recovers stale workers.
    detail = client.get(f"{API}/workers/{worker['id']}", headers=owner).json()
    assert detail["status"] == "offline"
    assert detail["connection_status"] == "offline"
    assert detail["heartbeat_fresh"] is False
    failed = client.get(
        f"{API}/workers/{worker['id']}/remote-jobs/{second['id']}", headers=owner
    ).json()
    assert failed["status"] == "failed"
    assert failed["error_code"] == "agent_offline"

    denied = client.post(
        f"{API}/workers/{worker['id']}/remote-jobs", json={"kind": "hardware_test"}, headers=owner
    )
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "worker_not_online"

    # The existing credential can reconnect after a transient heartbeat outage.
    beat = _heartbeat(client, worker["token"])
    assert beat.status_code == 200
    detail = client.get(f"{API}/workers/{worker['id']}", headers=owner).json()
    assert detail["connection_status"] == "online" and detail["heartbeat_fresh"] is True
    events = client.get(f"{API}/workers/{worker['id']}/events", headers=owner).json()["items"]
    assert any(event["event_type"] == "worker.disconnected" for event in events)
    assert any(event["event_type"] == "worker.connected" for event in events)


# ---------------------------------------------------------------------------
# Compatibility for Training Center / Workers
# ---------------------------------------------------------------------------
def test_worker_compatibility_reports_real_reasons_and_filters(client, owner, session_factory):
    gpu = _setup_worker(
        client,
        owner,
        name="compat-gpu",
        caps=_caps(cuda=True, torch=True, gpu=True, ram=32768, gpu_mb=12288),
    )
    cpu = _setup_worker(
        client,
        owner,
        name="compat-cpu",
        caps=_caps(cuda=False, torch=False, gpu=False, ram=8192),
    )
    offline = _setup_worker(
        client,
        owner,
        name="compat-offline",
        caps=_caps(cuda=True, torch=True, gpu=True, ram=32768, gpu_mb=12288),
    )
    with session_factory() as db:
        row = db.get(Worker, offline["id"])
        row.heartbeat_expires_at = utcnow() - timedelta(seconds=30)
        db.commit()

    result = client.get(
        f"{API}/workers/compatibility",
        params={"min_ram_mb": 16384, "min_vram_mb": 8192, "require_torch": "true", "require_cuda": "true"},
        headers=owner,
    )
    assert result.status_code == 200, result.text
    items = {item["name"]: item for item in result.json()["items"]}
    assert result.json()["total"] == 3
    assert items["compat-gpu"]["compatible"] is True
    assert items["compat-gpu"]["online"] is True
    assert items["compat-gpu"]["ram_total_mb"] == 32768
    assert items["compat-gpu"]["vram_total_mb"] == 12288
    assert items["compat-gpu"]["vram_free_mb"] == 12288
    assert items["compat-gpu"]["gpu_count"] == 1
    assert items["compat-gpu"]["torch_version"] == "2.14.1+cu126"
    assert items["compat-gpu"]["reasons"] == []

    assert items["compat-cpu"]["compatible"] is False
    reasons = " ".join(items["compat-cpu"]["reasons"])
    assert "PyTorch" in reasons and "CUDA" in reasons
    assert "RAM" in reasons
    assert items["compat-cpu"]["online"] is True
    assert items["compat-cpu"]["ram_free_mb"] == 8192

    assert items["compat-offline"]["compatible"] is False
    assert items["compat-offline"]["online"] is False
    assert any("offline" in reason.lower() for reason in items["compat-offline"]["reasons"])

    # Relaxed query: CPU torch-less worker still fails require_torch=false? It should be compatible.
    relaxed = client.get(
        f"{API}/workers/compatibility",
        params={"require_torch": "false", "require_cuda": "false"},
        headers=owner,
    ).json()
    relaxed_items = {item["name"]: item for item in relaxed["items"]}
    assert relaxed_items["compat-cpu"]["compatible"] is True
    assert relaxed_items["compat-offline"]["compatible"] is False

    # Disabled workers report a maintenance/status reason and stay incompatible.
    disabled = client.post(f"{API}/workers/{gpu['id']}/disable", headers=owner)
    assert disabled.status_code == 200
    after_disable = client.get(f"{API}/workers/compatibility", headers=owner).json()
    gpu_item = next(item for item in after_disable["items"] if item["name"] == "compat-gpu")
    assert gpu_item["compatible"] is False
    assert any("disabled" in reason.lower() for reason in gpu_item["reasons"])

    # Revoked workers disappear from compatibility results.
    client.post(f"{API}/workers/{cpu['id']}/revoke", headers=owner)
    final = client.get(f"{API}/workers/compatibility", headers=owner).json()
    assert all(item["name"] != "compat-cpu" for item in final["items"])


def test_worker_settings_limits_are_bounded_and_real_heartbeat_stored(client, owner):
    worker = _setup_worker(client, owner, name="heartbeat-box")
    payload = {
        **WORKER_HEARTBEAT,
        "utilization": {
            **WORKER_HEARTBEAT["utilization"],
            "cpu_utilization_percent": 42.25,
            "gpus": [
                {
                    "index": 0,
                    "utilization_percent": 12.5,
                    "memory_used_mb": 1024,
                    "memory_total_mb": 8192,
                    "temperature_c": 48.0,
                    "available": True,
                }
            ],
        },
    }
    beat = _heartbeat(client, worker["token"], payload)
    assert beat.status_code == 200, beat.text
    assert beat.json()["worker_id"] == worker["id"]
    assert beat.json()["status"] == "online"
    detail = client.get(f"{API}/workers/{worker['id']}", headers=owner).json()
    assert detail["resource_utilization"]["cpu_utilization_percent"] == 42.25
    assert detail["resource_utilization"]["gpus"][0]["memory_used_mb"] == 1024
    assert detail["hardware"]["gpus"][0]["available"] is True
    assert detail["available_resources"]["gpus"][0]["runtime_available"] is True

    # Invalid utilization (used > total, unknown field) is rejected.
    bad = {
        **WORKER_HEARTBEAT,
        "utilization": {
            **WORKER_HEARTBEAT["utilization"],
            "disk_free_mb": 200000,
            "disk_total_mb": 100000,
        },
    }
    assert _heartbeat(client, worker["token"], bad).status_code == 422
    # A worker token cannot touch owner endpoints (no owner session cookie).
    from fastapi.testclient import TestClient

    token_only = TestClient(client.app)
    assert token_only.get(f"{API}/workers", headers=_auth(worker["token"])).status_code == 401
    assert token_only.get(f"{API}/agent/releases/latest").status_code == 200
