"""Real evaluation worker: independent from training execution.

Evaluates a stored model version or M5 checkpoint weights on a completed M3
pipeline artifact with real PyTorch forward passes under ``torch.no_grad()``.
Only measured loss, perplexity, token and throughput values are stored.
"""

from __future__ import annotations

import logging
import math
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.utils import utcnow
from app.engine.training.errors import TrainingCancelled, TrainingEngineError, TrainingLeaseLost
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import Dataset, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.experiment import EvaluationRun
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.tokenizer import Tokenizer
from app.schemas.model import ModelConfig
from app.services import audit_service, event_service, tokenizer_service
from app.worker.events import WorkerEventManager
from app.worker.leases import WorkerLeaseManager

logger = logging.getLogger("genesis.evaluation_worker")


def _factory_for_bind(bind=None):
    if bind is None:
        from app.db.session import SessionLocal

        return SessionLocal
    return sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)


def _failure(exc: BaseException) -> tuple[str, str, dict[str, Any] | None]:
    if isinstance(exc, TrainingEngineError):
        return exc.code, exc.message[:300], exc.details
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "outofmemory" in name or "out of memory" in text:
        return (
            "evaluation_out_of_memory",
            "Evaluation ran out of memory. Reduce micro_batch_size or max_sequences.",
            {"exception": type(exc).__name__},
        )
    first = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
    return "evaluation_failed", first[:300], {"exception": type(exc).__name__}


def claim_evaluation(
    db: Session,
    run_id: str | None,
    *,
    worker_id: str,
    owner_id: str | None = None,
) -> EvaluationRun | None:
    claimed = WorkerLeaseManager().claim_evaluation_job(
        db, run_id, worker_id=worker_id, owner_id=owner_id
    )
    if claimed is None:
        return None
    event_service.record(
        db,
        owner_id=claimed.owner_id,
        project_id=claimed.project_id,
        evaluation_run_id=claimed.id,
        job_id=claimed.job_id,
        worker_id=worker_id,
        event_type="worker.accepted",
        summary=f"Worker '{worker_id}' accepted evaluation run {claimed.id}.",
        details={"lease_fence": int(claimed.lease_fence or 0)},
    )
    mirror = db.get(Job, claimed.job_id)
    if mirror is not None:
        mirror.state = "running"
        if mirror.started_at is None:
            mirror.started_at = utcnow()
        event_service.record(
            db,
            owner_id=claimed.owner_id,
            project_id=claimed.project_id,
            evaluation_run_id=claimed.id,
            job_id=claimed.job_id,
            worker_id=worker_id,
            event_type="evaluation.started",
            summary=f"Evaluation run {claimed.id} started on worker '{worker_id}'.",
            details={"split": claimed.split},
        )
    db.commit()
    return claimed


def _finalize_cancelled(db: Session, run_id: str, worker_id: str, fence: int) -> str:
    db.rollback()
    run = db.get(EvaluationRun, run_id)
    if run is None:
        return "missing"
    if run.status == "cancelled":
        return "cancelled"
    if run.lease_owner != worker_id or int(run.lease_fence or 0) != int(fence):
        return "lease_lost"
    now = utcnow()
    result = db.execute(
        update(EvaluationRun)
        .where(
            EvaluationRun.id == run_id,
            EvaluationRun.lease_owner == worker_id,
            EvaluationRun.lease_fence == fence,
            EvaluationRun.status == "running",
        )
        .values(
            status="cancelled",
            cancel_requested=True,
            cancel_requested_at=run.cancel_requested_at or now,
            lease_owner=None,
            lease_expires_at=None,
            finished_at=now,
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        fresh = db.get(EvaluationRun, run_id)
        return "cancelled" if fresh is not None and fresh.status == "cancelled" else "lease_lost"
    mirror = db.get(Job, run.job_id)
    if mirror is not None:
        mirror.state = "cancelled"
        mirror.finished_at = now
    audit_service.record(
        db,
        owner_id=run.owner_id,
        actor_id=run.owner_id,
        action="evaluation.cancelled",
        resource_type="evaluation_run",
        resource_id=run.id,
        summary=f"Cancelled evaluation run {run.id} at the next safe boundary.",
        details={"evaluation_run_id": run.id},
    )
    event_service.record(
        db,
        owner_id=run.owner_id,
        project_id=run.project_id,
        evaluation_run_id=run.id,
        job_id=run.job_id,
        worker_id=worker_id,
        event_type="evaluation.cancelled",
        summary=f"Evaluation run {run.id} cancelled.",
        details={},
    )
    db.commit()
    return "cancelled"


def _finalize(
    db: Session,
    run_id: str,
    worker_id: str,
    fence: int,
    *,
    metrics: dict[str, Any] | None = None,
    result_metadata: dict[str, Any] | None = None,
) -> str:
    db.rollback()
    run = db.get(EvaluationRun, run_id)
    if run is None:
        return "missing"
    if run.lease_owner != worker_id or int(run.lease_fence or 0) != int(fence):
        return "lease_lost"
    if run.cancel_requested:
        return _finalize_cancelled(db, run_id, worker_id, fence)
    now = utcnow()
    result = db.execute(
        update(EvaluationRun)
        .where(
            EvaluationRun.id == run_id,
            EvaluationRun.lease_owner == worker_id,
            EvaluationRun.lease_fence == fence,
            EvaluationRun.status == "running",
            EvaluationRun.cancel_requested.is_(False),
        )
        .values(
            status="completed",
            metrics=metrics,
            result_metadata=result_metadata,
            error_code=None,
            error_message=None,
            error_details=None,
            lease_owner=None,
            lease_expires_at=None,
            finished_at=now,
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        fresh = db.get(EvaluationRun, run_id)
        if fresh is not None and fresh.cancel_requested:
            return _finalize_cancelled(db, run_id, worker_id, fence)
        return "lease_lost"
    mirror = db.get(Job, run.job_id)
    if mirror is not None:
        mirror.state = "completed"
        mirror.result = {
            "evaluation_run_id": run_id,
            "split": run.split,
            "metrics": metrics,
            "stop_reason": (result_metadata or {}).get("stop_reason"),
        }
        mirror.error_code = None
        mirror.error_message = None
        mirror.finished_at = now
    audit_service.record(
        db,
        owner_id=run.owner_id,
        actor_id=run.owner_id,
        action="evaluation.completed",
        resource_type="evaluation_run",
        resource_id=run.id,
        summary=(
            f"Evaluation run {run.id} completed on split {run.split}: "
            f"loss {metrics.get('loss') if metrics else None}, "
            f"sequences {metrics.get('sequences_evaluated') if metrics else 0}."
        ),
        details={"evaluation_run_id": run.id, "metrics": metrics},
    )
    event_service.record(
        db,
        owner_id=run.owner_id,
        project_id=run.project_id,
        evaluation_run_id=run.id,
        job_id=run.job_id,
        worker_id=worker_id,
        event_type="evaluation.completed",
        summary=f"Evaluation run {run.id} completed (loss {metrics.get('loss') if metrics else None}).",
        details={"metrics": metrics, "split": run.split},
    )
    db.commit()
    return "completed"


def _fail(
    db: Session,
    run_id: str,
    worker_id: str,
    fence: int,
    code: str,
    message: str,
    details: dict[str, Any] | None,
) -> str:
    db.rollback()
    run = db.get(EvaluationRun, run_id)
    if run is None:
        return "missing"
    if run.status in ("completed", "failed", "cancelled"):
        return run.status
    if run.lease_owner != worker_id or int(run.lease_fence or 0) != int(fence):
        return "lease_lost"
    if run.cancel_requested:
        return _finalize_cancelled(db, run_id, worker_id, fence)
    now = utcnow()
    result = db.execute(
        update(EvaluationRun)
        .where(
            EvaluationRun.id == run_id,
            EvaluationRun.lease_owner == worker_id,
            EvaluationRun.lease_fence == fence,
            EvaluationRun.status == "running",
        )
        .values(
            status="failed",
            error_code=code[:64],
            error_message=message[:300],
            error_details=details,
            lease_owner=None,
            lease_expires_at=None,
            finished_at=now,
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        return "lease_lost"
    mirror = db.get(Job, run.job_id)
    if mirror is not None:
        mirror.state = "failed"
        mirror.error_code = code[:64]
        mirror.error_message = message[:300]
        mirror.finished_at = now
    audit_service.record(
        db,
        owner_id=run.owner_id,
        actor_id=run.owner_id,
        action="evaluation.failed",
        resource_type="evaluation_run",
        resource_id=run.id,
        summary=f"Evaluation run {run.id} failed: {message[:180]}",
        details={"evaluation_run_id": run.id, "error_code": code[:64]},
    )
    event_service.record(
        db,
        owner_id=run.owner_id,
        project_id=run.project_id,
        evaluation_run_id=run.id,
        job_id=run.job_id,
        worker_id=worker_id,
        event_type="evaluation.failed",
        summary=f"Evaluation run {run.id} failed: {message[:180]}",
        details={"error_code": code[:64]},
    )
    db.commit()
    return "failed"


def process_claimed_evaluation(
    db: Session,
    run: EvaluationRun,
    *,
    worker_id: str,
    fence: int | None = None,
) -> str:
    import torch  # type: ignore

    run_id = run.id
    owner_id = run.owner_id
    fence = int(run.lease_fence or 0) if fence is None else int(fence)
    try:
        db.rollback()
        run = db.get(EvaluationRun, run_id)
        if run is None:
            return "missing"
        if run.lease_owner != worker_id or int(run.lease_fence or 0) != fence:
            return "lease_lost"
        if run.cancel_requested:
            return _finalize_cancelled(db, run_id, worker_id, fence)
        config = dict(run.config or {})
        eval_config = {
            "micro_batch_size": int(config.get("micro_batch_size") or 4),
            "max_sequences": config.get("max_sequences"),
            "max_runtime_minutes": int(config.get("max_runtime_minutes") or 30),
        }
        model = db.scalar(
            select(RegisteredModel).where(
                RegisteredModel.id == run.model_id, RegisteredModel.owner_id == owner_id
            )
        )
        version = db.scalar(
            select(ModelVersion).where(
                ModelVersion.id == run.model_version_id,
                ModelVersion.model_id == run.model_id,
            )
        )
        dataset_version = db.scalar(
            select(DatasetVersion)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                DatasetVersion.id == run.dataset_version_id, Dataset.owner_id == owner_id
            )
        )
        pipeline = db.scalar(
            select(DatasetPipelineRun).where(
                DatasetPipelineRun.id == run.pipeline_run_id,
                DatasetPipelineRun.owner_id == owner_id,
            )
        )
        tokenizer = db.scalar(
            select(Tokenizer).where(
                Tokenizer.id == run.tokenizer_id, Tokenizer.owner_id == owner_id
            )
        )
        if (
            model is None
            or version is None
            or dataset_version is None
            or pipeline is None
            or tokenizer is None
        ):
            raise TrainingEngineError(
                "evaluation_references_missing",
                "A model, dataset, pipeline run, or tokenizer referenced by this evaluation no longer exists.",
            )
        artifact = db.scalar(
            select(Artifact).where(
                Artifact.id == pipeline.artifact_id, Artifact.owner_id == owner_id
            )
        )
        if artifact is None or (pipeline.artifact_sha256 and artifact.sha256 != pipeline.artifact_sha256):
            raise TrainingEngineError(
                "evaluation_dataset_artifact_missing",
                "The pipeline artifact metadata is missing or changed.",
            )
        store = None
        from app.services import artifact_service

        store = artifact_service.get_store()
        try:
            dataset_path = store.path_for(artifact.storage_key)
        except Exception:
            raise TrainingEngineError(
                "evaluation_dataset_artifact_missing",
                "The pipeline artifact storage key is invalid.",
            ) from None
        if not dataset_path.is_file():
            raise TrainingEngineError(
                "evaluation_dataset_artifact_missing",
                "The pipeline artifact file is missing from storage.",
            )
        tokenizer_service.read_verified_tokenizer_artifact(db, owner_id, tokenizer)
        model_config = ModelConfig.model_validate(version.config)
        checkpoint_snapshot = dict(run.checkpoint_snapshot or {})
        checkpoint = None
        model_state = None
        if run.checkpoint_id:
            checkpoint = db.scalar(
                select(Checkpoint).where(
                    Checkpoint.id == run.checkpoint_id, Checkpoint.owner_id == owner_id
                )
            )
            if checkpoint is None:
                raise TrainingEngineError(
                    "evaluation_checkpoint_missing",
                    "The checkpoint selected for this evaluation no longer exists.",
                )
            from app.engine.checkpointing.resume import ResumeManager

            try:
                loaded = ResumeManager().load_checkpoint(
                    db, owner_id, checkpoint, mode="weights_only"
                )
            except TrainingEngineError as exc:
                if exc.code in ("checkpoint_integrity_failed", "checkpoint_artifact_missing"):
                    raise TrainingEngineError(
                        "evaluation_checkpoint_integrity_failed", exc.message
                    ) from None
                raise
            model_state = loaded.model_state

        # Device: evaluation uses CPU FP32 explicitly; CUDA is not silently chosen.
        device = "cpu"
        sequence_length = int(pipeline.sequence_length)
        vocab_size = int(model_config.vocab_size)
        pad_id = 0
        processing_config = (pipeline.processing_config or {}).get("config") or {}
        configured_pad = (
            processing_config.get("pad_token") if isinstance(processing_config, dict) else None
        )
        if configured_pad:
            from app.engine.tokenizers import get_adapter

            tokenizer_data = tokenizer_service.read_verified_tokenizer_artifact(
                db, owner_id, tokenizer
            )
            try:
                encoder = get_adapter(tokenizer.algorithm).open_batch_encoder(tokenizer_data)
                pid = encoder.token_to_id(str(configured_pad))
                if pid is not None:
                    pad_id = int(pid)
            except Exception:
                pass
        db.rollback()

        from app.engine.training.dataset_adapter import DatasetAdapter
        from app.engine.training.model_adapter import ModelAdapter
        from app.engine.training.registries import get_trainer_registry

        dataset = DatasetAdapter(
            Path(dataset_path),
            expected_sha256=artifact.sha256,
            sequence_length=sequence_length,
            strategy="causal_lm",
            vocab_size=vocab_size,
        )
        model_module = None
        started = time.perf_counter()
        try:
            dataset.build_index()
            splits = (
                ["train", "validation", "test"]
                if run.split == "all"
                else [run.split]
            )
            available = [split for split in splits if dataset.split_count(split) > 0]
            if not available:
                raise TrainingEngineError(
                    "evaluation_split_empty",
                    f"The dataset artifact has no sequences in split '{run.split}'.",
                )
            adapter = ModelAdapter(model_config, seed=42, device=device)
            model_module = adapter.build()
            if model_state is not None:
                try:
                    model_module.load_state_dict(model_state, strict=True)
                except Exception:
                    raise TrainingEngineError(
                        "evaluation_checkpoint_incompatible",
                        "Checkpoint weights are not compatible with the model architecture.",
                    ) from None
            model_module.eval()
            trainer = get_trainer_registry().get("causal_lm")
            lease = WorkerLeaseManager()

            def heartbeat() -> None:
                outcome = lease.guarded_evaluation_update(
                    db, run_id=run_id, worker_id=worker_id, fence=fence, values={}
                )
                if outcome == "cancelled":
                    raise TrainingCancelled("Cancellation requested.")
                if outcome != "ok":
                    raise TrainingLeaseLost("The evaluation worker lease was lost.")

            total_loss = 0.0
            total_targets = 0
            total_tokens = 0
            sequences_evaluated = 0
            max_sequences = eval_config["max_sequences"]
            micro_batch_size = max(1, int(eval_config["micro_batch_size"]))
            deadline = started + float(eval_config["max_runtime_minutes"]) * 60.0
            stop_reason = "evaluation_complete"
            split_counts: dict[str, int] = {}
            with torch.no_grad():
                for split in available:
                    split_counts[split] = 0
                    for batch in dataset.iter_batches(
                        split, micro_batch_size, pad_token_id=pad_id
                    ):
                        heartbeat()
                        if max_sequences is not None and sequences_evaluated >= int(max_sequences):
                            stop_reason = "max_sequences_reached"
                            break
                        if time.monotonic() >= deadline:
                            stop_reason = "max_runtime_minutes"
                            break
                        tensors = {
                            key: torch.tensor(value, dtype=torch.long, device=device)
                            for key, value in batch.items()
                            if key in ("input_ids", "attention_mask") and value is not None
                        }
                        loss, target_count = trainer.compute_loss(
                            model_module, tensors, vocab_size=vocab_size
                        )
                        batch_sequences = len(batch.get("sequence_indices") or batch["input_ids"])
                        total_loss += float(loss.detach().item()) * int(target_count)
                        total_targets += int(target_count)
                        total_tokens += int(tensors["attention_mask"].sum().item())
                        sequences_evaluated += batch_sequences
                        split_counts[split] += batch_sequences
                    if stop_reason != "evaluation_complete":
                        break
            if total_targets <= 0:
                raise TrainingEngineError(
                    "evaluation_no_target_tokens",
                    "No target tokens were available for evaluation.",
                )
            elapsed = max(time.perf_counter() - started, 1e-9)
            mean_loss = total_loss / total_targets
            perplexity = math.exp(mean_loss) if mean_loss < 50 else None
            heartbeat()
            metrics = {
                "split": run.split,
                "splits_evaluated": available,
                "sequences_evaluated": sequences_evaluated,
                "sequences_by_split": split_counts,
                "target_tokens": total_targets,
                "tokens_evaluated": total_tokens,
                "loss": round(mean_loss, 6),
                "perplexity": round(perplexity, 6) if perplexity is not None else None,
                "micro_batch_size": micro_batch_size,
                "max_sequences": max_sequences,
                "elapsed_seconds": round(elapsed, 4),
                "sequences_per_second": round(sequences_evaluated / elapsed, 3),
                "device": device,
                "precision": "fp32",
                "torch_version": str(getattr(torch, "__version__", "")),
                "checkpoint_id": checkpoint.id if checkpoint else None,
                "stop_reason": stop_reason,
            }
            result_metadata = {
                "evaluation_run_id": run_id,
                "model_version_id": version.id,
                "checkpoint_used": bool(checkpoint),
                "checkpoint_snapshot": checkpoint_snapshot or None,
                "dataset_artifact_sha256": artifact.sha256,
                "config_hash": run.config_hash,
                "stop_reason": stop_reason,
                "worker_id": worker_id,
                "device": device,
                "note": (
                    "Evaluation runs real forward passes with torch.no_grad() in FP32 on CPU. "
                    "Training loss alone does not prove model quality."
                ),
            }
            return _finalize(
                db,
                run_id,
                worker_id,
                fence,
                metrics=metrics,
                result_metadata=result_metadata,
            )
        finally:
            dataset.close()
            model_module = None
    except TrainingCancelled:
        return _finalize_cancelled(db, run_id, worker_id, fence)
    except TrainingLeaseLost:
        return "lease_lost"
    except Exception as exc:
        code, message, details = _failure(exc)
        logger.warning(
            "evaluation_failed",
            extra={"evaluation_run_id": run_id, "worker_id": worker_id, "error_code": code},
        )
        return _fail(db, run_id, worker_id, fence, code, message, details)


def execute_evaluation_job(
    run_id: str,
    bind=None,
    worker_id: str | None = None,
) -> None:
    """Inline/background entry point for one queued evaluation run."""

    factory = _factory_for_bind(bind)
    db = factory()
    try:
        wid = worker_id or f"eval-inline-{uuid4().hex[:12]}"
        claimed = claim_evaluation(db, run_id, worker_id=wid)
        if claimed is None:
            return
        process_claimed_evaluation(
            db, claimed, worker_id=claimed.lease_owner or wid
        )
    finally:
        db.close()


def run_evaluation_once(
    *,
    session_factory=None,
    worker_id: str | None = None,
    run_id: str | None = None,
    owner_id: str | None = None,
) -> str | None:
    factory = session_factory or _factory_for_bind(None)
    db = factory()
    try:
        wid = worker_id or f"eval-worker-{uuid4().hex[:12]}"
        claimed = claim_evaluation(db, run_id, worker_id=wid, owner_id=owner_id)
        if claimed is None:
            return None
        process_claimed_evaluation(db, claimed, worker_id=claimed.lease_owner or wid)
        return claimed.id
    finally:
        db.close()
