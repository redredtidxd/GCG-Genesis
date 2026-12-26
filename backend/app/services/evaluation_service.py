"""Owner-scoped evaluation management and real evaluation job orchestration."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import Dataset, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.experiment import (
    EVALUATION_ACTIVE_STATUSES,
    EvaluationRun,
    Experiment,
)
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.tokenizer import Tokenizer
from app.schemas.experiment import (
    EvaluationCompareResponse,
    EvaluationCompareRow,
    EvaluationCreate,
    EvaluationListResponse,
    EvaluationResponse,
)
from app.schemas.model import ModelConfig
from app.services import artifact_service, audit_service, event_service

MAX_PAGE_SIZE = 100
STALE_EVALUATION_STATUSES = ("running",)
TERMINAL_EVALUATION_STATUSES = ("completed", "failed", "cancelled")


def _config_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def _require_run(db: Session, owner_id: str, run_id: str) -> EvaluationRun:
    run = db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id, EvaluationRun.owner_id == owner_id
        )
    )
    if run is None:
        raise AppError(
            status_code=404, code="evaluation_run_not_found", message="Evaluation run not found."
        )
    return run


def _row_context(db: Session, run: EvaluationRun):
    return db.execute(
        select(
            EvaluationRun,
            RegisteredModel,
            ModelVersion,
            Dataset,
            DatasetVersion,
        )
        .join(RegisteredModel, RegisteredModel.id == EvaluationRun.model_id)
        .join(ModelVersion, ModelVersion.id == EvaluationRun.model_version_id)
        .join(Dataset, Dataset.id == EvaluationRun.dataset_id)
        .join(DatasetVersion, DatasetVersion.id == EvaluationRun.dataset_version_id)
        .where(EvaluationRun.id == run.id)
    ).first()


def _response(db: Session, run: EvaluationRun, row=None) -> EvaluationResponse:
    row = row or _row_context(db, run)
    if row is None:
        model = db.get(RegisteredModel, run.model_id)
        version = db.get(ModelVersion, run.model_version_id)
        dataset = db.get(Dataset, run.dataset_id)
        dataset_version = db.get(DatasetVersion, run.dataset_version_id)
    else:
        run, model, version, dataset, dataset_version = row
    return EvaluationResponse(
        id=run.id,
        project_id=run.project_id,
        experiment_id=run.experiment_id,
        name=run.name,
        model_id=model.id,
        model_name=model.name,
        model_version_id=version.id,
        model_version=version.version,
        checkpoint_id=run.checkpoint_id,
        dataset_id=dataset.id,
        dataset_name=dataset.name,
        dataset_version_id=dataset_version.id,
        dataset_version=dataset_version.version,
        pipeline_run_id=run.pipeline_run_id,
        tokenizer_id=run.tokenizer_id,
        job_id=run.job_id,
        status=run.status,  # type: ignore[arg-type]
        split=run.split,  # type: ignore[arg-type]
        config=dict(run.config or {}),
        config_hash=run.config_hash,
        checkpoint_snapshot=(
            dict(run.checkpoint_snapshot) if run.checkpoint_snapshot else None
        ),
        dataset_snapshot=dict(run.dataset_snapshot or {}),
        metrics=dict(run.metrics) if run.metrics else None,
        result_metadata=dict(run.result_metadata) if run.result_metadata else None,
        error_code=run.error_code,
        error_message=run.error_message,
        error_details=dict(run.error_details) if run.error_details else None,
        lease_owner=run.lease_owner,
        lease_expires_at=run.lease_expires_at,
        heartbeat_at=run.heartbeat_at,
        attempt_count=run.attempt_count,
        cancel_requested=bool(run.cancel_requested),
        can_cancel=run.status in ("queued", "running") and not run.cancel_requested,
        created_at=run.created_at,
        updated_at=run.updated_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def reconcile_stale_evaluations(db: Session) -> int:
    now = utcnow()
    rows = list(
        db.scalars(
            select(EvaluationRun).where(
                EvaluationRun.status.in_(STALE_EVALUATION_STATUSES),
                or_(
                    EvaluationRun.lease_expires_at.is_(None),
                    EvaluationRun.lease_expires_at < now,
                ),
            )
        )
    )
    changed = 0
    for run in rows:
        mirror = db.get(Job, run.job_id)
        previous_worker = run.lease_owner
        if run.cancel_requested:
            run.status = "cancelled"
            run.error_code = None
            run.error_message = None
            run.error_details = None
            event_type = "evaluation.cancelled"
            summary = f"Evaluation run {run.id} cancelled after lease expiry."
        else:
            run.status = "interrupted"
            run.error_code = "evaluation_lease_expired"
            run.error_message = (
                "The evaluation worker lease expired. Create a new evaluation run to retry."
            )
            run.error_details = {"previous_lease_owner": previous_worker}
            event_type = "evaluation.lease_expired"
            summary = f"Evaluation run {run.id} lease expired; marked interrupted."
        run.finished_at = now
        run.lease_owner = None
        run.lease_expires_at = None
        run.updated_at = now
        if mirror is not None:
            mirror.state = run.status
            mirror.error_code = run.error_code
            mirror.error_message = run.error_message
            mirror.finished_at = now if run.status in TERMINAL_EVALUATION_STATUSES else None
        event_service.record(
            db,
            owner_id=run.owner_id,
            project_id=run.project_id,
            evaluation_run_id=run.id,
            job_id=run.job_id,
            worker_id=previous_worker,
            event_type=event_type,
            summary=summary,
            details={"previous_lease_owner": previous_worker, "status": run.status},
        )
        changed += 1
    if changed:
        db.commit()
    return changed


def create_evaluation(
    db: Session, owner_id: str, actor_id: str, payload: EvaluationCreate
) -> tuple[EvaluationResponse, str]:
    project = db.scalar(
        select(Project).where(Project.id == payload.project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    experiment = None
    if payload.experiment_id:
        experiment = db.scalar(
            select(Experiment).where(
                Experiment.id == payload.experiment_id, Experiment.owner_id == owner_id
            )
        )
        if experiment is None:
            raise AppError(
                status_code=404, code="experiment_not_found", message="Experiment not found."
            )
        if experiment.project_id != project.id:
            raise AppError(
                status_code=422,
                code="evaluation_project_mismatch",
                message="The experiment belongs to a different project.",
            )
        if experiment.status != "active":
            raise AppError(
                status_code=409,
                code="experiment_archived",
                message="This experiment is archived. Restore it before adding evaluations.",
            )
    model = db.scalar(
        select(RegisteredModel).where(
            RegisteredModel.id == payload.model_id, RegisteredModel.owner_id == owner_id
        )
    )
    if model is None:
        raise AppError(status_code=404, code="model_not_found", message="Model not found.")
    if model.project_id != project.id:
        raise AppError(
            status_code=422,
            code="evaluation_project_mismatch",
            message="The model belongs to a different project.",
        )
    version = db.scalar(
        select(ModelVersion).where(
            ModelVersion.id == payload.model_version_id, ModelVersion.model_id == model.id
        )
    )
    if version is None:
        raise AppError(
            status_code=404, code="model_version_not_found", message="Model version not found."
        )
    dataset_row = db.execute(
        select(Dataset, DatasetVersion)
        .join(DatasetVersion, DatasetVersion.dataset_id == Dataset.id)
        .where(
            Dataset.owner_id == owner_id,
            DatasetVersion.id == payload.dataset_version_id,
        )
    ).first()
    if dataset_row is None:
        raise AppError(
            status_code=404,
            code="dataset_version_not_found",
            message="Dataset version not found.",
        )
    dataset, dataset_version = dataset_row
    if dataset.project_id != project.id:
        raise AppError(
            status_code=422,
            code="evaluation_project_mismatch",
            message="The dataset version belongs to a different project.",
        )
    pipeline = db.scalar(
        select(DatasetPipelineRun).where(
            DatasetPipelineRun.id == payload.pipeline_run_id,
            DatasetPipelineRun.owner_id == owner_id,
        )
    )
    if pipeline is None:
        raise AppError(
            status_code=404, code="pipeline_run_not_found", message="Pipeline run not found."
        )
    if pipeline.project_id != project.id:
        raise AppError(
            status_code=422,
            code="evaluation_project_mismatch",
            message="The pipeline run belongs to a different project.",
        )
    if pipeline.dataset_version_id != dataset_version.id:
        raise AppError(
            status_code=422,
            code="evaluation_pipeline_mismatch",
            message="The pipeline run was prepared from a different dataset version.",
        )
    if pipeline.status != "completed":
        raise AppError(
            status_code=409,
            code="evaluation_pipeline_not_ready",
            message="Select a completed dataset pipeline run with a stored artifact.",
        )
    artifact = db.scalar(
        select(Artifact).where(
            Artifact.id == pipeline.artifact_id, Artifact.owner_id == owner_id
        )
    )
    if artifact is None or (pipeline.artifact_sha256 and artifact.sha256 != pipeline.artifact_sha256):
        raise AppError(
            status_code=409,
            code="evaluation_dataset_artifact_missing",
            message="The completed pipeline artifact is missing or its metadata changed.",
        )
    try:
        store = artifact_service.get_store()
        artifact_exists = store.path_for(artifact.storage_key).is_file()
    except Exception:
        artifact_exists = False
    if not artifact_exists:
        raise AppError(
            status_code=409,
            code="evaluation_dataset_artifact_missing",
            message="The pipeline artifact file is missing from storage.",
        )
    tokenizer = db.scalar(
        select(Tokenizer).where(
            Tokenizer.id == pipeline.tokenizer_id, Tokenizer.owner_id == owner_id
        )
    )
    if tokenizer is None or tokenizer.status != "ready":
        raise AppError(
            status_code=409,
            code="evaluation_tokenizer_not_ready",
            message="The pipeline tokenizer version is missing or not ready.",
        )
    if version.tokenizer_id is not None and version.tokenizer_id != tokenizer.id:
        raise AppError(
            status_code=422,
            code="evaluation_tokenizer_incompatible",
            message="The model version is linked to a different tokenizer version.",
        )
    model_config = ModelConfig.model_validate(version.config)
    if pipeline.sequence_length > model_config.context_length:
        raise AppError(
            status_code=422,
            code="evaluation_sequence_length_mismatch",
            message="The pipeline sequence length exceeds the model context length.",
        )
    tokenizer_vocab = (
        tokenizer.actual_vocab_size
        if tokenizer.actual_vocab_size is not None
        else tokenizer.vocab_size
    )
    if int(tokenizer_vocab) != int(model_config.vocab_size):
        raise AppError(
            status_code=422,
            code="evaluation_vocab_mismatch",
            message="The pipeline tokenizer vocabulary size does not match the model vocabulary.",
        )
    checkpoint = None
    checkpoint_snapshot = None
    if payload.checkpoint_id:
        checkpoint = db.scalar(
            select(Checkpoint).where(
                Checkpoint.id == payload.checkpoint_id, Checkpoint.owner_id == owner_id
            )
        )
        if checkpoint is None:
            raise AppError(
                status_code=404, code="checkpoint_not_found", message="Checkpoint not found."
            )
        if checkpoint.verification_status == "failed":
            raise AppError(
                status_code=409,
                code="checkpoint_integrity_failed",
                message="This checkpoint failed integrity verification and cannot be evaluated.",
            )
        from app.engine.checkpointing.resume import ResumeManager

        assessment = ResumeManager().assess(
            db,
            owner_id,
            checkpoint,
            mode="weights_only",
            target_model_version_id=version.id,
            include_verification=False,
        )
        if assessment["blockers"]:
            raise AppError(
                status_code=422,
                code="evaluation_checkpoint_incompatible",
                message=" ".join(assessment["blockers"]),
            )
        checkpoint_snapshot = {
            "checkpoint_id": checkpoint.id,
            "training_job_id": checkpoint.training_job_id,
            "checkpoint_type": checkpoint.checkpoint_type,
            "step": checkpoint.step,
            "epoch": checkpoint.epoch,
            "trigger": checkpoint.trigger,
            "manifest_hash": checkpoint.manifest_hash,
            "artifact_sha256": checkpoint.artifact_sha256,
            "verification_status": checkpoint.verification_status,
            "resumed_training_job_id": None,
        }
    config_payload = payload.config.model_dump(mode="json")
    dataset_snapshot = {
        "dataset_id": dataset.id,
        "dataset_version_id": dataset_version.id,
        "source_sha256": dataset_version.sha256,
        "pipeline_run_id": pipeline.id,
        "sequence_length": pipeline.sequence_length,
        "artifact_sha256": artifact.sha256,
        "artifact_size_bytes": artifact.size_bytes,
        "split_stats": dict(pipeline.split_stats or {}),
        "tokenizer_id": tokenizer.id,
        "tokenizer_version": tokenizer.version,
        "tokenizer_algorithm": tokenizer.algorithm,
    }
    model_snapshot = {
        "model_id": model.id,
        "model_version_id": version.id,
        "architecture": model_config.architecture,
        "config": model_config.model_dump(mode="json"),
    }
    hash_value = _config_hash(
        {
            "model_version_id": version.id,
            "checkpoint_id": checkpoint.id if checkpoint else None,
            "pipeline_run_id": pipeline.id,
            "artifact_sha256": artifact.sha256,
            "split": payload.split,
            "config": config_payload,
        }
    )
    now = utcnow()
    run_id = new_id()
    mirror_job_id = new_id()
    name = (payload.name or "").strip() or f"Eval {model.identifier} {version.version}"
    mirror = Job(
        id=mirror_job_id,
        owner_id=owner_id,
        project_id=project.id,
        kind="evaluation.run",
        title=f"Evaluate {model.identifier} {version.version} on {dataset.identifier} {dataset_version.version}"[:160],
        state="queued",
        params={
            "evaluation_run_id": run_id,
            "model_version_id": version.id,
            "checkpoint_id": checkpoint.id if checkpoint else None,
            "pipeline_run_id": pipeline.id,
            "split": payload.split,
            "config_hash": hash_value,
        },
        created_at=now,
    )
    run = EvaluationRun(
        id=run_id,
        owner_id=owner_id,
        project_id=project.id,
        experiment_id=payload.experiment_id,
        name=name[:120],
        model_id=model.id,
        model_version_id=version.id,
        checkpoint_id=checkpoint.id if checkpoint else None,
        dataset_id=dataset.id,
        dataset_version_id=dataset_version.id,
        pipeline_run_id=pipeline.id,
        tokenizer_id=tokenizer.id,
        job_id=mirror_job_id,
        status="queued",
        split=payload.split,
        config={**config_payload, "model_snapshot": model_snapshot},
        config_hash=hash_value,
        dataset_snapshot=dataset_snapshot,
        checkpoint_snapshot=checkpoint_snapshot,
        dispatch_requested=True,
        attempt_count=0,
        lease_fence=0,
        cancel_requested=False,
        created_at=now,
        updated_at=now,
    )
    db.add(mirror)
    db.flush()
    db.add(run)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="evaluation.queued",
        resource_type="evaluation_run",
        resource_id=run_id,
        summary=f"Queued evaluation '{run.name}' on split {payload.split}.",
        details={
            "evaluation_run_id": run_id,
            "job_id": mirror_job_id,
            "model_version_id": version.id,
            "checkpoint_id": checkpoint.id if checkpoint else None,
            "pipeline_run_id": pipeline.id,
            "split": payload.split,
            "config_hash": hash_value,
        },
    )
    event_service.record(
        db,
        owner_id=owner_id,
        project_id=project.id,
        evaluation_run_id=run_id,
        job_id=mirror_job_id,
        event_type="job.queued",
        summary=f"Queued evaluation run {run_id} (split {payload.split}).",
        details={"evaluation_run_id": run_id, "split": payload.split},
    )
    db.commit()
    db.expire_all()
    return _response(db, _require_run(db, owner_id, run_id)), run_id


def list_evaluations(
    db: Session,
    owner_id: str,
    *,
    experiment_id: str | None = None,
    project_id: str | None = None,
    checkpoint_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> EvaluationListResponse:
    reconcile_stale_evaluations(db)
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [EvaluationRun.owner_id == owner_id]
    if experiment_id:
        _require_owned_experiment(db, owner_id, experiment_id)
        conditions.append(EvaluationRun.experiment_id == experiment_id)
    if project_id:
        conditions.append(EvaluationRun.project_id == project_id)
    if checkpoint_id:
        conditions.append(EvaluationRun.checkpoint_id == checkpoint_id)
    total = int(
        db.scalar(select(func.count(EvaluationRun.id)).where(*conditions)) or 0
    )
    rows = db.execute(
        _evaluation_query().where(*conditions).order_by(
            EvaluationRun.created_at.desc(), EvaluationRun.id.desc()
        ).limit(limit).offset(offset)
    ).all()
    return EvaluationListResponse(
        items=[_response(db, item[0], item) for item in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def _evaluation_query():
    return (
        select(
            EvaluationRun,
            RegisteredModel,
            ModelVersion,
            Dataset,
            DatasetVersion,
        )
        .join(RegisteredModel, RegisteredModel.id == EvaluationRun.model_id)
        .join(ModelVersion, ModelVersion.id == EvaluationRun.model_version_id)
        .join(Dataset, Dataset.id == EvaluationRun.dataset_id)
        .join(DatasetVersion, DatasetVersion.id == EvaluationRun.dataset_version_id)
    )


def get_evaluation(db: Session, owner_id: str, run_id: str) -> EvaluationResponse:
    reconcile_stale_evaluations(db)
    run = _require_run(db, owner_id, run_id)
    row = db.execute(_evaluation_query().where(EvaluationRun.id == run.id)).first()
    return _response(db, run, row)


def cancel_evaluation(db: Session, owner_id: str, actor_id: str, run_id: str) -> EvaluationResponse:
    reconcile_stale_evaluations(db)
    run = _require_run(db, owner_id, run_id)
    if run.status in TERMINAL_EVALUATION_STATUSES:
        raise AppError(
            status_code=409,
            code="evaluation_not_cancellable",
            message="This evaluation run is already finished and cannot be cancelled.",
        )
    now = utcnow()
    mirror = db.get(Job, run.job_id)
    if run.status == "queued":
        run.status = "cancelled"
        run.cancel_requested = True
        run.cancel_requested_at = now
        run.finished_at = now
        run.error_code = None
        run.error_message = None
        run.error_details = None
        if mirror is not None:
            mirror.state = "cancelled"
            mirror.finished_at = now
        action = "evaluation.cancelled"
        event_type = "evaluation.cancelled"
        summary = f"Cancelled queued evaluation run {run.id}."
    else:
        # The worker observes cancellation at the next batch boundary.
        run.cancel_requested = True
        run.cancel_requested_at = now
        if mirror is not None:
            mirror.state = "cancelling"
        action = "evaluation.cancel_requested"
        event_type = "evaluation.cancellation_requested"
        summary = f"Requested cancellation of running evaluation run {run.id}."
    run.updated_at = now
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action=action,
        resource_type="evaluation_run",
        resource_id=run.id,
        summary=summary,
        details={"evaluation_run_id": run.id, "status": run.status},
    )
    event_service.record(
        db,
        owner_id=run.owner_id,
        project_id=run.project_id,
        evaluation_run_id=run.id,
        job_id=run.job_id,
        worker_id=run.lease_owner,
        event_type=event_type,
        summary=summary,
        details={"status": run.status},
    )
    db.commit()
    db.expire_all()
    return get_evaluation(db, owner_id, run_id)


def _require_owned_experiment(db: Session, owner_id: str, experiment_id: str) -> Experiment:
    experiment = db.scalar(
        select(Experiment).where(
            Experiment.id == experiment_id, Experiment.owner_id == owner_id
        )
    )
    if experiment is None:
        raise AppError(
            status_code=404, code="experiment_not_found", message="Experiment not found."
        )
    return experiment


def compare_evaluations(
    db: Session, owner_id: str, *, experiment_id: str | None = None
) -> EvaluationCompareResponse:
    reconcile_stale_evaluations(db)
    conditions = [EvaluationRun.owner_id == owner_id]
    if experiment_id:
        _require_owned_experiment(db, owner_id, experiment_id)
        conditions.append(EvaluationRun.experiment_id == experiment_id)
    rows = list(
        db.scalars(
            select(EvaluationRun)
            .where(*conditions)
            .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
            .limit(100)
        )
    )
    metric_keys = ["loss", "perplexity", "target_tokens", "sequences_evaluated"]
    items = []
    for run in rows:
        metrics = dict(run.metrics) if run.metrics else None
        for key in (metrics or {}).keys():
            if key not in metric_keys:
                metric_keys.append(key)
        items.append(
            EvaluationCompareRow(
                evaluation_run_id=run.id,
                name=run.name,
                model_version_id=run.model_version_id,
                checkpoint_id=run.checkpoint_id,
                dataset_version_id=run.dataset_version_id,
                split=run.split,
                status=run.status,
                metrics=metrics,
                created_at=run.created_at,
                finished_at=run.finished_at,
            )
        )
    return EvaluationCompareResponse(items=items, metric_keys=metric_keys)
