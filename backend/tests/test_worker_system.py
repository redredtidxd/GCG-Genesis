"""M6 Worker System tests: enrollment, auth, scheduling, leases, recovery, runtime limits."""

from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, update
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.utils import utcnow
from app.models.checkpoint import Checkpoint
from app.models.training import TrainingJob
from app.models.worker import ResourceReservation, Worker, WorkerEvent, WorkerToken
from app.services import event_service
from app.services.training_service import reconcile_stale_jobs
from app.worker.capabilities import WorkerCapabilities
from app.worker.evaluation_worker import run_evaluation_once  # noqa: F401
from app.worker.executor import WorkerExecutor
from app.worker.leases import WorkerLeaseManager
from app.worker.manager import worker_enroll_limiter
from app.worker.policy import WorkerPolicyManager
from app.worker.recovery import WorkerRecoveryManager
from app.worker.resource_monitor import WorkerResourceMonitor
from app.worker.scheduler import WorkerScheduler
from app.worker.training_worker import (
    _guarded_update,
    claim_job,
    process_claimed_job,
    run_worker_once,
)
from tests.helpers import API
from tests.test_checkpoint_api import _login_second_user, _make_second_user
from tests.test_training_api import _payload, _setup_training_ready

WORKER_HEARTBEAT = {
    "utilization": {
        "cpu_utilization_percent": 5.0,
        "ram_used_mb": 1024,
        "ram_available_mb": 15360,
        "disk_free_mb": 50000,
        "disk_total_mb": 100000,
        "gpus": [],
        "process_status": "idle",
    }
}


def _cpu_caps(**overrides):
    caps = {
        "worker_version": "0.6.0",
        "os_name": "Linux",
        "os_version": "test",
        "architecture": "x86_64",
        "cpu_model": "Test CPU",
        "cpu_count": 4,
        "ram_total_mb": 16384,
        "gpu_info": [],
        "cuda_available": False,
        "cuda_version": None,
        "cuda_capability": None,
        "torch_installed": True,
        "torch_version": "2.16.0+cpu",
        "precisions": ["fp32"],
        "supported_architectures": ["decoder_only_transformer"],
        "supported_strategies": ["causal_lm", "sft"],
    }
    caps.update(overrides)
    return caps


def _register_worker(client, owner, name="worker-a", environment="local"):
    response = client.post(
        f"{API}/workers",
        json={"name": name, "display_name": name.title(), "environment": environment},
        headers=owner,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _enroll(client, enrollment_token, capabilities=None):
    return client.post(
        f"{API}/workers/enroll",
        json={
            "enrollment_token": enrollment_token,
            "capabilities": capabilities or _cpu_caps(),
        },
    )


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _heartbeat(client, token, payload=None):
    return client.post(
        f"{API}/workers/heartbeat",
        json=payload or WORKER_HEARTBEAT,
        headers=_auth(token),
    )


def _setup_worker(client, owner, *, name="worker-a", capabilities=None, environment="local"):
    registration = _register_worker(client, owner, name=name, environment=environment)
    enrolled = _enroll(client, registration["enrollment_token"], capabilities)
    assert enrolled.status_code == 200, enrolled.text
    data = enrolled.json()
    heartbeat = _heartbeat(client, data["worker_token"])
    assert heartbeat.status_code == 200, heartbeat.text
    return {
        "id": data["worker_id"],
        "token": data["worker_token"],
        "registration": registration,
    }


def test_worker_registration_enrollment_credentials_and_security(
    client, owner, session_factory, monkeypatch
):
    created = _register_worker(client, owner, name="local-a", environment="local")
    assert created["status"] == "pending"
    token = created["enrollment_token"]
    assert token.startswith("gcg_wkr_enroll_")
    assert created["worker_id"] in created["message"] or created["worker_id"]

    with session_factory() as db:
        worker = db.get(Worker, created["worker_id"])
        assert worker is not None
        assert worker.enrollment_token_hash != token
        assert len(worker.enrollment_token_hash) == 64
        assert db.scalar(select(WorkerToken).where(WorkerToken.worker_id == worker.id)) is None
    audit = client.get(f"{API}/audit", params={"resource_type": "worker"}, headers=owner)
    assert audit.status_code == 200
    assert any(item["action"] == "worker.registered" for item in audit.json()["items"])

    # Unknown capability fields and inconsistent hardware claims are rejected.
    unknown = _cpu_caps(extra_field=True)
    assert _enroll(client, token, unknown).status_code == 422
    inconsistent_fp16 = _cpu_caps(precisions=["fp32", "fp16"], cuda_available=False)
    assert _enroll(client, token, inconsistent_fp16).status_code == 422
    bad_bounds = _cpu_caps(cpu_count=0)
    assert _enroll(client, token, bad_bounds).status_code == 422
    gpu_not_available = _cpu_caps(
        cuda_available=False,
        gpu_info=[
            {
                "index": 0,
                "name": "Detected GPU",
                "memory_total_mb": 8192,
                "available": True,
            }
        ],
    )
    assert _enroll(client, token, gpu_not_available).status_code == 422

    enrolled = _enroll(client, token)
    assert enrolled.status_code == 200, enrolled.text
    data = enrolled.json()
    worker_id = data["worker_id"]
    worker_token = data["worker_token"]
    assert worker_token.startswith("gcg_wkr_") and worker_token != token
    assert data["heartbeat_interval_seconds"] >= 1

    # One-time enrollment token cannot be reused.
    replayed = _enroll(client, token)
    assert replayed.status_code == 401
    assert replayed.json()["error"]["code"] == "worker_enrollment_invalid"

    with session_factory() as db:
        worker = db.get(Worker, worker_id)
        assert worker.status == "online"
        assert worker.enrollment_token_hash is None
        stored = db.scalar(select(WorkerToken).where(WorkerToken.worker_id == worker_id))
        assert stored.token_hash != worker_token
        assert stored.token_hash == __import__("hashlib").sha256(worker_token.encode()).hexdigest()

    # Heartbeat authentication.
    assert client.post(f"{API}/workers/heartbeat", json=WORKER_HEARTBEAT).status_code == 401
    assert client.post(
        f"{API}/workers/heartbeat", json=WORKER_HEARTBEAT, headers=_auth("gcg_wkr_bogus")
    ).status_code == 401
    heartbeat = _heartbeat(client, worker_token)
    assert heartbeat.status_code == 200, heartbeat.text
    assert heartbeat.json()["status"] == "online"
    assert "token" not in heartbeat.json()

    me = client.get(f"{API}/workers/me", headers=_auth(worker_token))
    assert me.status_code == 200 and me.json()["id"] == worker_id
    assert "worker_token" not in me.text
    assert "token_hash" not in me.text

    # A worker can only report a job that is assigned to it.
    other_job = client.get(f"{API}/workers/{worker_id}/jobs", headers=owner)
    assert other_job.status_code == 200
    bad_current = {
        **WORKER_HEARTBEAT,
        "current_job_id": "not-a-real-job",
        "current_task_kind": "training",
    }
    assert _heartbeat(client, worker_token, bad_current).status_code == 422

    # Owner-scoped view does not expose credential secrets.
    listing = client.get(f"{API}/workers", headers=owner)
    assert listing.status_code == 200 and listing.json()["total"] == 1
    assert "token" not in listing.text
    assert "gcg_wkr" not in listing.text

    # Credential rotation by owner revokes the old token and returns the new one once.
    rotated = client.post(f"{API}/workers/{worker_id}/rotate-credentials", headers=owner)
    assert rotated.status_code == 200, rotated.text
    new_token = rotated.json()["worker_token"]
    assert new_token != worker_token
    assert _heartbeat(client, worker_token).status_code == 401
    assert _heartbeat(client, new_token).status_code == 200
    self_rotated = client.post(
        f"{API}/workers/me/rotate", headers=_auth(new_token)
    )
    assert self_rotated.status_code == 200, self_rotated.text
    self_token = self_rotated.json()["worker_token"]
    assert _heartbeat(client, new_token).status_code == 401
    assert _heartbeat(client, self_token).status_code == 200

    # Token expiry and revocation.
    with session_factory() as db:
        token_row = db.scalar(
            select(WorkerToken).where(WorkerToken.worker_id == worker_id, WorkerToken.revoked_at.is_(None))
        )
        token_row.expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    assert _heartbeat(client, self_token).status_code == 401
    rotation = client.post(
        f"{API}/workers/{worker_id}/rotate-credentials", headers=owner
    ).json()["worker_token"]
    revoked = client.post(f"{API}/workers/{worker_id}/revoke", headers=owner)
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    assert _heartbeat(client, rotation).status_code == 401
    assert client.post(
        f"{API}/workers/{worker_id}/rotate-credentials", headers=owner
    ).status_code == 409

    # Expired enrollment token.
    second = _register_worker(client, owner, name="local-b")
    with session_factory() as db:
        row = db.get(Worker, second["worker_id"])
        row.enrollment_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    expired_enroll = _enroll(client, second["enrollment_token"])
    assert expired_enroll.status_code == 401

    # Enrollment rate limit.
    worker_enroll_limiter.clear()
    monkeypatch.setattr(get_settings(), "worker_enroll_rate_limit_per_minute", 3)
    for _ in range(3):
        assert _enroll(client, "gcg_wkr_enroll_invalid-token-value").status_code == 401
    limited = _enroll(client, "gcg_wkr_enroll_invalid-token-value")
    assert limited.status_code == 429
    worker_enroll_limiter.clear()

    # Owner isolation: another owner cannot see or manage this worker.
    _make_second_user(session_factory)
    other_client, other_headers = _login_second_user(client)
    assert other_client.get(f"{API}/workers/{created['worker_id']}", headers=other_headers).status_code == 404
    assert other_client.post(
        f"{API}/workers/{created['worker_id']}/drain", headers=other_headers
    ).status_code == 404
    assert other_client.get(f"{API}/workers", headers=other_headers).json()["total"] == 0
    assert _heartbeat(client, rotation).status_code == 401

    events = client.get(f"{API}/workers/{worker_id}/events", headers=owner)
    assert events.status_code == 200
    types = {item["event_type"] for item in events.json()["items"]}
    assert {"worker.registered", "worker.enrolled", "worker.credential_rotated", "worker.revoked"} <= types


def test_worker_capability_validation_and_hardware_reporting(client, owner, session_factory):
    gpu_detected = _cpu_caps(
        worker_version="0.6.0",
        gpu_info=[
            {
                "index": 0,
                "name": "Detected GPU",
                "memory_total_mb": 8192,
                "memory_used_mb": 512,
                "utilization_percent": 3.0,
                "cuda_capability": "8.9",
                "available": False,
            }
        ],
    )
    worker = _setup_worker(client, owner, name="gpu-host", capabilities=gpu_detected)
    detail = client.get(f"{API}/workers/{worker['id']}", headers=owner).json()
    assert detail["hardware"]["gpus"][0]["name"] == "Detected GPU"
    assert detail["hardware"]["gpus"][0]["available"] is False
    assert detail["hardware"]["cuda_available"] is False
    assert detail["available_resources"]["gpus"][0]["runtime_available"] is False
    assert detail["connection_status"] == "online"
    assert detail["heartbeat_fresh"] is True

    # Zero utilization is preserved; unavailable values stay null.
    payload = {
        "utilization": {
            "cpu_utilization_percent": 0.0,
            "ram_used_mb": 0,
            "ram_available_mb": None,
            "disk_free_mb": None,
            "disk_total_mb": None,
            "gpus": [
                {
                    "index": 0,
                    "utilization_percent": None,
                    "memory_used_mb": None,
                    "memory_total_mb": 8192,
                    "temperature_c": None,
                    "available": False,
                }
            ],
            "process_status": "idle",
        }
    }
    heartbeat = _heartbeat(client, worker["token"], payload)
    assert heartbeat.status_code == 200, heartbeat.text
    detail = client.get(f"{API}/workers/{worker['id']}", headers=owner).json()
    util = detail["resource_utilization"]
    assert util["cpu_utilization_percent"] == 0.0
    assert util["ram_used_mb"] == 0
    assert util["ram_available_mb"] is None
    assert util["gpus"][0]["utilization_percent"] is None

    # Invalid utilization is rejected instead of stored.
    bad = {
        "utilization": {
            "cpu_utilization_percent": 150,
            "ram_used_mb": -5,
            "gpus": [],
            "process_status": "idle",
        }
    }
    assert _heartbeat(client, worker["token"], bad).status_code == 422
    assert _heartbeat(
        client,
        worker["token"],
        {"utilization": {"disk_free_mb": 200, "disk_total_mb": 100, "gpus": []}},
    ).status_code == 422

    # Real host capability collection produces a validated payload.
    capabilities = WorkerCapabilities().collect()
    assert capabilities.cpu_count >= 1 and capabilities.ram_total_mb >= 128
    assert "decoder_only_transformer" in capabilities.supported_architectures
    assert "causal_lm" in capabilities.supported_strategies
    assert ("fp16" in capabilities.precisions) == capabilities.cuda_available
    if not capabilities.cuda_available:
        assert all(gpu.available is False for gpu in capabilities.gpu_info)
    utilization = WorkerResourceMonitor().collect_utilization(sample_cpu=False)
    assert utilization["process_status"] == "idle"
    assert utilization["cpu_utilization_percent"] is None  # sampling disabled, not zero
    ok, reasons = WorkerCapabilities.supports(
        capabilities,
        architecture="decoder_only_transformer",
        strategy="causal_lm",
        precision="fp32",
    )
    assert ok and reasons == []


def test_scheduler_compatibility_priority_reservations_and_claim(
    client, owner, session_factory, monkeypatch
):
    env = _setup_training_ready(client, owner)
    settings = get_settings()

    # Incompatible worker (wrong strategy) is registered before the jobs so they
    # remain queued with real scheduling rejection reasons instead of legacy inline execution.
    bad_caps = _cpu_caps(supported_strategies=["sft"], supported_architectures=["decoder_only_transformer"])
    bad_worker = _setup_worker(client, owner, name="bad-strategy", capabilities=bad_caps)

    # Low and high priority queued jobs with different config hashes.
    low_payload = {**_payload(env, max_steps=3), "priority": "low"}
    high_payload = {**_payload(env, max_steps=4), "priority": "high"}
    low = client.post(f"{API}/training/jobs", json=low_payload, headers=owner)
    high = client.post(f"{API}/training/jobs", json=high_payload, headers=owner)
    assert low.status_code == 202 and high.status_code == 202, low.text + high.text
    low_id, high_id = low.json()["id"], high.json()["id"]
    for job_id in (low_id, high_id):
        assert client.post(f"{API}/training/jobs/{job_id}/start", headers=owner).status_code == 202

    queue = client.get(f"{API}/scheduler/queue", headers=owner)
    assert queue.status_code == 200, queue.text
    data = queue.json()
    assert data["online_workers"] == 1
    positions = {item["training_job_id"]: item["queue_position"] for item in data["items"]}
    assert positions[high_id] == 1 and positions[low_id] == 2
    assert "No compatible worker" in data["items"][0]["selection_reason"]

    high_item = next(item for item in data["items"] if item["training_job_id"] == high_id)
    assert high_item["eligible_workers"] == []
    assert high_item["rejected_workers"][0]["worker_id"] == bad_worker["id"]
    assert any("strategy" in reason.lower() for reason in high_item["rejected_workers"][0]["reasons"])

    # Worker with insufficient RAM is rejected with a resource reason.
    tiny_caps = _cpu_caps(cpu_count=1, ram_total_mb=128)
    tiny_worker = _setup_worker(client, owner, name="tiny-ram", capabilities=tiny_caps)
    queue = client.get(f"{API}/scheduler/queue", headers=owner).json()
    high_item = next(item for item in queue["items"] if item["training_job_id"] == high_id)
    tiny_eval = next(item for item in high_item["rejected_workers"] if item["worker_id"] == tiny_worker["id"])
    assert any("RAM" in reason for reason in tiny_eval["reasons"])

    # Compatible CPU worker gets the high-priority job assigned.
    good_worker = _setup_worker(client, owner, name="good-cpu")
    run = client.post(f"{API}/scheduler/run", headers=owner)
    assert run.status_code == 200, run.text
    assert run.json()["assigned_jobs"] == 1
    high_detail = client.get(f"{API}/training/jobs/{high_id}", headers=owner).json()
    assert high_detail["assigned_worker_id"] == good_worker["id"]
    assert "Selected worker 'good-cpu'" in high_detail["schedule_reason"]
    assert high_detail["status"] == "queued"

    low_detail = client.get(f"{API}/training/jobs/{low_id}", headers=owner).json()
    assert low_detail["assigned_worker_id"] is None

    # Reservations exist and reduce available resources.
    with session_factory() as db:
        reservations = list(
            db.scalars(
                select(ResourceReservation).where(
                    ResourceReservation.training_job_id == high_id,
                    ResourceReservation.status == "active",
                )
            )
        )
        types = {item.resource_type for item in reservations}
        assert {"cpu_core", "ram_mb"} <= types
    worker_detail = client.get(f"{API}/workers/{good_worker['id']}", headers=owner).json()
    assert worker_detail["available_resources"]["cpu_cores"] == 3
    assert len(worker_detail["active_reservations"]) == 2

    # Policy fairness limit for one owner (monkeypatched to one active job).
    monkeypatch.setattr(settings, "worker_max_jobs_per_owner", 1)
    second_good = _setup_worker(client, owner, name="good-cpu-2")
    queue = client.get(f"{API}/scheduler/queue", headers=owner).json()
    low_item = next(item for item in queue["items"] if item["training_job_id"] == low_id)
    assert any("policy limit" in reason.lower() or "active job" in reason.lower() for reason in [low_item["selection_reason"]])
    monkeypatch.setattr(settings, "worker_max_jobs_per_owner", 4)

    # CUDA job is rejected by CPU-only workers and by a CUDA worker with no available GPU.
    cuda_payload = _payload(
        env,
        max_steps=5,
        device="cuda:0",
        precision="fp16",
        allow_cpu_fallback=False,
    )
    cuda = client.post(f"{API}/training/jobs", json=cuda_payload, headers=owner)
    assert cuda.status_code == 202, cuda.text
    cuda_id = cuda.json()["id"]
    assert client.post(f"{API}/training/jobs/{cuda_id}/start", headers=owner).status_code == 202
    queue = client.get(f"{API}/scheduler/queue", headers=owner).json()
    cuda_item = next(item for item in queue["items"] if item["training_job_id"] == cuda_id)
    assert cuda_item["eligible_workers"] == []
    good_eval = next(item for item in cuda_item["rejected_workers"] if item["worker_id"] == good_worker["id"])
    assert any("CUDA" in reason for reason in good_eval["reasons"])
    assert any("fp16" in reason or "Precision" in reason for reason in good_eval["reasons"])

    cuda_no_gpu_caps = _cpu_caps(
        cuda_available=True,
        cuda_version="12.4",
        precisions=["fp32", "fp16"],
        supported_strategies=["causal_lm", "sft"],
        gpu_info=[
            {
                "index": 0,
                "name": "Detected GPU",
                "memory_total_mb": 8192,
                "available": False,
            }
        ],
    )
    cuda_worker = _setup_worker(client, owner, name="cuda-no-gpu", capabilities=cuda_no_gpu_caps)
    queue = client.get(f"{API}/scheduler/queue", headers=owner).json()
    cuda_item = next(item for item in queue["items"] if item["training_job_id"] == cuda_id)
    cuda_eval = next(item for item in cuda_item["rejected_workers"] if item["worker_id"] == cuda_worker["id"])
    assert any("available GPU" in reason or "VRAM" in reason for reason in cuda_eval["reasons"])

    # Atomic claim: only the assigned worker can claim, exactly once, with fencing.
    with session_factory() as db:
        wrong = claim_job(db, high_id, worker_id=second_good["id"], require_assignment=True)
        assert wrong is None
    with session_factory() as db:
        claimed = claim_job(db, high_id, worker_id=good_worker["id"], require_assignment=True)
        assert claimed is not None
        fence = int(claimed.lease_fence)
        assert fence >= 1 and claimed.lease_owner == good_worker["id"]
        assert claimed.status == "preparing"
    with session_factory() as db:
        duplicate = claim_job(db, high_id, worker_id=good_worker["id"], require_assignment=True)
        assert duplicate is None
        # Fencing: a stale fence cannot update the job.
        stale = WorkerLeaseManager().guarded_update(
            db, job_id=high_id, worker_id=good_worker["id"], fence=fence - 1, values={}
        )
        assert stale == "lease_lost"

    # Complete the claimed job with the real engine; reservation is released.
    with session_factory() as db:
        claimed_row = db.get(TrainingJob, high_id)
        outcome = process_claimed_job(
            db, claimed_row, worker_id=good_worker["id"], fence=fence
        )
        assert outcome == "completed"
    completed = client.get(f"{API}/training/jobs/{high_id}", headers=owner).json()
    assert completed["status"] == "completed" and completed["current_step"] == 4
    with session_factory() as db:
        active = list(
            db.scalars(
                select(ResourceReservation).where(
                    ResourceReservation.training_job_id == high_id,
                    ResourceReservation.status == "active",
                )
            )
        )
        assert active == []
        released = list(
            db.scalars(
                select(ResourceReservation).where(
                    ResourceReservation.training_job_id == high_id,
                    ResourceReservation.status == "released",
                )
            )
        )
        assert len(released) == 2
    worker_detail = client.get(f"{API}/workers/{good_worker['id']}", headers=owner).json()
    assert worker_detail["available_resources"]["cpu_cores"] == 4
    assert worker_detail["active_reservations"] == []

    # Scheduler no longer blocked by owner limit; low job gets assigned to a worker.
    run = client.post(f"{API}/scheduler/run", headers=owner)
    assert run.status_code == 200
    assert run.json()["assigned_jobs"] >= 1

    # Priority claim ordering for unassigned legacy claim (no job id).
    env2 = _setup_training_ready(client, owner, identifier="prio2", dataset_identifier="prio2-corpus")
    # No registered worker is compatible with the new pipeline? Existing workers are;
    # create jobs and claim directly before scheduling assigns them.
    low2 = client.post(
        f"{API}/training/jobs",
        json={**_payload(env2, max_steps=2), "priority": "low"},
        headers=owner,
    ).json()
    high2 = client.post(
        f"{API}/training/jobs",
        json={**_payload(env2, max_steps=3), "priority": "high"},
        headers=owner,
    ).json()
    for item in (low2, high2):
        client.post(f"{API}/training/jobs/{item['id']}/start", headers=owner)
    # Clear any automatic assignment from the start endpoint scheduler pass.
    with session_factory() as db:
        db.execute(
            update(TrainingJob)
            .where(TrainingJob.id.in_([low2["id"], high2["id"]]))
            .values(assigned_worker_id=None)
        )
        db.execute(
            update(ResourceReservation)
            .where(ResourceReservation.training_job_id.in_([low2["id"], high2["id"]]))
            .values(status="released")
        )
        db.commit()
    with session_factory() as db:
        claimed_high = claim_job(db, None, worker_id="legacy-priority-worker")
        assert claimed_high is not None and claimed_high.id == high2["id"]

    # Cancellation releases reservations for a queued assigned job.
    with session_factory() as db:
        j = db.get(TrainingJob, low2["id"])
        j.status = "queued"
        j.assigned_worker_id = good_worker["id"]
        j.dispatch_requested = True
        db.add(
            ResourceReservation(
                id="test-reservation-cancel",
                owner_id=j.owner_id,
                worker_id=good_worker["id"],
                training_job_id=j.id,
                task_kind="training",
                resource_type="cpu_core",
                units=1,
                fencing_token=1,
                status="active",
                created_at=utcnow(),
            )
        )
        db.commit()
    cancelled = client.post(f"{API}/training/jobs/{low2['id']}/cancel", headers=owner)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    with session_factory() as db:
        remaining = list(
            db.scalars(
                select(ResourceReservation).where(
                    ResourceReservation.training_job_id == low2["id"],
                    ResourceReservation.status == "active",
                )
            )
        )
        assert remaining == []


def test_worker_heartbeat_expiry_maintenance_and_lifecycle(client, owner, session_factory):
    env = _setup_training_ready(client, owner)
    worker = _setup_worker(client, owner, name="life-worker")

    job = client.post(f"{API}/training/jobs", json=_payload(env, max_steps=2), headers=owner)
    assert job.status_code == 202, job.text
    job_id = job.json()["id"]
    assert client.post(f"{API}/training/jobs/{job_id}/start", headers=owner).status_code == 202
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["assigned_worker_id"] == worker["id"]

    # Drain returns queued assigned jobs to the queue, releases reservations,
    # and blocks new work without terminating active jobs.
    drained = client.post(f"{API}/workers/{worker['id']}/drain", headers=owner)
    assert drained.status_code == 200, drained.text
    assert drained.json()["maintenance_mode"] is True
    assert drained.json()["status"] == "draining"
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["assigned_worker_id"] is None
    assert "returned to the queue" in detail["schedule_reason"]
    with session_factory() as db:
        active = list(
            db.scalars(
                select(ResourceReservation).where(
                    ResourceReservation.training_job_id == job_id,
                    ResourceReservation.status == "active",
                )
            )
        )
        assert active == []
    queue = client.get(f"{API}/scheduler/queue", headers=owner).json()
    item = next(row for row in queue["items"] if row["training_job_id"] == job_id)
    assert any(
        "maintenance" in reason.lower() or "drain" in reason.lower()
        for reason in item["rejected_workers"][0]["reasons"]
    )

    # Re-enable clears maintenance; worker becomes online with a fresh heartbeat.
    enabled = client.post(f"{API}/workers/{worker['id']}/enable", headers=owner)
    assert enabled.status_code == 200 and enabled.json()["status"] == "online"
    assert enabled.json()["maintenance_mode"] is False

    # Disable blocks scheduling; enable restores.
    disabled = client.post(f"{API}/workers/{worker['id']}/disable", headers=owner)
    assert disabled.status_code == 200 and disabled.json()["status"] == "disabled"
    assert _heartbeat(client, worker["token"]).json()["status"] == "disabled"
    queue = client.get(f"{API}/scheduler/queue", headers=owner).json()
    item = next(row for row in queue["items"] if row["training_job_id"] == job_id)
    assert any("disabled" in reason.lower() for reason in item["rejected_workers"][0]["reasons"])
    assert client.post(f"{API}/workers/{worker['id']}/enable", headers=owner).json()["status"] == "online"
    scheduled = client.post(f"{API}/scheduler/run", headers=owner)
    assert scheduled.status_code == 200
    reassigned = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert reassigned["assigned_worker_id"] == worker["id"]

    # A drain does not terminate an active job without explicit policy.
    with session_factory() as db:
        claimed = claim_job(db, job_id, worker_id=worker["id"], require_assignment=True)
        assert claimed is not None
    client.post(f"{API}/workers/{worker['id']}/drain", headers=owner)
    with session_factory() as db:
        active_job = db.get(TrainingJob, job_id)
        assert active_job.status == "preparing"
        assert active_job.lease_owner == worker["id"]

    # Remove is refused while a job is active.
    busy_remove = client.delete(f"{API}/workers/{worker['id']}", headers=owner)
    assert busy_remove.status_code == 409
    assert busy_remove.json()["error"]["code"] == "worker_busy"

    # Cancel the job, then remove the worker; event history survives removal.
    assert client.post(f"{API}/training/jobs/{job_id}/cancel", headers=owner).status_code == 200
    # Finalize the claimed job as cancelled in the next safe boundary.
    with session_factory() as db:
        row = db.get(TrainingJob, job_id)
        assert process_claimed_job(db, row, worker_id=worker["id"], fence=int(row.lease_fence)) in (
            "cancelled",
            "lease_lost",
        )

    # Heartbeat expiry marks the worker offline and emits an event.
    client.post(f"{API}/workers/{worker['id']}/enable", headers=owner)
    _heartbeat(client, worker["token"])
    with session_factory() as db:
        row = db.get(Worker, worker["id"])
        row.heartbeat_expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    detail = client.get(f"{API}/workers/{worker['id']}", headers=owner).json()
    assert detail["status"] == "offline" and detail["connection_status"] == "offline"
    assert detail["heartbeat_fresh"] is False
    events = client.get(f"{API}/workers/{worker['id']}/events", headers=owner).json()
    types = {item["event_type"] for item in events["items"]}
    assert {"worker.draining", "worker.enabled", "worker.disabled", "worker.disconnected"} <= types

    # Graceful offline endpoint.
    _heartbeat(client, worker["token"])
    offline = client.post(
        f"{API}/workers/me/offline",
        json={"reason": "maintenance"},
        headers=_auth(worker["token"]),
    )
    assert offline.status_code == 200 and offline.json()["status"] == "offline"

    # Revoke kills credentials and returns queued assignments; remove deletes registry row.
    client.post(f"{API}/workers/{worker['id']}/enable", headers=owner)
    revoked = client.post(f"{API}/workers/{worker['id']}/revoke", headers=owner)
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"
    assert _heartbeat(client, worker["token"]).status_code == 401
    removed = client.delete(f"{API}/workers/{worker['id']}", headers=owner)
    assert removed.status_code == 204
    assert client.get(f"{API}/workers/{worker['id']}", headers=owner).status_code == 404
    with session_factory() as db:
        assert db.get(Worker, worker["id"]) is None
        preserved = list(
            db.scalars(
                select(WorkerEvent).where(WorkerEvent.event_type == "worker.removed")
            )
        )
        assert len(preserved) == 1


def test_worker_fencing_lease_expiry_and_recovery(client, owner, session_factory):
    env = _setup_training_ready(client, owner)
    worker = _setup_worker(client, owner, name="lease-worker")
    job = client.post(f"{API}/training/jobs", json=_payload(env, max_steps=2), headers=owner)
    job_id = job.json()["id"]
    assert client.post(f"{API}/training/jobs/{job_id}/start", headers=owner).status_code == 202
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["assigned_worker_id"] == worker["id"]

    with session_factory() as db:
        claimed = claim_job(db, job_id, worker_id=worker["id"], require_assignment=True)
        assert claimed is not None
        fence = int(claimed.lease_fence)
        assert fence >= 1
        # Progress while holding the fence works.
        assert _guarded_update(
            db, job_id, worker["id"], {"current_step": 1}, fence=fence
        ) == "ok"
        # A stale fence cannot write metrics or state.
        assert _guarded_update(
            db, job_id, worker["id"], {"current_step": 99}, fence=fence - 1
        ) == "lease_lost"
        assert db.get(TrainingJob, job_id).current_step == 1

    # Expire the lease: job becomes interrupted, reservation released, event persisted.
    with session_factory() as db:
        row = db.get(TrainingJob, job_id)
        row.lease_expires_at = utcnow() - timedelta(seconds=10)
        row.heartbeat_at = utcnow() - timedelta(seconds=10)
        db.commit()
        worker_row = db.get(Worker, worker["id"])
        worker_row.heartbeat_expires_at = utcnow() - timedelta(seconds=10)
        db.commit()
    with session_factory() as db:
        assert reconcile_stale_jobs(db) >= 1
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["status"] == "interrupted"
    assert detail["error_code"] == "training_lease_expired"
    assert detail["lease_owner"] is None

    # Stale worker process cannot continue writing after losing ownership.
    with session_factory() as db:
        stale_row = db.get(TrainingJob, job_id)
        assert process_claimed_job(db, stale_row, worker_id=worker["id"], fence=fence) == "lease_lost"
        assert db.scalar(
            select(TrainingJob.status).where(TrainingJob.id == job_id)
        ) == "interrupted"

    events = client.get(
        f"{API}/training/jobs/{job_id}/events",
        params={"after_id": 0, "limit": 100},
        headers=owner,
    ).json()
    event_types = [item["event_type"] for item in events["items"]]
    assert "job.queued" in event_types
    assert "job.lease_expired" in event_types
    assert "job.assigned" in event_types

    # Recovery does not auto-resume without a verified full checkpoint.
    with session_factory() as db:
        interrupted = db.get(TrainingJob, job_id)
        result = WorkerRecoveryManager().recover_job(db, interrupted)
        assert result["recovered"] is False
        assert "checkpoint" in result["reason"].lower()

    # No-weight recovery on a queued job is rejected as still active.
    queued_like = SimpleNamespace(
        status="queued", owner_id="x", max_steps=1, id="none"
    )
    assert WorkerRecoveryManager().recover_job(session_factory(), queued_like)["recovered"] is False

    # Runtime limit policy cap and engine enforcement with final checkpoint.
    policy = WorkerPolicyManager()
    assert policy.effective_runtime_limit_minutes(90) >= 1
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(get_settings(), "worker_max_job_duration_minutes", 5)
    assert WorkerPolicyManager().effective_runtime_limit_minutes(90) == 5
    monkeypatch.undo()


def test_runtime_limit_stops_at_safe_boundary_with_final_checkpoint(
    client, owner, session_factory, monkeypatch
):
    env = _setup_training_ready(client, owner)
    import app.engine.training.engine as engine_module

    real_time = engine_module.time
    calls = {"n": 0}

    def fake_monotonic():
        calls["n"] += 1
        if calls["n"] == 1:
            return 0.0
        if calls["n"] == 2:
            return 1.0
        return 10_000.0

    monkeypatch.setattr(
        engine_module,
        "time",
        SimpleNamespace(
            monotonic=fake_monotonic,
            perf_counter=real_time.perf_counter,
            sleep=real_time.sleep,
        ),
    )
    payload = _payload(
        env,
        max_steps=5,
        max_runtime_minutes=1,
        checkpoint_interval_steps=10,
        eval_interval_steps=10,
        logging_interval_steps=1,
    )
    created = client.post(f"{API}/training/jobs", json=payload, headers=owner)
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    started = client.post(f"{API}/training/jobs/{job_id}/start", headers=owner)
    assert started.status_code == 202, started.text
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["status"] == "completed", detail
    assert detail["current_step"] == 1
    assert detail["result_metadata"]["stop_reason"] == "max_runtime_minutes"
    assert detail["reproducibility"]["stop_reason"] == "max_runtime_minutes"
    checkpoints = client.get(
        f"{API}/training/checkpoints",
        params={"training_job_id": job_id},
        headers=owner,
    ).json()
    assert checkpoints["total"] >= 1
    final = checkpoints["items"][0]
    assert final["step"] == 1 and final["trigger"] == "final"
    assert final["checkpoint_type"] == "full" and final["resumable"] is True
    assert final["verification_status"] == "verified"
    events = client.get(f"{API}/training/jobs/{job_id}/events", headers=owner).json()
    completed_event = next(item for item in events["items"] if item["event_type"] == "job.completed")
    assert completed_event["details"]["stop_reason"] == "max_runtime_minutes"


def test_worker_e2e_disconnect_checkpoint_recovery_reassign_and_continue(
    client, owner, session_factory, monkeypatch
):
    env = _setup_training_ready(client, owner)
    worker_a = _setup_worker(client, owner, name="cpu-worker-a")
    payload = _payload(
        env,
        max_steps=6,
        checkpoint_interval_steps=2,
        eval_interval_steps=2,
        logging_interval_steps=1,
    )
    created = client.post(f"{API}/training/jobs", json=payload, headers=owner)
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    started = client.post(f"{API}/training/jobs/{job_id}/start", headers=owner)
    assert started.status_code == 202, started.text
    detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert detail["assigned_worker_id"] == worker_a["id"]

    # Fail the worker right after the first real durable checkpoint is saved.
    from app.engine.checkpointing.handler import TrainingCheckpointHandler
    from app.engine.training.errors import TrainingLeaseLost

    original_save = TrainingCheckpointHandler.save
    saved = {"count": 0}

    def save_then_disconnect(self, state, *, step, epoch, reason):
        original_save(self, state, step=step, epoch=epoch, reason=reason)
        saved["count"] += 1
        if saved["count"] == 1:
            raise TrainingLeaseLost("Simulated worker disconnect after checkpoint.")

    monkeypatch.setattr(TrainingCheckpointHandler, "save", save_then_disconnect)
    with session_factory() as db:
        claimed = claim_job(db, job_id, worker_id=worker_a["id"], require_assignment=True)
        assert claimed is not None
        outcome = process_claimed_job(
            db, claimed, worker_id=worker_a["id"], fence=int(claimed.lease_fence)
        )
        assert outcome == "lease_lost"
    monkeypatch.setattr(TrainingCheckpointHandler, "save", original_save)

    checkpoints = client.get(
        f"{API}/training/checkpoints",
        params={"training_job_id": job_id},
        headers=owner,
    ).json()
    assert checkpoints["total"] >= 1
    source_cp = checkpoints["items"][0]
    assert source_cp["step"] == 2 and source_cp["checkpoint_type"] == "full"
    assert source_cp["resumable"] is True and source_cp["verification_status"] == "verified"

    # Simulate the worker disconnecting: heartbeat expiry and lease expiry.
    with session_factory() as db:
        job_row = db.get(TrainingJob, job_id)
        job_row.lease_expires_at = utcnow() - timedelta(seconds=10)
        db.commit()
        worker_row = db.get(Worker, worker_a["id"])
        worker_row.heartbeat_expires_at = utcnow() - timedelta(seconds=10)
        db.commit()

    # Second eligible worker is online; recovery uses the verified checkpoint.
    worker_b = _setup_worker(client, owner, name="cpu-worker-b")
    with session_factory() as db:
        recovery = WorkerRecoveryManager().recover_after_lease_loss(
            db, auto_recover=True
        )
    assert recovery["jobs_interrupted"] >= 1
    assert len(recovery["jobs_recovered"]) == 1
    recovered = recovery["jobs_recovered"][0]
    resumed_id = recovered["training_job_id"]
    assert recovered["checkpoint_id"] == source_cp["id"]
    assert resumed_id and resumed_id != job_id

    source = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
    assert source["status"] == "interrupted"
    resumed = client.get(f"{API}/training/jobs/{resumed_id}", headers=owner).json()
    assert resumed["status"] == "queued"
    assert resumed["resumed_from_checkpoint_id"] == source_cp["id"]
    assert resumed["resume_mode"] == "full"
    assert resumed["current_step"] == 2
    assert resumed["dispatch_requested"] is True

    # Worker A is offline; the scheduler reassigns the recovered job to worker B.
    worker_a_detail = client.get(f"{API}/workers/{worker_a['id']}", headers=owner).json()
    assert worker_a_detail["status"] == "offline"
    run = client.post(f"{API}/scheduler/run", headers=owner)
    assert run.status_code == 200, run.text
    resumed_after_schedule = client.get(f"{API}/training/jobs/{resumed_id}", headers=owner).json()
    assert resumed_after_schedule["assigned_worker_id"] == worker_b["id"]

    executor = WorkerExecutor(
        worker_id=worker_b["id"], session_factory=session_factory, supervised=False
    )
    assert executor.run_once() == "completed"

    final = client.get(f"{API}/training/jobs/{resumed_id}", headers=owner).json()
    assert final["status"] == "completed"
    assert final["current_step"] == 6
    assert final["device_used"] == "cpu" and final["precision_used"] == "fp32"
    assert final["tokens_processed"] >= source["tokens_processed"]

    metrics = client.get(
        f"{API}/training/jobs/{resumed_id}/metrics", headers=owner
    ).json()
    train_steps = [item["step"] for item in metrics["items"] if item["kind"] == "train"]
    assert train_steps[0] == 1
    assert 6 in train_steps
    assert len(train_steps) == len(set(train_steps))

    final_checkpoints = client.get(
        f"{API}/training/checkpoints",
        params={"training_job_id": resumed_id},
        headers=owner,
    ).json()
    assert final_checkpoints["total"] >= 1
    assert any(item["step"] == 6 and item["resumable"] for item in final_checkpoints["items"])

    # Resource cleanup: no active reservations for either worker.
    with session_factory() as db:
        active = list(
            db.scalars(
                select(ResourceReservation).where(
                    ResourceReservation.status == "active",
                    ResourceReservation.worker_id.in_([worker_a["id"], worker_b["id"]]),
                )
            )
        )
        assert active == []
    worker_b_detail = client.get(f"{API}/workers/{worker_b['id']}", headers=owner).json()
    assert worker_b_detail["active_reservations"] == []
    assert worker_b_detail["available_resources"]["cpu_cores"] == 4

    # Persistent event history covers the complete lifecycle.
    events = client.get(
        f"{API}/training/jobs/{resumed_id}/events",
        params={"after_id": 0, "limit": 200},
        headers=owner,
    ).json()
    types = [item["event_type"] for item in events["items"]]
    assert "job.assigned" in types
    assert "worker.accepted" in types
    assert "worker.started" in types
    assert "training.progress" in types
    assert "checkpoint.saved" in types
    assert "job.completed" in types
    source_events = client.get(
        f"{API}/training/jobs/{job_id}/events", headers=owner
    ).json()
    source_types = {item["event_type"] for item in source_events["items"]}
    assert "job.lease_expired" in source_types
    assert "job.recovery_failed" not in source_types
    assert "job.resumed" in types


def test_concurrent_claim_scheduler_and_experiment_creation(
    client, owner, session_factory, tmp_path
):
    from app.core.errors import AppError
    from app.schemas.experiment import ExperimentCreate
    from app.services.experiment_service import create_experiment

    env = _setup_training_ready(client, owner)
    worker = _setup_worker(client, owner, name="concurrent-worker")
    with session_factory() as db:
        worker_row = db.get(Worker, worker["id"])
        owner_id = worker_row.owner_id

    # Keep the job queued: disable the worker while dispatching, then re-enable.
    assert client.post(f"{API}/workers/{worker['id']}/disable", headers=owner).status_code == 200
    created = client.post(
        f"{API}/training/jobs", json=_payload(env, max_steps=2), headers=owner
    )
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    assert client.post(f"{API}/training/jobs/{job_id}/start", headers=owner).status_code == 202
    assert client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()["assigned_worker_id"] is None
    assert client.post(f"{API}/workers/{worker['id']}/enable", headers=owner).status_code == 200

    # Copy the populated in-memory SQLite database to a file for real concurrent sessions.
    bind = session_factory.kw["bind"]
    proxy = bind.raw_connection()
    raw = proxy.driver_connection
    db_path = tmp_path / "m6-concurrent.db"
    target = sqlite3.connect(db_path)
    raw.backup(target)
    target.close()
    proxy.close()
    file_engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(file_engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    FileSession = sessionmaker(bind=file_engine, autoflush=False, expire_on_commit=False)
    try:
        # Two concurrent scheduler passes: the conditional assignment must place the
        # job exactly once and create exactly one set of reservations.
        barrier = threading.Barrier(2, timeout=15)

        def scheduler_pass():
            barrier.wait()
            with FileSession() as db:
                return WorkerScheduler().assign_queued_jobs(db, owner_id=owner_id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: scheduler_pass(), range(2)))
        assert sum(results) == 1, results
        with FileSession() as db:
            job_row = db.get(TrainingJob, job_id)
            assert job_row.assigned_worker_id == worker["id"]
            active = list(
                db.scalars(
                    select(ResourceReservation).where(
                        ResourceReservation.training_job_id == job_id,
                        ResourceReservation.status == "active",
                    )
                )
            )
            assert len(active) == 2
            events = event_service.list_events(db, owner_id, training_job_id=job_id, limit=200)
            assigned_events = [e for e in events.items if e.event_type == "job.assigned"]
            assert len(assigned_events) == 1

        # Two concurrent workers race to claim the same assigned job.
        claim_barrier = threading.Barrier(2, timeout=15)

        def claim_one(worker_name):
            claim_barrier.wait()
            with FileSession() as db:
                try:
                    claimed = claim_job(
                        db,
                        job_id,
                        worker_id=worker["id"],
                        require_assignment=True,
                    )
                    return worker_name, claimed is not None
                except Exception as exc:  # SQLite lock errors surface as a lost claim
                    db.rollback()
                    return worker_name, f"error:{type(exc).__name__}"

        with ThreadPoolExecutor(max_workers=2) as pool:
            claim_results = list(pool.map(claim_one, ["w1", "w2"]))
        winners = [name for name, won in claim_results if won is True]
        assert len(winners) == 1, claim_results
        with FileSession() as db:
            job_row = db.get(TrainingJob, job_id)
            assert job_row.status == "preparing"
            assert job_row.lease_owner == worker["id"]

        # Concurrent experiment creation with the same name yields exactly one success.
        exp_barrier = threading.Barrier(2, timeout=15)

        def create_same_experiment(index):
            exp_barrier.wait()
            with FileSession() as db:
                try:
                    result = create_experiment(
                        db,
                        owner_id,
                        owner_id,
                        ExperimentCreate(
                            project_id=env["project"]["id"], name="Concurrent experiment"
                        ),
                    )
                    return ("ok", result.id)
                except AppError as exc:
                    return ("conflict", exc.code)
                except Exception as exc:  # SQLite lock contention
                    db.rollback()
                    return ("error", type(exc).__name__)

        with ThreadPoolExecutor(max_workers=2) as pool:
            exp_results = list(pool.map(create_same_experiment, range(2)))
        assert sum(1 for kind, _ in exp_results if kind == "ok") == 1, exp_results
        assert all(kind in ("ok", "conflict", "error") for kind, _ in exp_results)
    finally:
        file_engine.dispose()
