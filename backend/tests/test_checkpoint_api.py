"""M5 Checkpoint Manager API, lifecycle, resume, integrity, and security tests."""

from __future__ import annotations

import copy
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import ArtifactStore
from app.core.utils import utcnow
from app.engine.checkpointing.handler import TrainingCheckpointHandler
from app.engine.checkpointing.manager import CheckpointJobContext, CheckpointManager
from app.engine.checkpointing.resume import ResumeManager
from app.engine.checkpointing.storage import CheckpointStorage
from app.engine.config import TrainingConfig
from app.engine.training.errors import TrainingEngineError, TrainingLeaseLost
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.tokenizer import Tokenizer
from app.models.training import TrainingJob, TrainingMetric
from app.schemas.model import ModelConfig
from app.services import artifact_service
from app.worker.training_worker import (
    _build_checkpoint_context,
    claim_job,
    process_claimed_job,
    run_worker_once,
)
from tests.helpers import API, create_model, create_model_version
from tests.test_checkpointing import (
    _assert_tensor_mapping_equal as _tensor_mapping_equal,
    _optimizer_states_equal,
)
from tests.test_training_api import (
    _login_second_user,
    _make_second_user,
    _payload,
    _setup_training_ready,
)


def _job_context(session_factory, job_id: str) -> CheckpointJobContext:
    with session_factory() as db:
        job = db.get(TrainingJob, job_id)
        model = db.get(RegisteredModel, job.model_id)
        version = db.get(ModelVersion, job.model_version_id)
        dataset_version = db.get(DatasetVersion, job.dataset_version_id)
        pipeline = db.get(DatasetPipelineRun, job.pipeline_run_id)
        tokenizer = db.get(Tokenizer, job.tokenizer_id)
        artifact = db.get(Artifact, pipeline.artifact_id)
        config = TrainingConfig.model_validate(job.training_config)
        model_config = ModelConfig.model_validate(job.model_config)
        return _build_checkpoint_context(
            job=job,
            model=model,
            version=version,
            dataset_version=dataset_version,
            pipeline=pipeline,
            tokenizer=tokenizer,
            artifact=artifact,
            model_config=model_config,
            device="cpu",
            precision=config.precision,
        )


def _durable_handler(session_factory, job_id: str, worker_id: str) -> TrainingCheckpointHandler:
    with session_factory() as db:
        owner_id = db.get(TrainingJob, job_id).owner_id
    return TrainingCheckpointHandler(
        session_factory,
        owner_id=owner_id,
        training_job_id=job_id,
        worker_id=worker_id,
        job_context=_job_context(session_factory, job_id),
    )


def _run_claimed(session_factory, job_id: str, worker_id: str, handler=None) -> str:
    with session_factory() as db:
        claimed = claim_job(db, job_id, worker_id=worker_id)
        assert claimed is not None
        return process_claimed_job(
            db, claimed, worker_id=worker_id, checkpoint_handler=handler
        )


class _CancelAfterDurableSave:
    durable = True

    def __init__(self, inner: TrainingCheckpointHandler, session_factory, job_id: str, step: int = 2):
        self.inner = inner
        self.session_factory = session_factory
        self.job_id = job_id
        self.step = step
        self.triggered = False

    def save(self, state, *, step, epoch, reason):
        self.inner.save(state, step=step, epoch=epoch, reason=reason)
        if step >= self.step and not self.triggered:
            self.triggered = True
            with self.session_factory() as db:
                row = db.get(TrainingJob, self.job_id)
                row.cancel_requested = True
                row.status = "cancelling"
                row.cancel_requested_at = utcnow()
                row.updated_at = utcnow()
                mirror = db.get(Job, row.job_id)
                if mirror is not None:
                    mirror.state = "cancelling"
                db.commit()


class _CrashAfterDurableSave:
    durable = True

    def __init__(self, inner: TrainingCheckpointHandler, step: int = 1):
        self.inner = inner
        self.step = step
        self.triggered = False

    def save(self, state, *, step, epoch, reason):
        self.inner.save(state, step=step, epoch=epoch, reason=reason)
        if step >= self.step and not self.triggered:
            self.triggered = True
            raise TrainingLeaseLost("Simulated worker crash after a durable checkpoint.")


class _RequestManualAfterSave:
    durable = True

    def __init__(
        self,
        inner: TrainingCheckpointHandler,
        session_factory,
        job_id: str,
        checkpoint_type: str = "weights_only",
        step: int = 1,
    ):
        self.inner = inner
        self.session_factory = session_factory
        self.job_id = job_id
        self.checkpoint_type = checkpoint_type
        self.step = step
        self.triggered = False

    def save(self, state, *, step, epoch, reason):
        self.inner.save(state, step=step, epoch=epoch, reason=reason)
        if step >= self.step and not self.triggered:
            self.triggered = True
            with self.session_factory() as db:
                row = db.get(TrainingJob, self.job_id)
                row.checkpoint_requested = True
                row.checkpoint_request_type = self.checkpoint_type
                row.updated_at = utcnow()
                db.commit()


def _create_started_job(client, owner, env, *, worker_id: str, **config_overrides):
    payload = _payload(env, **config_overrides)
    created = client.post(f"{API}/training/jobs", json=payload, headers=owner)
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    started = client.post(f"{API}/training/jobs/{job_id}/start", headers=owner)
    assert started.status_code == 202, started.text
    return job_id, started.json(), payload


def _job_detail(client, owner, job_id: str) -> dict:
    response = client.get(f"{API}/training/jobs/{job_id}", headers=owner)
    assert response.status_code == 200, response.text
    return response.json()


def _list_checkpoints(client, headers, **params) -> dict:
    response = client.get(f"{API}/training/checkpoints", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _audit_actions(client, headers, **params) -> list[str]:
    response = client.get(f"{API}/audit", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return [item["action"] for item in response.json()["items"]]


def _checkpoint_file_path(session_factory, checkpoint_id: str):
    with session_factory() as db:
        cp = db.get(Checkpoint, checkpoint_id)
        artifact = db.get(Artifact, cp.artifact_id)
        store = artifact_service.get_store()
        return store.path_for(artifact.storage_key), cp, artifact


def test_checkpoint_resume_e2e_cpu_stop_restore_continue_exact_continuity(
    client, owner, session_factory, monkeypatch
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(
        client, owner, identifier="cp-e2e", dataset_identifier="cp-e2e-corpus"
    )
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)
    config = dict(
        max_steps=4,
        micro_batch_size=1,
        gradient_accumulation_steps=2,
        sequence_length=env["sequence_length"],
        eval_interval_steps=1000,
        checkpoint_interval_steps=2,
        logging_interval_steps=1,
    )

    # 1. Uninterrupted baseline for exact comparison.
    baseline_id, _, _ = _create_started_job(client, owner, env, worker_id="w-base", **config)
    assert run_worker_once(session_factory=session_factory, worker_id="w-base", job_id=baseline_id) == baseline_id
    baseline = _job_detail(client, owner, baseline_id)
    assert baseline["status"] == "completed" and baseline["current_step"] == 4
    baseline_metrics = client.get(f"{API}/training/jobs/{baseline_id}/metrics", headers=owner).json()["items"]
    baseline_train = [item for item in baseline_metrics if item["kind"] == "train"]
    assert [item["step"] for item in baseline_train] == [1, 2, 3, 4]
    baseline_cps = _list_checkpoints(client, owner, training_job_id=baseline_id)["items"]
    assert [cp["step"] for cp in baseline_cps] == [4, 2]
    baseline_final_cp = baseline_cps[0]
    assert baseline_final_cp["step"] == 4 and baseline_final_cp["is_latest"] is True

    # 2. Start another job and stop it right after the step-2 durable checkpoint.
    stopped_id, _, _ = _create_started_job(client, owner, env, worker_id="w-stop", **config)
    handler = _CancelAfterDurableSave(
        _durable_handler(session_factory, stopped_id, "w-stop"),
        session_factory,
        stopped_id,
        step=2,
    )
    assert _run_claimed(session_factory, stopped_id, "w-stop", handler) == "cancelled"
    stopped = _job_detail(client, owner, stopped_id)
    assert stopped["status"] == "cancelled"
    assert stopped["current_step"] == 2
    assert stopped["finished_at"] is not None and stopped["lease_owner"] is None
    assert stopped["error_code"] is None
    stopped_cps = _list_checkpoints(client, owner, training_job_id=stopped_id)
    assert stopped_cps["total"] == 1
    resume_cp = stopped_cps["items"][0]
    assert resume_cp["step"] == 2 and resume_cp["trigger"] == "interval"
    assert resume_cp["checkpoint_type"] == "full" and resume_cp["resumable"] is True
    assert resume_cp["verification_status"] == "verified" and resume_cp["can_resume"] is True
    checkpoint_id = resume_cp["id"]
    assert handler.inner.saved_count == 1
    assert handler.inner.last_checkpoint_id == checkpoint_id

    # Cancelled job cannot continue or be claimed again; no duplicate execution.
    assert run_worker_once(session_factory=session_factory, worker_id="w-stop2", job_id=stopped_id) is None
    assert _job_detail(client, owner, stopped_id)["status"] == "cancelled"
    assert _list_checkpoints(client, owner, training_job_id=stopped_id)["total"] == 1

    # 3. Explicit full resume creates a NEW queued job at step 2.
    resumed_response = client.post(
        f"{API}/training/checkpoints/{checkpoint_id}/resume",
        json={"mode": "full"},
        headers=owner,
    )
    assert resumed_response.status_code == 202, resumed_response.text
    resumed_job = resumed_response.json()
    resumed_id = resumed_job["id"]
    assert resumed_id != stopped_id
    assert resumed_job["status"] == "queued"
    assert resumed_job["resumed_from_checkpoint_id"] == checkpoint_id
    assert resumed_job["resume_mode"] == "full"
    assert resumed_job["current_step"] == 2
    assert resumed_job["current_epoch"] == resume_cp["epoch"]
    assert resumed_job["tokens_processed"] == resume_cp["tokens_processed"]
    assert resumed_job["dispatch_requested"] is False and resumed_job["can_start"] is True
    checkpoint_in_use = client.get(
        f"{API}/training/checkpoints/{checkpoint_id}", headers=owner
    ).json()
    assert checkpoint_in_use["in_use"] is True
    blocked_delete = client.delete(
        f"{API}/training/checkpoints/{checkpoint_id}?confirm=true", headers=owner
    )
    assert blocked_delete.status_code == 409
    assert blocked_delete.json()["error"]["code"] == "checkpoint_in_use"

    started = client.post(f"{API}/training/jobs/{resumed_id}/start", headers=owner)
    assert started.status_code == 202, started.text
    assert run_worker_once(session_factory=session_factory, worker_id="w-resume", job_id=resumed_id) == resumed_id
    resumed = _job_detail(client, owner, resumed_id)
    assert resumed["status"] == "completed"
    assert resumed["current_step"] == 4
    assert resumed["result_metadata"]["steps"] == 4
    assert resumed["reproducibility"]["resumed"] is True
    assert resumed["reproducibility"]["resume_mode"] == "full"
    assert resumed["reproducibility"]["resumed_from_checkpoint_id"] == checkpoint_id
    assert resumed["reproducibility"]["resumed_from_step"] == 2
    assert resumed["reproducibility"]["durable_checkpoint"] is True

    resumed_metrics = client.get(f"{API}/training/jobs/{resumed_id}/metrics", headers=owner).json()["items"]
    resumed_train = [item for item in resumed_metrics if item["kind"] == "train"]
    assert [item["step"] for item in resumed_train] == [1, 2, 3, 4]
    assert len({item["id"] for item in resumed_metrics}) == len(resumed_metrics)
    assert [item["loss"] for item in resumed_train] == pytest.approx(
        [item["loss"] for item in baseline_train], rel=1e-6, abs=1e-7
    )
    resumed_final = _job_detail(client, owner, resumed_id)
    assert resumed_final["train_loss"] == pytest.approx(baseline["train_loss"], rel=1e-6, abs=1e-7)
    assert resumed_final["tokens_processed"] == baseline["tokens_processed"]
    assert resumed_final["current_epoch"] == baseline["current_epoch"]

    resumed_cps = _list_checkpoints(client, owner, training_job_id=resumed_id)["items"]
    assert [cp["step"] for cp in resumed_cps] == [4]
    resumed_final_cp = resumed_cps[0]
    assert resumed_final_cp["weights_sha256"] == baseline_final_cp["weights_sha256"]

    # Full training-state equivalence: model, optimizer, scheduler, RNG, cursor.
    with session_factory() as db:
        owner_id = db.get(TrainingJob, resumed_id).owner_id
        loaded_baseline = ResumeManager().load_checkpoint(
            db, owner_id, db.get(Checkpoint, baseline_final_cp["id"]), mode="full"
        )
        loaded_resumed = ResumeManager().load_checkpoint(
            db, owner_id, db.get(Checkpoint, resumed_final_cp["id"]), mode="full"
        )
    base_state = loaded_baseline.training_state
    res_state = loaded_resumed.training_state
    assert base_state is not None and res_state is not None
    _tensor_mapping_equal(res_state.model_state, base_state.model_state)
    _optimizer_states_equal(res_state.optimizer_state, base_state.optimizer_state)
    assert res_state.scheduler_state["last_epoch"] == base_state.scheduler_state["last_epoch"]
    assert res_state.scheduler_state["_last_lr"] == base_state.scheduler_state["_last_lr"]
    assert torch.equal(res_state.rng_state["torch"], base_state.rng_state["torch"])
    assert res_state.rng_state["python"] == base_state.rng_state["python"]
    import numpy as np

    assert np.array_equal(res_state.rng_state["numpy"][1], base_state.rng_state["numpy"][1])
    assert res_state.progress["dataset_cursor"] == base_state.progress["dataset_cursor"]
    assert res_state.step == 4
    assert [item["step"] for item in res_state.progress["metrics"]] == [1, 2, 3, 4]
    assert [item["loss"] for item in res_state.progress["metrics"]] == pytest.approx(
        [item["loss"] for item in base_state.progress["metrics"]], rel=1e-6, abs=1e-7
    )
    stopped_checkpoint = client.get(
        f"{API}/training/checkpoints/{checkpoint_id}", headers=owner
    ).json()
    assert stopped_checkpoint["in_use"] is False
    audit = _audit_actions(client, owner, resource_type="checkpoint")
    assert "checkpoint.resumed" in audit


def test_checkpoint_integrity_verification_corruption_missing_member_and_restore(
    client, owner, session_factory, monkeypatch
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(
        client, owner, identifier="cp-integrity", dataset_identifier="cp-integrity-corpus"
    )
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)
    job_id, _, _ = _create_started_job(
        client,
        owner,
        env,
        worker_id="w-int",
        max_steps=2,
        checkpoint_interval_steps=1,
        eval_interval_steps=1000,
    )
    assert run_worker_once(session_factory=session_factory, worker_id="w-int", job_id=job_id) == job_id
    cps = _list_checkpoints(client, owner, training_job_id=job_id)["items"]
    assert [cp["step"] for cp in cps] == [2, 1]
    target = next(cp for cp in cps if cp["step"] == 1)
    checkpoint_id = target["id"]
    artifact_path, cp_row, artifact_row = _checkpoint_file_path(session_factory, checkpoint_id)
    original = artifact_path.read_bytes()
    assert len(original) == artifact_row.size_bytes == cp_row.artifact_size_bytes
    import hashlib

    assert hashlib.sha256(original).hexdigest() == artifact_row.sha256 == cp_row.artifact_sha256

    detail = client.get(f"{API}/training/checkpoints/{checkpoint_id}", headers=owner).json()
    manifest = detail["manifest"]
    assert manifest["format_version"] == "genesis.checkpoint.v1"
    assert manifest["contract_version"] == "genesis.training_state.v1"
    assert set(manifest["files"]) == {"model.safetensors", "state.json", "state_tensors.safetensors"}
    assert all(not name.endswith(".pkl") and "pickle" not in name for name in manifest["files"])
    assert manifest["architecture_config"]["hidden_size"] == 16
    assert manifest["dataset_artifact_sha256"] == env["pipeline_run"]["artifact"]["sha256"]
    assert manifest["tokenizer_artifact_sha256"] == env["tokenizer"]["artifact_sha256"]
    assert detail["can_resume"] is True and detail["can_load_weights"] is True
    assert detail["verification_status"] == "verified"

    verified = client.post(f"{API}/training/checkpoints/{checkpoint_id}/verify", headers=owner)
    assert verified.status_code == 200, verified.text
    assert verified.json()["verification_status"] == "verified"

    # Corrupt bundle bytes: verification fails, resume blocked, status exposed.
    artifact_path.write_bytes(original + b"corrupted-bytes")
    failed = client.post(f"{API}/training/checkpoints/{checkpoint_id}/verify", headers=owner)
    assert failed.status_code == 200, failed.text
    assert failed.json()["verification_status"] == "failed"
    assert failed.json()["verification_error"]
    assert failed.json()["can_resume"] is False and failed.json()["can_load_weights"] is False
    assert any("integrity" in item.lower() for item in failed.json()["resume_blockers"])
    for mode in ("full", "weights_only"):
        blocked = client.post(
            f"{API}/training/checkpoints/{checkpoint_id}/resume",
            json={"mode": mode},
            headers=owner,
        )
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["error"]["code"] == "checkpoint_integrity_failed"
    storage = client.get(f"{API}/training/checkpoints/storage", headers=owner).json()
    assert storage["failed_verification_count"] == 1
    assert "checkpoint.verification_failed" in _audit_actions(client, owner, resource_type="checkpoint")

    # Restore bytes and verify again.
    artifact_path.write_bytes(original)
    restored = client.post(f"{API}/training/checkpoints/{checkpoint_id}/verify", headers=owner)
    assert restored.status_code == 200
    assert restored.json()["verification_status"] == "verified"
    assert restored.json()["can_resume"] is True
    assert "checkpoint.verified" in _audit_actions(client, owner, resource_type="checkpoint")

    # Missing artifact file is detected.
    artifact_path.unlink()
    missing = client.post(f"{API}/training/checkpoints/{checkpoint_id}/verify", headers=owner)
    assert missing.status_code == 200
    assert missing.json()["verification_status"] == "failed"
    assert "missing" in (missing.json()["verification_error"] or "").lower()
    artifact_path.write_bytes(original)
    assert (
        client.post(f"{API}/training/checkpoints/{checkpoint_id}/verify", headers=owner).json()[
            "verification_status"
        ]
        == "verified"
    )

    # Path traversal-shaped identifiers never resolve owner resources.
    for bad_id in ("..", "../etc/passwd", "..%2f..%2fetc", "%2e%2e%2fsecret", "short"):
        assert client.get(f"{API}/training/checkpoints/{bad_id}", headers=owner).status_code == 404
        assert (
            client.post(f"{API}/training/checkpoints/{bad_id}/verify", headers=owner).status_code
            == 404
        )
        assert (
            client.delete(f"{API}/training/checkpoints/{bad_id}?confirm=true", headers=owner).status_code
            == 404
        )


def test_checkpoint_manual_requests_weights_only_pin_delete_and_retention(
    client, owner, session_factory, monkeypatch
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(
        client, owner, identifier="cp-manual", dataset_identifier="cp-manual-corpus"
    )
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)

    # Queued jobs cannot accept manual checkpoint requests.
    queued_id, started_response, payload = _create_started_job(
        client, owner, env, worker_id="w-manual", max_steps=2, checkpoint_interval_steps=100,
        eval_interval_steps=1000,
    )
    assert started_response["dispatch_requested"] is True

    with session_factory() as db:
        claimed = claim_job(db, queued_id, worker_id="w-manual")
        assert claimed is not None
        queued_manual = client.post(
            f"{API}/training/jobs/{queued_id}/checkpoints",
            json={"checkpoint_type": "full"},
            headers=owner,
        )
        # Preparing counts as running/preparing and accepts a manual request.
        assert queued_manual.status_code == 202, queued_manual.text
        assert queued_manual.json()["requested"] is True
        outcome = process_claimed_job(db, db.get(TrainingJob, queued_id), worker_id="w-manual")
        assert outcome == "completed"

    job1 = _job_detail(client, owner, queued_id)
    assert job1["status"] == "completed" and job1["checkpoint_requested"] is False
    assert "checkpoint.requested" in _audit_actions(client, owner, resource_type="training_job")
    cps1 = _list_checkpoints(client, owner, training_job_id=queued_id)["items"]
    by_trigger = {(cp["step"], cp["trigger"], cp["checkpoint_type"]): cp for cp in cps1}
    manual_cp = by_trigger[(1, "manual", "full")]
    final_cp = by_trigger[(2, "final", "full")]
    assert manual_cp["is_latest"] is False and manual_cp["resumable"] is True
    assert final_cp["is_latest"] is True and final_cp["can_resume"] is False
    assert manual_cp["can_resume"] is True
    assert "checkpoint.created" in _audit_actions(client, owner, resource_type="checkpoint")

    not_running = client.post(
        f"{API}/training/jobs/{queued_id}/checkpoints",
        json={"checkpoint_type": "full"},
        headers=owner,
    )
    assert not_running.status_code == 409
    assert not_running.json()["error"]["code"] == "training_not_running"

    # Weights-only manual request at a running boundary; saves model only.
    job2_id, _, _ = _create_started_job(
        client, owner, env, worker_id="w-weights", max_steps=2, checkpoint_interval_steps=1,
        eval_interval_steps=1000,
    )
    wrapper = _RequestManualAfterSave(
        _durable_handler(session_factory, job2_id, "w-weights"),
        session_factory,
        job2_id,
        checkpoint_type="weights_only",
        step=1,
    )
    assert _run_claimed(session_factory, job2_id, "w-weights", wrapper) == "completed"
    job2 = _job_detail(client, owner, job2_id)
    assert job2["status"] == "completed" and job2["checkpoint_requested"] is False
    cps2 = _list_checkpoints(client, owner, training_job_id=job2_id)["items"]
    assert len(cps2) == 3
    weights_cp = next(
        cp for cp in cps2 if cp["checkpoint_type"] == "weights_only" and cp["trigger"] == "manual"
    )
    assert [cp["step"] for cp in cps2 if cp["checkpoint_type"] == "full"] == [2, 1]
    assert weights_cp["step"] == 2
    assert weights_cp["resumable"] is False
    assert weights_cp["can_resume"] is False
    assert weights_cp["can_load_weights"] is True
    assert weights_cp["state_sha256"] is None and weights_cp["state_size_bytes"] is None
    assert weights_cp["weights_sha256"] == next(
        cp for cp in cps2 if cp["checkpoint_type"] == "full" and cp["step"] == 2
    )["weights_sha256"]
    assert any("weights-only" in item.lower() or "cannot resume" in item.lower() for item in weights_cp["resume_blockers"])
    weights_detail = client.get(
        f"{API}/training/checkpoints/{weights_cp['id']}", headers=owner
    ).json()
    assert set(weights_detail["manifest"]["files"]) == {"model.safetensors"}
    assert weights_detail["manifest"]["resumable"] is False
    assert weights_detail["manifest"]["progress"]["restore_supported"] is False
    artifact_path, _, _ = _checkpoint_file_path(session_factory, weights_cp["id"])
    import zipfile

    with zipfile.ZipFile(artifact_path) as archive:
        assert set(archive.namelist()) == {"manifest.json", "model.safetensors"}

    # Weights-only cannot resume full training.
    full_blocked = client.post(
        f"{API}/training/checkpoints/{weights_cp['id']}/resume",
        json={"mode": "full"},
        headers=owner,
    )
    assert full_blocked.status_code == 409, full_blocked.text
    assert full_blocked.json()["error"]["code"] == "checkpoint_resume_incompatible"
    assert "weights-only" in full_blocked.json()["error"]["message"].lower() or "cannot resume" in full_blocked.json()["error"]["message"].lower()

    weights_resume = client.post(
        f"{API}/training/checkpoints/{weights_cp['id']}/resume",
        json={"mode": "weights_only"},
        headers=owner,
    )
    assert weights_resume.status_code == 202, weights_resume.text
    weights_job = weights_resume.json()
    assert weights_job["status"] == "queued"
    assert weights_job["resume_mode"] == "weights_only"
    assert weights_job["resumed_from_checkpoint_id"] == weights_cp["id"]
    assert weights_job["current_step"] == 0 and weights_job["tokens_processed"] == 0
    assert weights_job["dispatch_requested"] is False
    assert (
        client.post(f"{API}/training/jobs/{weights_job['id']}/start", headers=owner).status_code == 202
    )
    assert (
        run_worker_once(
            session_factory=session_factory, worker_id="w-weights-run", job_id=weights_job["id"]
        )
        == weights_job["id"]
    )
    completed_weights = _job_detail(client, owner, weights_job["id"])
    assert completed_weights["status"] == "completed"
    assert completed_weights["current_step"] == 2
    assert completed_weights["reproducibility"]["resume_mode"] == "weights_only"
    assert completed_weights["reproducibility"]["resumed"] is True
    wmetrics = client.get(
        f"{API}/training/jobs/{weights_job['id']}/metrics", headers=owner
    ).json()["items"]
    assert [item["step"] for item in wmetrics if item["kind"] == "train"] == [1, 2]

    # Pin/unpin/delete with confirmation and artifact cleanup.
    pin = client.post(
        f"{API}/training/checkpoints/{weights_cp['id']}/pin",
        json={"pinned": True},
        headers=owner,
    )
    assert pin.status_code == 200, pin.text
    assert pin.json()["pinned"] is True and pin.json()["pinned_at"] is not None
    pinned_delete = client.delete(
        f"{API}/training/checkpoints/{weights_cp['id']}?confirm=true", headers=owner
    )
    assert pinned_delete.status_code == 409
    assert pinned_delete.json()["error"]["code"] == "checkpoint_pinned"
    no_confirm = client.delete(
        f"{API}/training/checkpoints/{weights_cp['id']}", headers=owner
    )
    assert no_confirm.status_code == 400
    assert no_confirm.json()["error"]["code"] == "confirmation_required"
    unpin = client.post(
        f"{API}/training/checkpoints/{weights_cp['id']}/pin",
        json={"pinned": False},
        headers=owner,
    )
    assert unpin.status_code == 200 and unpin.json()["pinned"] is False
    stored_path, _, _ = _checkpoint_file_path(session_factory, weights_cp["id"])
    deleted = client.delete(
        f"{API}/training/checkpoints/{weights_cp['id']}?confirm=true", headers=owner
    )
    assert deleted.status_code == 204, deleted.text
    assert (
        client.get(f"{API}/training/checkpoints/{weights_cp['id']}", headers=owner).status_code == 404
    )
    assert not stored_path.exists()
    storage = client.get(f"{API}/training/checkpoints/storage", headers=owner).json()
    assert storage["by_type"]["weights_only"]["count"] == 0
    actions = _audit_actions(client, owner, resource_type="checkpoint")
    assert "checkpoint.pinned" in actions and "checkpoint.unpinned" in actions
    assert "checkpoint.deleted" in actions

    # Retention: keep_latest=2, no best/manual/pin protections -> older interval
    # checkpoints are pruned, newer verified checkpoints stay.
    monkeypatch.setattr(get_settings(), "checkpoint_keep_latest", 2)
    monkeypatch.setattr(get_settings(), "checkpoint_keep_best", 0)
    monkeypatch.setattr(get_settings(), "checkpoint_keep_manual", False)
    ret_id, _, _ = _create_started_job(
        client, owner, env, worker_id="w-ret", max_steps=5, micro_batch_size=1,
        gradient_accumulation_steps=1, checkpoint_interval_steps=1, eval_interval_steps=1000,
    )
    assert run_worker_once(session_factory=session_factory, worker_id="w-ret", job_id=ret_id) == ret_id
    ret_cps = _list_checkpoints(client, owner, training_job_id=ret_id)["items"]
    assert [cp["step"] for cp in ret_cps] == [5, 4]
    assert all(cp["verification_status"] == "verified" for cp in ret_cps)
    assert "checkpoint.retention_deleted" in _audit_actions(client, owner, resource_type="training_job")


def test_checkpoint_owner_isolation_csrf_validation_and_audit(
    client, owner, session_factory, monkeypatch
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(
        client, owner, identifier="cp-security", dataset_identifier="cp-security-corpus"
    )
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)
    job_id, _, payload = _create_started_job(
        client, owner, env, worker_id="w-sec", max_steps=2, checkpoint_interval_steps=1,
        eval_interval_steps=1000,
    )
    assert run_worker_once(session_factory=session_factory, worker_id="w-sec", job_id=job_id) == job_id
    cp_id = _list_checkpoints(client, owner, training_job_id=job_id, limit=1)["items"][0]["id"]

    _make_second_user(session_factory)
    other_client, other_headers = _login_second_user(client)
    assert _list_checkpoints(other_client, other_headers)["total"] == 0
    other_storage = other_client.get(f"{API}/training/checkpoints/storage", headers=other_headers)
    assert other_storage.status_code == 200 and other_storage.json()["used_bytes"] == 0
    assert other_client.get(f"{API}/training/checkpoints/{cp_id}", headers=other_headers).status_code == 404
    for method, path, body in (
        ("post", f"{API}/training/checkpoints/{cp_id}/verify", None),
        ("post", f"{API}/training/checkpoints/{cp_id}/pin", {"pinned": True}),
        ("delete", f"{API}/training/checkpoints/{cp_id}?confirm=true", None),
        ("post", f"{API}/training/checkpoints/{cp_id}/resume", {"mode": "full"}),
        ("post", f"{API}/training/jobs/{job_id}/checkpoints", {"checkpoint_type": "full"}),
    ):
        kwargs = {"headers": other_headers}
        if body is not None:
            kwargs["json"] = body
        response = getattr(other_client, method)(path, **kwargs)
        assert response.status_code == 404, (path, response.text)

    anonymous = TestClient(client.app)
    assert anonymous.get(f"{API}/training/checkpoints").status_code == 401
    assert anonymous.get(f"{API}/training/checkpoints/storage").status_code == 401
    assert anonymous.get(f"{API}/training/checkpoints/{cp_id}").status_code == 401
    assert anonymous.post(f"{API}/training/checkpoints/{cp_id}/verify").status_code == 401
    assert anonymous.post(f"{API}/training/checkpoints/{cp_id}/pin", json={"pinned": True}).status_code == 401
    assert anonymous.delete(f"{API}/training/checkpoints/{cp_id}?confirm=true").status_code == 401
    assert anonymous.post(f"{API}/training/checkpoints/{cp_id}/resume", json={"mode": "full"}).status_code == 401

    for method, path, body in (
        ("post", f"{API}/training/checkpoints/{cp_id}/verify", None),
        ("post", f"{API}/training/checkpoints/{cp_id}/pin", {"pinned": True}),
        ("delete", f"{API}/training/checkpoints/{cp_id}?confirm=true", None),
        ("post", f"{API}/training/checkpoints/{cp_id}/resume", {"mode": "full"}),
        ("post", f"{API}/training/jobs/{job_id}/checkpoints", {"checkpoint_type": "full"}),
    ):
        kwargs = {}
        if body is not None:
            kwargs["json"] = body
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 403, (path, response.text)
        assert response.json()["error"]["code"] == "csrf_invalid"

    bad_pin = client.post(
        f"{API}/training/checkpoints/{cp_id}/pin",
        json={"pinned": True, "unexpected": 1},
        headers=owner,
    )
    assert bad_pin.status_code == 422
    bad_resume = client.post(
        f"{API}/training/checkpoints/{cp_id}/resume", json={"mode": "bad"}, headers=owner
    )
    assert bad_resume.status_code == 422
    bad_manual = client.post(
        f"{API}/training/jobs/{job_id}/checkpoints",
        json={"checkpoint_type": "everything"},
        headers=owner,
    )
    assert bad_manual.status_code == 422
    assert (
        client.get(f"{API}/training/checkpoints/does-not-exist-123", headers=owner).status_code == 404
    )
    assert client.get(f"{API}/training/checkpoints", params={"limit": 0}, headers=owner).status_code == 422

    # Owner can list filter, pin/unpin, verify; all audit events are visible.
    listed = _list_checkpoints(client, owner, training_job_id=job_id, checkpoint_type="full")
    assert listed["total"] == 2
    assert _list_checkpoints(client, owner, pinned=True)["total"] == 0
    assert client.post(
        f"{API}/training/checkpoints/{cp_id}/pin", json={"pinned": True}, headers=owner
    ).json()["pinned"] is True
    assert _list_checkpoints(client, owner, pinned=True)["total"] == 1
    assert client.post(
        f"{API}/training/checkpoints/{cp_id}/pin", json={"pinned": False}, headers=owner
    ).json()["pinned"] is False
    assert client.post(f"{API}/training/checkpoints/{cp_id}/verify", headers=owner).status_code == 200
    actions = _audit_actions(client, owner, resource_type="checkpoint")
    for action in ("checkpoint.created", "checkpoint.verified", "checkpoint.pinned", "checkpoint.unpinned"):
        assert action in actions
    assert _list_checkpoints(other_client, other_headers)["total"] == 0

    # Cross-owner target model version is rejected for weights-only loads.
    other_project = other_client.post(
        f"{API}/projects",
        json={
            "name": "Other Project",
            "identifier": "other-cp-project",
            "description": "Other owner project.",
            "objective": "pretraining",
        },
        headers=other_headers,
    ).json()
    other_model = create_model(
        other_client, other_headers, other_project["id"], name="Other Model", identifier="other-cp-model"
    )
    other_version = create_model_version(
        other_client, other_headers, other_model["id"], version="v0.1", config=env["model_config"]
    )
    cross_target = client.post(
        f"{API}/training/checkpoints/{cp_id}/resume",
        json={"mode": "weights_only", "model_version_id": other_version["id"]},
        headers=owner,
    )
    assert cross_target.status_code == 404, cross_target.text
    assert cross_target.json()["error"]["code"] == "checkpoint_target_model_missing"


def test_checkpoint_incompatibility_weights_only_target_and_stale_lease_recovery(
    client, owner, session_factory, monkeypatch
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(
        client, owner, identifier="cp-compat", dataset_identifier="cp-compat-corpus"
    )
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)
    job_id, _, _ = _create_started_job(
        client, owner, env, worker_id="w-crash", max_steps=3, checkpoint_interval_steps=1,
        eval_interval_steps=1000,
    )
    crash = _CrashAfterDurableSave(
        _durable_handler(session_factory, job_id, "w-crash"), step=1
    )
    assert _run_claimed(session_factory, job_id, "w-crash", crash) == "lease_lost"
    assert crash.inner.saved_count == 1
    crash_cps = _list_checkpoints(client, owner, training_job_id=job_id)["items"]
    assert [cp["step"] for cp in crash_cps] == [1]
    crash_cp = crash_cps[0]
    assert crash_cp["verification_status"] == "verified"
    still_running = _job_detail(client, owner, job_id)
    assert still_running["status"] == "running"
    assert still_running["lease_owner"] == "w-crash"

    # Expire the lease: stale recovery marks it interrupted and preserves checkpoints.
    with session_factory() as db:
        row = db.get(TrainingJob, job_id)
        row.lease_expires_at = utcnow() - timedelta(seconds=10)
        row.heartbeat_at = utcnow() - timedelta(seconds=10)
        db.commit()
    stale = _job_detail(client, owner, job_id)
    assert stale["status"] == "interrupted"
    assert stale["lease_owner"] is None
    assert "checkpoint" in (stale["error_message"] or "").lower()
    assert _list_checkpoints(client, owner, training_job_id=job_id)["total"] == 1
    assert run_worker_once(session_factory=session_factory, worker_id="w-old", job_id=job_id) is None

    # Interrupted source job can be resumed from its valid full checkpoint.
    resume_cp = client.get(
        f"{API}/training/checkpoints/{crash_cp['id']}", headers=owner
    ).json()
    assert resume_cp["can_resume"] is True
    resumed_resp = client.post(
        f"{API}/training/checkpoints/{crash_cp['id']}/resume",
        json={"mode": "full"},
        headers=owner,
    )
    assert resumed_resp.status_code == 202, resumed_resp.text
    resumed_id = resumed_resp.json()["id"]
    assert resumed_resp.json()["current_step"] == 1
    assert client.post(f"{API}/training/jobs/{resumed_id}/start", headers=owner).status_code == 202
    assert run_worker_once(session_factory=session_factory, worker_id="w-recovered", job_id=resumed_id) == resumed_id
    recovered = _job_detail(client, owner, resumed_id)
    assert recovered["status"] == "completed" and recovered["current_step"] == 3
    rmetrics = client.get(f"{API}/training/jobs/{resumed_id}/metrics", headers=owner).json()["items"]
    assert [item["step"] for item in rmetrics if item["kind"] == "train"] == [1, 2, 3]

    # Incompatible architecture target for weights-only loading.
    bad_config = {
        **env["model_config"],
        "hidden_size": 32,
        "attention_heads": 2,
        "num_kv_heads": None,
        "feed_forward_size": 64,
    }
    other_version = create_model_version(
        client, owner, env["model"]["id"], version="v0.2", config=bad_config
    )
    arch_blocked = client.post(
        f"{API}/training/checkpoints/{crash_cp['id']}/resume",
        json={"mode": "weights_only", "model_version_id": other_version["id"]},
        headers=owner,
    )
    assert arch_blocked.status_code == 409, arch_blocked.text
    assert arch_blocked.json()["error"]["code"] == "checkpoint_resume_incompatible"
    assert "shape" in arch_blocked.json()["error"]["message"].lower() or "architecture" in arch_blocked.json()["error"]["message"].lower()

    # Full resume cannot switch model versions.
    switch_blocked = client.post(
        f"{API}/training/checkpoints/{crash_cp['id']}/resume",
        json={"mode": "full", "model_version_id": other_version["id"]},
        headers=owner,
    )
    assert switch_blocked.status_code == 409, switch_blocked.text
    assert "full resume cannot switch" in switch_blocked.json()["error"]["message"].lower()

    # Same shapes but incompatible tokenizer kind in the target model version.
    tokenizer_config = {
        **env["model_config"],
        "tokenizer": {"kind": "wordpiece", "vocab_size": env["actual_vocab"]},
    }
    tokenizer_version = create_model_version(
        client, owner, env["model"]["id"], version="v0.3", config=tokenizer_config
    )
    tokenizer_blocked = client.post(
        f"{API}/training/checkpoints/{crash_cp['id']}/resume",
        json={"mode": "weights_only", "model_version_id": tokenizer_version["id"]},
        headers=owner,
    )
    assert tokenizer_blocked.status_code == 409, tokenizer_blocked.text
    assert tokenizer_blocked.json()["error"]["code"] == "checkpoint_resume_incompatible"
    assert "tokenizer" in tokenizer_blocked.json()["error"]["message"].lower()


def test_checkpoint_atomic_failed_write_preserves_previous_and_hides_staging(
    client, owner, session_factory, monkeypatch
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(
        client, owner, identifier="cp-atomic", dataset_identifier="cp-atomic-corpus"
    )
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)
    job_id, _, _ = _create_started_job(
        client, owner, env, worker_id="w-atomic", max_steps=1, checkpoint_interval_steps=1,
        eval_interval_steps=1000,
    )
    assert run_worker_once(session_factory=session_factory, worker_id="w-atomic", job_id=job_id) == job_id
    initial = _list_checkpoints(client, owner, training_job_id=job_id)["items"]
    assert len(initial) == 1
    original_cp = initial[0]
    original_path, _, _ = _checkpoint_file_path(session_factory, original_cp["id"])
    original_bytes = original_path.read_bytes()

    with session_factory() as db:
        owner_id = db.get(TrainingJob, job_id).owner_id
        cp = db.get(Checkpoint, original_cp["id"])
        loaded = ResumeManager().load_checkpoint(db, owner_id, cp, mode="full")
        state = copy.deepcopy(loaded.training_state)
    assert state is not None
    state.step = 2
    state.tokens_processed += 2
    state.progress["step"] = 2
    state.progress["tokens_processed"] = state.tokens_processed
    state.progress["metrics"] = []
    context = _job_context(session_factory, job_id)

    storage = CheckpointStorage(get_settings().artifact_root)
    staging_root = storage.staging_root
    assert not staging_root.exists() or list(staging_root.iterdir()) == []

    # Simulate a crash after writing a partial bundle into staging.
    def failing_package(self, staging_dir, bundle_path):
        bundle_path.write_bytes(b"partial-incomplete-checkpoint")
        raise OSError("simulated crash during atomic checkpoint package")

    monkeypatch.setattr(CheckpointStorage, "package_directory", failing_package)
    with session_factory() as db:
        with pytest.raises(OSError):
            CheckpointManager().save_checkpoint(
                db, context=context, state=state, trigger="manual", checkpoint_type="full"
            )
    assert not staging_root.exists() or list(staging_root.iterdir()) == []
    assert _list_checkpoints(client, owner, training_job_id=job_id)["total"] == 1
    assert original_path.read_bytes() == original_bytes
    still_valid = client.post(
        f"{API}/training/checkpoints/{original_cp['id']}/verify", headers=owner
    )
    assert still_valid.status_code == 200
    assert still_valid.json()["verification_status"] == "verified"
    assert _list_checkpoints(client, owner, training_job_id=job_id)["items"][0]["id"] == original_cp["id"]

    # A manually interrupted staging directory is never listed as a checkpoint.
    interrupted_dir = storage.staging_dir("interrupted-12345678")
    (interrupted_dir / "model.safetensors").write_bytes(b"partial")
    assert _list_checkpoints(client, owner, training_job_id=job_id)["total"] == 1
    storage.remove_staging("interrupted-12345678")
    assert not interrupted_dir.exists()

    # After the fault clears, the same save succeeds without overwriting the prior one.
    monkeypatch.undo()
    saved = None
    with session_factory() as db:
        saved = CheckpointManager().save_checkpoint(
            db, context=context, state=state, trigger="manual", checkpoint_type="full"
        )
        saved_id = saved.id
    assert saved_id != original_cp["id"]
    cps = _list_checkpoints(client, owner, training_job_id=job_id)["items"]
    assert {cp["id"] for cp in cps} == {original_cp["id"], saved_id}
    assert original_path.read_bytes() == original_bytes
    assert (
        client.post(f"{API}/training/checkpoints/{original_cp['id']}/verify", headers=owner).json()[
            "verification_status"
        ]
        == "verified"
    )
    assert (
        client.post(f"{API}/training/checkpoints/{saved_id}/verify", headers=owner).json()[
            "verification_status"
        ]
        == "verified"
    )

    # Duplicate creation with the same job/step/type/trigger is rejected; no overwrite.
    with session_factory() as db:
        duplicate = pytest.raises(Exception)
        with duplicate as excinfo:
            CheckpointManager().save_checkpoint(
                db, context=context, state=state, trigger="manual", checkpoint_type="full"
            )
        assert "already exists" in str(excinfo.value) or "concurrently" in str(excinfo.value)
    assert _list_checkpoints(client, owner, training_job_id=job_id)["total"] == 2


def test_checkpoint_concurrent_creation_is_serialized_and_pinned_retention_protects(
    client, owner, session_factory, monkeypatch, tmp_path
):
    torch = pytest.importorskip("torch")
    env = _setup_training_ready(
        client, owner, identifier="cp-concurrent", dataset_identifier="cp-concurrent-corpus"
    )
    monkeypatch.setattr(get_settings(), "training_inline_execution", False)
    job_id, _, _ = _create_started_job(
        client, owner, env, worker_id="w-conc", max_steps=2, checkpoint_interval_steps=1,
        eval_interval_steps=1000,
    )
    assert run_worker_once(session_factory=session_factory, worker_id="w-conc", job_id=job_id) == job_id
    cps = _list_checkpoints(client, owner, training_job_id=job_id)["items"]
    by_step = {cp["step"]: cp for cp in cps}
    pinned_cp = by_step[1]
    deleted_candidate = by_step[2]
    pin = client.post(
        f"{API}/training/checkpoints/{pinned_cp['id']}/pin",
        json={"pinned": True},
        headers=owner,
    )
    assert pin.status_code == 200 and pin.json()["pinned"] is True
    old_artifact_path, _, _ = _checkpoint_file_path(session_factory, deleted_candidate["id"])

    # Copy the populated SQLite database into a file so two real DB sessions can
    # run concurrently with proper unique-constraint contention.
    bind = session_factory.kw["bind"]
    proxy = bind.raw_connection()
    raw = proxy.driver_connection
    db_path = tmp_path / "concurrent.db"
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
    with FileSession() as db:
        source_cp = db.get(Checkpoint, deleted_candidate["id"])
        owner_id = source_cp.owner_id
        loaded = ResumeManager().load_checkpoint(db, owner_id, source_cp, mode="full")
        state = copy.deepcopy(loaded.training_state)
    assert state is not None
    state.step = 9
    state.tokens_processed += 2
    state.progress["step"] = 9
    state.progress["tokens_processed"] = state.tokens_processed
    state.progress["metrics"] = []
    context = _job_context(FileSession, job_id)

    monkeypatch.setattr(get_settings(), "checkpoint_keep_latest", 1)
    monkeypatch.setattr(get_settings(), "checkpoint_keep_best", 0)
    monkeypatch.setattr(get_settings(), "checkpoint_keep_manual", False)

    barrier = threading.Barrier(2, timeout=15)
    real_package = CheckpointStorage.package_directory

    def synchronized_package(self, staging_dir, bundle_path):
        result = real_package(self, staging_dir, bundle_path)
        barrier.wait()
        return result

    monkeypatch.setattr(CheckpointStorage, "package_directory", synchronized_package)
    successes: list[str] = []
    failures: list[BaseException] = []

    def create_one():
        local_state = copy.deepcopy(state)
        try:
            with FileSession() as db:
                saved = CheckpointManager().save_checkpoint(
                    db,
                    context=context,
                    state=local_state,
                    trigger="interval",
                    checkpoint_type="full",
                )
                successes.append(saved.id)
        except BaseException as exc:  # noqa: BLE001 - assertion inspects the recorded error
            failures.append(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(create_one), pool.submit(create_one)]
        for future in futures:
            future.result(timeout=30)
    monkeypatch.undo()
    assert len(successes) == 1, (successes, failures)
    assert len(failures) == 1
    assert isinstance(failures[0], TrainingEngineError), failures
    assert failures[0].code in ("checkpoint_conflict", "checkpoint_already_exists")

    with FileSession() as db:
        rows = list(
            db.scalars(
                select(Checkpoint)
                .where(Checkpoint.training_job_id == job_id)
                .order_by(Checkpoint.step.asc())
            )
        )
        assert [row.step for row in rows] == [1, 9]
        pinned_row = next(row for row in rows if row.step == 1)
        new_row = next(row for row in rows if row.step == 9)
        assert pinned_row.id == pinned_cp["id"] and pinned_row.pinned is True
        assert new_row.id == successes[0] and new_row.is_latest is True
        assert db.get(Checkpoint, deleted_candidate["id"]) is None
        assert CheckpointManager().verify_checkpoint(db, pinned_row)[0] is True
        assert CheckpointManager().verify_checkpoint(db, new_row)[0] is True
    assert not old_artifact_path.exists()
    assert not CheckpointStorage(get_settings().artifact_root).staging_root.exists() or list(
        CheckpointStorage(get_settings().artifact_root).staging_root.iterdir()
    ) == []
    file_engine.dispose()


def test_cuda_checkpoint_rng_and_state_restore_when_available(tmp_path):
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("PyTorch CUDA is not available in this environment; CUDA checkpoint restore untested.")
    from app.engine.checkpointing.serializer import CheckpointSerializer

    torch.cuda.manual_seed_all(1234)
    cuda_states = torch.cuda.get_rng_state_all()
    cuda_tensor = torch.arange(8, device="cuda", dtype=torch.float16)
    payload = {
        "contract_version": "genesis.training_state.v1",
        "job_id": "cuda-job",
        "config_hash": "c" * 64,
        "step": 1,
        "epoch": 1,
        "optimizer_state": {"state": {}, "param_groups": []},
        "scheduler_state": {"last_epoch": 1},
        "rng_state": {
            "torch": torch.get_rng_state(),
            "cuda": cuda_states,
            "python": __import__("random").getstate(),
            "numpy": None,
        },
        "progress": {"dataset_cursor": {"sequence_position": 1}},
    }
    files = CheckpointSerializer.serialize_bundle(
        tmp_path, model_state={"w": cuda_tensor.cpu()}, state_payload=payload
    )
    loaded = CheckpointSerializer.load_state_payload(
        (tmp_path / "state.json").read_bytes(),
        (tmp_path / "state_tensors.safetensors").read_bytes(),
    )
    torch.cuda.manual_seed_all(99)
    torch.cuda.set_rng_state_all(loaded["rng_state"]["cuda"])
    expected = torch.rand(4, device="cuda")
    torch.cuda.set_rng_state_all(cuda_states)
    assert torch.equal(torch.rand(4, device="cuda"), expected)
    del cuda_tensor
    torch.cuda.empty_cache()
    assert "state.json" in files
