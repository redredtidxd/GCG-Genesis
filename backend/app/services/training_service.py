"""Training Center API service: validation, queue, dispatch, cancel, history.

This module never imports PyTorch. Worker-only packages are loaded lazily by
the training worker, so the API starts without GPU/ML dependencies.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.engine.config import TrainingConfig, config_hash as training_config_hash
from app.engine.registry import default_registry
from app.engine.training.checkpoint import CHECKPOINT_CONTRACT_VERSION
from app.engine.training.errors import TrainingEngineError
from app.engine.training.validator import TrainingValidator
from app.models.artifact import Artifact
from app.models.dataset import Dataset, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.experiment import Experiment
from app.models.job import Job
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.tokenizer import Tokenizer
from app.models.training import (
    TRAINING_ACTIVE_STATUSES,
    TRAINING_STATUSES,
    TrainingJob,
    TrainingMetric,
)
from app.schemas.model import ModelConfig
from app.schemas.training import (
    TrainingCapabilitiesResponse,
    TrainingCatalogItem,
    TrainingHardwareDevice,
    TrainingHardwareResponse,
    TrainingJobConfigResponse,
    TrainingJobCreate,
    TrainingJobErrorsResponse,
    TrainingJobListResponse,
    TrainingJobResponse,
    TrainingMetricResponse,
    TrainingMetricsResponse,
    TrainingPrecisionInfo,
    TrainingStrategyInfo,
)
from app.services import artifact_service, audit_service, event_service

MAX_PAGE_SIZE = 100
STALE_ACTIVE_STATUSES = ("preparing", "running", "validating", "cancelling")
VALIDATION_APPS_CODES = {
    "training_architecture_incompatible",
    "training_config_invalid",
    "training_strategy_invalid",
    "training_sequence_length_mismatch",
    "training_tokenizer_incompatible",
    "training_vocab_mismatch",
    "training_train_split_empty",
    "training_precision_unsupported",
}


def _row_query():
    return (
        select(
            TrainingJob,
            RegisteredModel,
            ModelVersion,
            Dataset,
            DatasetVersion,
            Tokenizer,
        )
        .join(RegisteredModel, RegisteredModel.id == TrainingJob.model_id)
        .join(ModelVersion, ModelVersion.id == TrainingJob.model_version_id)
        .join(Dataset, Dataset.id == TrainingJob.dataset_id)
        .join(DatasetVersion, DatasetVersion.id == TrainingJob.dataset_version_id)
        .join(Tokenizer, Tokenizer.id == TrainingJob.tokenizer_id)
    )


def _progress_percent(job: TrainingJob) -> float:
    if job.status == "completed":
        return 100.0
    if job.max_steps > 0:
        return round(min(100.0, max(0.0, job.current_step / job.max_steps * 100.0)), 1)
    return 0.0


def _response(
    job: TrainingJob,
    model: RegisteredModel,
    version: ModelVersion,
    dataset: Dataset,
    dataset_version: DatasetVersion,
    tokenizer: Tokenizer,
) -> TrainingJobResponse:
    model_config = dict(job.model_config or {})
    return TrainingJobResponse(
        id=job.id,
        project_id=job.project_id,
        model_id=model.id,
        model_name=model.name,
        model_identifier=model.identifier,
        model_series=model.series,
        model_version_id=version.id,
        model_version=version.version,
        architecture=str(model_config.get("architecture", "decoder_only_transformer")),
        dataset_id=dataset.id,
        dataset_name=dataset.name,
        dataset_identifier=dataset.identifier,
        dataset_version_id=dataset_version.id,
        dataset_version=dataset_version.version,
        pipeline_run_id=job.pipeline_run_id,
        tokenizer_id=tokenizer.id,
        tokenizer_name=tokenizer.name,
        tokenizer_identifier=tokenizer.identifier,
        tokenizer_version=tokenizer.version,
        tokenizer_algorithm=tokenizer.algorithm,
        job_id=job.job_id,
        status=job.status,
        strategy=job.strategy,
        optimizer=job.optimizer,
        lr_schedule=job.lr_schedule,
        config_hash=job.config_hash,
        sequence_length=job.sequence_length,
        micro_batch_size=job.micro_batch_size,
        gradient_accumulation_steps=job.gradient_accumulation_steps,
        max_steps=job.max_steps,
        max_epochs=job.max_epochs,
        training_config=dict(job.training_config or {}),
        model_configuration=model_config,
        requested_device=job.requested_device,
        assigned_device=job.assigned_device,
        device_used=job.device_used,
        precision=job.precision,
        precision_used=job.precision_used,
        cpu_fallback_used=bool(job.cpu_fallback_used),
        fallback_reason=job.fallback_reason,
        current_epoch=job.current_epoch,
        current_step=job.current_step,
        tokens_processed=job.tokens_processed,
        train_loss=job.train_loss,
        validation_loss=job.validation_loss,
        throughput_tokens_per_second=job.throughput_tokens_per_second,
        progress_percent=_progress_percent(job),
        dataset_summary=dict(job.dataset_summary) if job.dataset_summary else None,
        result_metadata=dict(job.result_metadata) if job.result_metadata else None,
        reproducibility=dict(job.reproducibility) if job.reproducibility else None,
        error_code=job.error_code,
        error_message=job.error_message,
        error_details=dict(job.error_details) if job.error_details else None,
        dispatch_requested=bool(job.dispatch_requested),
        cancel_requested=bool(job.cancel_requested),
        checkpoint_requested=bool(job.checkpoint_requested),
        checkpoint_request_type=job.checkpoint_request_type,
        resumed_from_checkpoint_id=job.resumed_from_checkpoint_id,
        resume_mode=job.resume_mode,
        can_request_checkpoint=job.status in ("preparing", "running", "validating")
        and not job.cancel_requested,
        can_start=job.status == "queued" and not job.dispatch_requested and not job.cancel_requested,
        can_cancel=job.status in ("queued", "preparing", "running", "validating", "interrupted")
        and not job.cancel_requested,
        experiment_id=job.experiment_id,
        priority=job.priority if job.priority in ("low", "normal", "high") else "normal",
        assigned_worker_id=job.assigned_worker_id,
        schedule_reason=job.schedule_reason,
        lease_fence=int(job.lease_fence or 0),
        resource_requirements=(
            dict(job.resource_requirements) if job.resource_requirements else None
        ),
        lease_owner=job.lease_owner,
        lease_expires_at=job.lease_expires_at,
        heartbeat_at=job.heartbeat_at,
        attempt_count=job.attempt_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def _require_row(
    db: Session,
    owner_id: str,
    job_id: str,
    *,
    project_id: str | None = None,
    model_id: str | None = None,
):
    conditions = [
        TrainingJob.id == job_id,
        TrainingJob.owner_id == owner_id,
        RegisteredModel.owner_id == owner_id,
        Dataset.owner_id == owner_id,
        Tokenizer.owner_id == owner_id,
    ]
    if project_id:
        conditions.append(TrainingJob.project_id == project_id)
    if model_id:
        conditions.append(TrainingJob.model_id == model_id)
    row = db.execute(_row_query().where(*conditions)).first()
    if row is None:
        raise AppError(status_code=404, code="training_job_not_found", message="Training job not found.")
    return row


def _require_job(db: Session, owner_id: str, job_id: str) -> TrainingJob:
    job = db.scalar(
        select(TrainingJob).where(TrainingJob.id == job_id, TrainingJob.owner_id == owner_id)
    )
    if job is None:
        raise AppError(status_code=404, code="training_job_not_found", message="Training job not found.")
    return job


def _engine_error(exc: TrainingEngineError, *, status_code: int = 422) -> AppError:
    return AppError(
        status_code=status_code,
        code=exc.code,
        message=exc.message,
        fields=[field_error("config", exc.message)],
    )


def _pipeline_train_sequences(pipeline: DatasetPipelineRun) -> int:
    stats = pipeline.split_stats or {}
    train = stats.get("train") if isinstance(stats, dict) else None
    if isinstance(train, dict) and train.get("sequences") is not None:
        return int(train.get("sequences") or 0)
    return int(pipeline.sequence_count or 0)


def reconcile_stale_jobs(db: Session) -> int:
    """Mark expired worker leases interrupted, or cancelled if cancel was requested."""

    now = utcnow()
    rows = db.scalars(
        select(TrainingJob).where(
            TrainingJob.status.in_(STALE_ACTIVE_STATUSES),
            or_(
                TrainingJob.lease_expires_at.is_(None),
                TrainingJob.lease_expires_at < now,
            ),
        )
    ).all()
    changed = 0
    for job in rows:
        mirrored = db.get(Job, job.job_id)
        previous_worker = job.lease_owner
        if job.cancel_requested:
            job.status = "cancelled"
            job.finished_at = now
            job.error_code = None
            job.error_message = None
            job.error_details = None
            if mirrored is not None:
                mirrored.state = "cancelled"
                mirrored.finished_at = now
                mirrored.error_code = None
                mirrored.error_message = None
            action = "training.cancelled"
            summary = "Cancelled training job after its expired worker lease while cancellation was requested."
            event_type = "job.cancelled"
            event_summary = f"Training job {job.id} cancelled after lease expiry while cancellation was requested."
        else:
            job.status = "interrupted"
            job.error_code = "training_lease_expired"
            job.error_message = (
                "The training worker lease expired. Durable checkpoints saved before interruption "
                "may still be available; inspect them and resume from a verified full checkpoint, "
                "or create a new job."
            )
            job.error_details = {"previous_lease_owner": job.lease_owner}
            if mirrored is not None:
                mirrored.state = "interrupted"
                mirrored.error_code = job.error_code
                mirrored.error_message = job.error_message
                mirrored.finished_at = None
            action = "training.interrupted"
            summary = "Marked training job interrupted after its worker lease expired."
            event_type = "job.lease_expired"
            event_summary = f"Training job {job.id} lease expired; marked interrupted at step {job.current_step}."
        job.lease_owner = None
        job.lease_expires_at = None
        job.checkpoint_requested = False
        job.checkpoint_request_type = None
        job.updated_at = now
        event_service.record(
            db,
            owner_id=job.owner_id,
            project_id=job.project_id,
            training_job_id=job.id,
            job_id=job.job_id,
            worker_id=previous_worker,
            event_type=event_type,
            summary=event_summary,
            details={
                "previous_lease_owner": previous_worker,
                "step": job.current_step,
                "epoch": job.current_epoch,
                "status": job.status,
            },
        )
        audit_service.record(
            db,
            owner_id=job.owner_id,
            actor_id=job.owner_id,
            action=action,
            resource_type="training_job",
            resource_id=job.id,
            summary=summary,
            details={
                "training_job_id": job.id,
                "status": job.status,
                "step": job.current_step,
                "epoch": job.current_epoch,
                "job_id": job.job_id,
            },
        )
        changed += 1
    if changed:
        db.commit()
    return changed


def capabilities(*, include_hardware: bool = True) -> TrainingCapabilitiesResponse:
    from app.engine.training.hardware import detect_hardware
    from app.engine.training.registries import (
        default_optimizer_registry,
        default_scheduler_registry,
        training_strategy_catalog,
    )

    if include_hardware:
        try:
            hardware = detect_hardware().as_dict()
        except Exception:
            hardware = {
                "torch_installed": False,
                "torch_version": None,
                "cuda_available": False,
                "cuda_version": None,
                "cuda_device_count": 0,
                "devices": [],
                "message": "Hardware detection failed while loading the worker runtime.",
                "hostname": "",
            }
        hardware_model: TrainingHardwareResponse | None = TrainingHardwareResponse(
            **{
                **hardware,
                "devices": [TrainingHardwareDevice.model_validate(item) for item in hardware.get("devices", [])],
            }
        )
        torch_installed: bool | None = hardware_model.torch_installed
        cuda_available: bool | None = hardware_model.cuda_available
        hardware_notes: list[str] = [
            "Hardware detected and available devices come from this API process's real PyTorch detection.",
        ]
    else:
        hardware_model = None
        torch_installed = None
        cuda_available = None
        hardware_notes = [
            "Host hardware and runtime details are restricted to administrators. Worker-reported hardware is available from the Workers and Training pages.",
        ]
    return TrainingCapabilitiesResponse(
        strategies=[TrainingStrategyInfo.model_validate(item) for item in training_strategy_catalog()],
        optimizers=[
            TrainingCatalogItem.model_validate(item)
            for item in default_optimizer_registry().catalog()
        ],
        schedulers=[
            TrainingCatalogItem.model_validate(item)
            for item in default_scheduler_registry().catalog()
        ],
        precisions=[
            TrainingPrecisionInfo(
                key="fp32",
                label="FP32",
                requires_cuda=False,
                description="Full float32 training with FP32 weights and activations.",
            ),
            TrainingPrecisionInfo(
                key="bf16",
                label="BF16 mixed precision",
                requires_cuda=False,
                description="FP32 master weights with BF16 autocast. CPU BF16 depends on this PyTorch build.",
            ),
            TrainingPrecisionInfo(
                key="fp16",
                label="FP16 mixed precision",
                requires_cuda=True,
                description="FP32 master weights with FP16 autocast and CUDA gradient scaling. Not supported on CPU.",
            ),
        ],
        hardware=hardware_model,
        torch_installed=torch_installed,
        cuda_available=cuda_available,
        checkpoint_contract_version=CHECKPOINT_CONTRACT_VERSION,
        limits={
            "max_steps": 10_000_000,
            "max_epochs": 1_000_000,
            "micro_batch_size": 4096,
            "gradient_accumulation_steps": 4096,
            "sequence_length": 1_048_576,
            "learning_rate": 1.0,
            "warmup_steps": 10_000_000,
            "max_runtime_minutes": 43_200,
        },
        notes=[
            *hardware_notes,
            "The job record separates assigned device (selected by the worker before start) from device actually used (reported when execution starts).",
            "M5 persists verified checkpoints as safetensors + typed JSON ZIP bundles in the content-addressed artifact store. Full checkpoints include optimizer, scheduler, scaler, RNG, dataset cursor, and training state; weights-only checkpoints contain model weights only and never claim resume support.",
            "Checkpoint saves occur only at safe optimizer-step boundaries. Full resume requires a verified, compatible full checkpoint and creates a new queued job that you must start explicitly.",
            "The current decoder_only_transformer architecture is trainable for U-, D-, custom, and single-transformer N-Series model entries; orchestration N-Series designs need a registered architecture adapter before they can train.",
        ],
    )


def list_jobs(
    db: Session,
    owner_id: str,
    *,
    project_id: str | None = None,
    model_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> TrainingJobListResponse:
    reconcile_stale_jobs(db)
    limit = max(1, min(limit, MAX_PAGE_SIZE))
    offset = max(0, offset)
    conditions = [
        TrainingJob.owner_id == owner_id,
        RegisteredModel.owner_id == owner_id,
        Dataset.owner_id == owner_id,
        Tokenizer.owner_id == owner_id,
    ]
    if project_id:
        conditions.append(TrainingJob.project_id == project_id)
    if model_id:
        conditions.append(TrainingJob.model_id == model_id)
    if status:
        conditions.append(TrainingJob.status == status)
    total = int(
        db.scalar(
            select(func.count(TrainingJob.id))
            .select_from(TrainingJob)
            .join(RegisteredModel, RegisteredModel.id == TrainingJob.model_id)
            .join(Dataset, Dataset.id == TrainingJob.dataset_id)
            .join(Tokenizer, Tokenizer.id == TrainingJob.tokenizer_id)
            .where(*conditions)
        )
        or 0
    )
    rows = db.execute(
        _row_query()
        .where(*conditions)
        .order_by(TrainingJob.created_at.desc(), TrainingJob.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return TrainingJobListResponse(
        items=[_response(*row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_job(db: Session, owner_id: str, job_id: str) -> TrainingJobResponse:
    reconcile_stale_jobs(db)
    return _response(*_require_row(db, owner_id, job_id))


def _validate_request(
    db: Session, owner_id: str, payload: TrainingJobCreate
):
    project = db.scalar(
        select(Project).where(Project.id == payload.project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    model = db.scalar(
        select(RegisteredModel).where(
            RegisteredModel.id == payload.model_id, RegisteredModel.owner_id == owner_id
        )
    )
    if model is None:
        raise AppError(status_code=404, code="model_not_found", message="Model not found.")
    if model.project_id != project.id:
        message = "The model belongs to a different project."
        raise AppError(
            status_code=422,
            code="training_project_mismatch",
            message=message,
            fields=[field_error("model_id", message)],
        )
    if model.status == "archived":
        raise AppError(
            status_code=409,
            code="model_archived",
            message="This model is archived. Restore it before creating a training job.",
        )
    version = db.scalar(
        select(ModelVersion).where(
            ModelVersion.id == payload.model_version_id,
            ModelVersion.model_id == model.id,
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
        message = "The dataset version belongs to a different project."
        raise AppError(
            status_code=422,
            code="training_project_mismatch",
            message=message,
            fields=[field_error("dataset_version_id", message)],
        )
    if dataset.status == "archived":
        raise AppError(
            status_code=409,
            code="dataset_archived",
            message="This dataset is archived. Restore it before creating a training job.",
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
        message = "The pipeline run belongs to a different project."
        raise AppError(
            status_code=422,
            code="training_project_mismatch",
            message=message,
            fields=[field_error("pipeline_run_id", message)],
        )
    if pipeline.dataset_version_id != dataset_version.id:
        message = "The pipeline run was prepared from a different dataset version."
        raise AppError(
            status_code=422,
            code="training_pipeline_mismatch",
            message=message,
            fields=[field_error("pipeline_run_id", message)],
        )
    if pipeline.status != "completed":
        raise AppError(
            status_code=409,
            code="training_pipeline_not_ready",
            message="Select a completed dataset pipeline run with a stored artifact.",
        )
    artifact = db.scalar(
        select(Artifact).where(
            Artifact.id == pipeline.artifact_id,
            Artifact.owner_id == owner_id,
        )
    )
    if artifact is None or (pipeline.artifact_sha256 and artifact.sha256 != pipeline.artifact_sha256):
        raise AppError(
            status_code=409,
            code="training_dataset_artifact_missing",
            message="The completed pipeline artifact is missing or its metadata changed.",
        )
    try:
        store = artifact_service.get_store()
        artifact_path = store.path_for(artifact.storage_key)
        exists = artifact_path.is_file()
    except Exception:
        exists = False
    if not exists:
        raise AppError(
            status_code=409,
            code="training_dataset_artifact_missing",
            message="The pipeline artifact file is missing from storage.",
        )

    tokenizer = db.scalar(
        select(Tokenizer).where(Tokenizer.id == payload.tokenizer_id, Tokenizer.owner_id == owner_id)
    )
    if tokenizer is None:
        raise AppError(status_code=404, code="tokenizer_not_found", message="Tokenizer not found.")
    if tokenizer.project_id != project.id:
        message = "The tokenizer version belongs to a different project."
        raise AppError(
            status_code=422,
            code="training_project_mismatch",
            message=message,
            fields=[field_error("tokenizer_id", message)],
        )
    if tokenizer.status != "ready":
        raise AppError(
            status_code=409,
            code="tokenizer_not_ready",
            message="The tokenizer version is not ready. Choose a ready tokenizer version.",
        )
    if tokenizer.id != pipeline.tokenizer_id:
        message = "The selected tokenizer version must match the tokenizer used by the pipeline artifact."
        raise AppError(
            status_code=422,
            code="training_tokenizer_incompatible",
            message=message,
            fields=[field_error("tokenizer_id", message)],
        )
    if version.tokenizer_id is not None and version.tokenizer_id != tokenizer.id:
        message = "This model version is linked to a different tokenizer version."
        raise AppError(
            status_code=422,
            code="training_tokenizer_incompatible",
            message=message,
            fields=[field_error("tokenizer_id", message)],
        )

    model_config = ModelConfig.model_validate(version.config)
    tokenizer_vocab = (
        tokenizer.actual_vocab_size if tokenizer.actual_vocab_size is not None else tokenizer.vocab_size
    )
    train_sequences = _pipeline_train_sequences(pipeline)
    try:
        TrainingValidator.validate_model_and_config(
            strategy=payload.strategy,
            config=payload.config,
            model_config=model_config,
            model_series=model.series,
            tokenizer_algorithm=tokenizer.algorithm,
            tokenizer_vocab_size=int(tokenizer_vocab),
            artifact_sequence_length=pipeline.sequence_length,
            train_sequence_count=train_sequences,
        )
    except TrainingEngineError as exc:
        raise _engine_error(exc, status_code=422 if exc.code in VALIDATION_APPS_CODES else 409) from None
    return (
        project,
        model,
        version,
        model_config,
        dataset,
        dataset_version,
        pipeline,
        artifact,
        tokenizer,
    )


def create_job(
    db: Session,
    owner_id: str,
    actor_id: str,
    payload: TrainingJobCreate,
) -> tuple[TrainingJobResponse, str]:
    (
        _project,
        model,
        version,
        model_config,
        dataset,
        dataset_version,
        pipeline,
        artifact,
        tokenizer,
    ) = _validate_request(db, owner_id, payload)

    experiment = None
    if payload.experiment_id:
        experiment = db.scalar(
            select(Experiment).where(
                Experiment.id == payload.experiment_id,
                Experiment.owner_id == owner_id,
            )
        )
        if experiment is None:
            raise AppError(
                status_code=404,
                code="experiment_not_found",
                message="Experiment not found.",
            )
        if experiment.project_id != _project.id:
            raise AppError(
                status_code=422,
                code="training_project_mismatch",
                message="The experiment belongs to a different project.",
                fields=[field_error("experiment_id", "Choose an experiment in the same project.")],
            )
        if experiment.status != "active":
            raise AppError(
                status_code=409,
                code="experiment_archived",
                message="This experiment is archived. Restore it before adding training runs.",
            )
    config = payload.config
    training_payload = config.model_dump(mode="json")
    model_payload = model_config.model_dump(mode="json")
    hash_value = training_config_hash(config, model_config)
    from app.worker.scheduler import compute_resource_requirements

    requirements = compute_resource_requirements(config, model_config)
    trainer_spec = default_registry.get(model_config.architecture)
    from app.engine.training.registries import get_trainer_registry

    trainer = get_trainer_registry().get(payload.strategy)
    model_snapshot = {
        "model_id": model.id,
        "name": model.name,
        "identifier": model.identifier,
        "series": model.series,
        "model_version_id": version.id,
        "version": version.version,
        "architecture": model_config.architecture,
        "param_count": version.param_count,
        "param_breakdown": dict(version.param_breakdown or {}),
        "linked_tokenizer_id": version.tokenizer_id,
        "trainable": bool(trainer_spec.metadata.get("trainable", False)),
        "supported_strategies": list(trainer_spec.metadata.get("supported_strategies", [])),
        "family_scope_note": (
            "Training compatibility is validated against the registered architecture spec. "
            "N-Series entries are only trainable through this engine when their architecture "
            "adapter explicitly supports conventional training."
        ),
    }
    dataset_snapshot = {
        "dataset": {
            "dataset_id": dataset.id,
            "name": dataset.name,
            "identifier": dataset.identifier,
            "dataset_version_id": dataset_version.id,
            "version": dataset_version.version,
            "source_sha256": dataset_version.sha256,
            "record_count": dataset_version.record_count,
        },
        "pipeline_run": {
            "pipeline_run_id": pipeline.id,
            "status": pipeline.status,
            "config_hash": pipeline.config_hash,
            "sequence_length": pipeline.sequence_length,
            "sequence_count": pipeline.sequence_count,
            "total_tokens": pipeline.total_tokens,
            "total_padded_tokens": pipeline.total_padded_tokens,
            "split_stats": dict(pipeline.split_stats or {}),
        },
        "artifact": {
            "artifact_id": artifact.id,
            "format": pipeline.artifact_format,
            "filename": pipeline.artifact_filename or artifact.filename,
            "sha256": artifact.sha256,
            "size_bytes": artifact.size_bytes,
            "media_type": artifact.media_type,
        },
        "tokenizer": {
            "tokenizer_id": tokenizer.id,
            "name": tokenizer.name,
            "identifier": tokenizer.identifier,
            "version": tokenizer.version,
            "algorithm": tokenizer.algorithm,
            "vocab_size": tokenizer.vocab_size,
            "actual_vocab_size": tokenizer.actual_vocab_size,
            "artifact_sha256": tokenizer.artifact_sha256,
        },
    }
    strategy_snapshot = {
        "key": trainer.key,
        "display_name": trainer.display_name,
        "description": trainer.description,
        "training_type": trainer.training_type,
        "label_policy": (
            {
                "shift": "next_token",
                "ignore_index": -100,
                "prompt_tokens": "excluded_from_loss",
                "requires_labels_or_prompt_length": True,
                "completion_only": bool(config.sft_completion_only),
            }
            if payload.strategy == "sft"
            else {
                "shift": "next_token",
                "ignore_index": -100,
                "attention_mask_zero_positions": "excluded_from_loss",
            }
        ),
    }
    reproducibility = {
        "config_format": "genesis.training.v1",
        "config_hash": hash_value,
        "seed": config.seed,
        "deterministic_algorithms_requested": True,
        "dataset_artifact_sha256": artifact.sha256,
        "pipeline_config_hash": pipeline.config_hash,
        "tokenizer_artifact_sha256": tokenizer.artifact_sha256,
        "model_config": model_payload,
        "model_version_id": version.id,
    }

    existing_active = db.scalar(
        select(TrainingJob.id).where(
            TrainingJob.model_version_id == version.id,
            TrainingJob.pipeline_run_id == pipeline.id,
            TrainingJob.strategy == payload.strategy,
            TrainingJob.config_hash == hash_value,
            TrainingJob.status.in_(TRAINING_ACTIVE_STATUSES),
        )
    )
    if existing_active is not None:
        raise AppError(
            status_code=409,
            code="training_job_exists",
            message="An active training job already uses this model version, pipeline artifact, strategy, and configuration.",
            fields=[
                field_error(
                    "config",
                    "Wait for the active job to finish, or cancel it before creating the same job again.",
                )
            ],
        )

    now = utcnow()
    job_id = new_id()
    mirror_job_id = new_id()
    mirror = Job(
        id=mirror_job_id,
        owner_id=owner_id,
        project_id=dataset.project_id,
        kind="training.run",
        title=f"Train {model.identifier} {version.version} on {dataset.identifier} {dataset_version.version}"[:160],
        state="queued",
        params={
            "training_job_id": job_id,
            "model_id": model.id,
            "model_version_id": version.id,
            "dataset_version_id": dataset_version.id,
            "pipeline_run_id": pipeline.id,
            "tokenizer_id": tokenizer.id,
            "strategy": payload.strategy,
            "config_hash": hash_value,
            "requested_device": config.device,
            "precision": config.precision,
            "experiment_id": payload.experiment_id,
            "priority": payload.priority,
        },
        created_at=now,
    )
    row = TrainingJob(
        id=job_id,
        owner_id=owner_id,
        project_id=dataset.project_id,
        model_id=model.id,
        model_version_id=version.id,
        dataset_id=dataset.id,
        dataset_version_id=dataset_version.id,
        pipeline_run_id=pipeline.id,
        tokenizer_id=tokenizer.id,
        job_id=mirror_job_id,
        status="queued",
        strategy=payload.strategy,
        optimizer=config.optimizer,
        lr_schedule=config.lr_schedule,
        config_hash=hash_value,
        training_config=training_payload,
        model_config=model_payload,
        model_snapshot=model_snapshot,
        dataset_snapshot=dataset_snapshot,
        strategy_snapshot=strategy_snapshot,
        sequence_length=config.sequence_length,
        micro_batch_size=config.micro_batch_size,
        gradient_accumulation_steps=config.gradient_accumulation_steps,
        max_steps=config.max_steps,
        max_epochs=config.max_epochs,
        requested_device=config.device,
        precision=config.precision,
        cpu_fallback_used=False,
        current_epoch=0,
        current_step=0,
        tokens_processed=0,
        reproducibility=reproducibility,
        dispatch_requested=False,
        attempt_count=0,
        cancel_requested=False,
        experiment_id=payload.experiment_id,
        priority=payload.priority,
        resource_requirements=requirements,
        created_at=now,
        updated_at=now,
    )
    db.add(mirror)
    db.flush()
    db.add(row)
    db.flush()
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="training.queued",
        resource_type="training_job",
        resource_id=job_id,
        summary=(
            f"Queued {payload.strategy} training for {model.identifier} {version.version} "
            f"on {dataset.identifier} {dataset_version.version}."
        ),
        details={
            "training_job_id": job_id,
            "job_id": mirror_job_id,
            "project_id": dataset.project_id,
            "model_version_id": version.id,
            "dataset_version_id": dataset_version.id,
            "pipeline_run_id": pipeline.id,
            "tokenizer_id": tokenizer.id,
            "strategy": payload.strategy,
            "config_hash": hash_value,
            "max_steps": config.max_steps,
            "max_epochs": config.max_epochs,
            "micro_batch_size": config.micro_batch_size,
            "gradient_accumulation_steps": config.gradient_accumulation_steps,
            "requested_device": config.device,
            "precision": config.precision,
            "experiment_id": payload.experiment_id,
            "priority": payload.priority,
            "resource_requirements": requirements,
        },
    )
    event_service.record(
        db,
        owner_id=owner_id,
        project_id=dataset.project_id,
        training_job_id=job_id,
        job_id=mirror_job_id,
        event_type="job.queued",
        summary=f"Queued training job {job_id} (priority {payload.priority}).",
        details={
            "strategy": payload.strategy,
            "config_hash": hash_value,
            "priority": payload.priority,
            "experiment_id": payload.experiment_id,
            "resource_requirements": requirements,
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            status_code=409,
            code="training_job_exists",
            message="A conflicting training job was created concurrently. Refresh and try again.",
        ) from None
    db.expire_all()
    return _response(*_require_row(db, owner_id, job_id)), job_id


def start_job(
    db: Session, owner_id: str, actor_id: str, job_id: str
) -> tuple[TrainingJobResponse, str]:
    reconcile_stale_jobs(db)
    job = _require_job(db, owner_id, job_id)
    if job.status != "queued" or job.cancel_requested:
        raise AppError(
            status_code=409,
            code="training_not_startable",
            message="Only queued, non-cancelled training jobs can be started.",
        )
    if job.dispatch_requested:
        raise AppError(
            status_code=409,
            code="training_already_dispatched",
            message="This training job was already dispatched to a worker.",
        )
    now = utcnow()
    job.dispatch_requested = True
    job.updated_at = now
    mirror = db.get(Job, job.job_id)
    if mirror is not None:
        mirror.state = "queued"
        mirror.error_code = None
        mirror.error_message = None
        mirror.finished_at = None
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="training.dispatched",
        resource_type="training_job",
        resource_id=job.id,
        summary=f"Dispatched queued training job {job.id} to a worker.",
        details={
            "training_job_id": job.id,
            "job_id": job.job_id,
            "strategy": job.strategy,
            "requested_device": job.requested_device,
            "precision": job.precision,
            "priority": job.priority,
        },
    )
    event_service.record(
        db,
        owner_id=owner_id,
        project_id=job.project_id,
        training_job_id=job.id,
        job_id=job.job_id,
        event_type="job.dispatched",
        summary=f"Training job {job.id} dispatched for scheduling (priority {job.priority}).",
        details={"strategy": job.strategy, "priority": job.priority},
    )
    db.commit()
    db.expire_all()
    from app.worker.scheduler import WorkerScheduler

    job = _require_job(db, owner_id, job_id)
    WorkerScheduler().try_assign_job(db, job, commit=True)
    db.expire_all()
    return _response(*_require_row(db, owner_id, job_id)), job_id


def cancel_job(db: Session, owner_id: str, actor_id: str, job_id: str) -> TrainingJobResponse:
    reconcile_stale_jobs(db)
    row = _require_row(db, owner_id, job_id)
    job = row[0]
    now = utcnow()
    if job.status in ("completed", "failed", "cancelled"):
        raise AppError(
            status_code=409,
            code="training_not_cancellable",
            message="This training job is already finished and cannot be cancelled.",
        )
    if job.status == "cancelling":
        return _response(*row)
    mirror = db.get(Job, job.job_id)
    if job.status in ("queued", "interrupted"):
        previous = job.status
        job.status = "cancelled"
        job.cancel_requested = True
        job.cancel_requested_at = job.cancel_requested_at or now
        job.finished_at = now
        job.lease_owner = None
        job.lease_expires_at = None
        job.checkpoint_requested = False
        job.checkpoint_request_type = None
        job.error_code = None
        job.error_message = None
        job.error_details = None
        job.updated_at = now
        if mirror is not None:
            mirror.state = "cancelled"
            mirror.error_code = None
            mirror.error_message = None
            mirror.finished_at = now
        audit_service.record(
            db,
            owner_id=owner_id,
            actor_id=actor_id,
            action="training.cancelled",
            resource_type="training_job",
            resource_id=job.id,
            summary=f"Cancelled training job {job.id} from status {previous}.",
            details={
                "training_job_id": job.id,
                "job_id": job.job_id,
                "previous_status": previous,
                "step": job.current_step,
            },
        )
        event_service.record(
            db,
            owner_id=owner_id,
            project_id=job.project_id,
            training_job_id=job.id,
            job_id=job.job_id,
            event_type="job.cancellation_requested" if previous != "interrupted" else "job.cancelled",
            summary=f"Cancelled training job {job.id} from status {previous}.",
            details={"previous_status": previous, "step": job.current_step},
        )
        db.flush()
        from app.worker.scheduler import WorkerScheduler

        WorkerScheduler().release_job_reservations(db, job.id, "job_cancelled", commit=False)
        db.commit()
        db.expire_all()
        return _response(*_require_row(db, owner_id, job_id))

    job.status = "cancelling"
    job.cancel_requested = True
    job.cancel_requested_at = now
    job.checkpoint_requested = False
    job.checkpoint_request_type = None
    job.updated_at = now
    if mirror is not None:
        mirror.state = "cancelling"
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="training.cancel_requested",
        resource_type="training_job",
        resource_id=job.id,
        summary=f"Requested cancellation of running training job {job.id}.",
        details={
            "training_job_id": job.id,
            "job_id": job.job_id,
            "step": job.current_step,
            "epoch": job.current_epoch,
        },
    )
    event_service.record(
        db,
        owner_id=owner_id,
        project_id=job.project_id,
        training_job_id=job.id,
        job_id=job.job_id,
        worker_id=job.lease_owner,
        event_type="job.cancellation_requested",
        summary=f"Cancellation requested for running training job {job.id}.",
        details={"step": job.current_step, "epoch": job.current_epoch},
    )
    db.commit()
    db.expire_all()
    return _response(*_require_row(db, owner_id, job_id))


def get_metrics(
    db: Session,
    owner_id: str,
    job_id: str,
    *,
    limit: int = 1000,
    offset: int = 0,
) -> TrainingMetricsResponse:
    reconcile_stale_jobs(db)
    job = _require_job(db, owner_id, job_id)
    limit = max(1, min(limit, 5000))
    offset = max(0, offset)
    total = int(
        db.scalar(
            select(func.count(TrainingMetric.id)).where(
                TrainingMetric.training_job_id == job.id,
                TrainingMetric.owner_id == owner_id,
            )
        )
        or 0
    )
    rows = db.scalars(
        select(TrainingMetric)
        .where(
            TrainingMetric.training_job_id == job.id,
            TrainingMetric.owner_id == owner_id,
        )
        .order_by(TrainingMetric.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return TrainingMetricsResponse(
        job_id=job.id,
        status=job.status,
        current_epoch=job.current_epoch,
        current_step=job.current_step,
        max_steps=job.max_steps,
        tokens_processed=job.tokens_processed,
        train_loss=job.train_loss,
        validation_loss=job.validation_loss,
        throughput_tokens_per_second=job.throughput_tokens_per_second,
        items=[
            TrainingMetricResponse(
                id=metric.id,
                kind=metric.kind,
                step=metric.step,
                epoch=metric.epoch,
                loss=metric.loss,
                learning_rate=metric.learning_rate,
                grad_norm=metric.grad_norm,
                tokens_processed=metric.tokens_processed,
                tokens_per_second=metric.tokens_per_second,
                created_at=metric.created_at,
            )
            for metric in rows
        ],
        total=total,
    )


def get_config(db: Session, owner_id: str, job_id: str) -> TrainingJobConfigResponse:
    reconcile_stale_jobs(db)
    job = _require_job(db, owner_id, job_id)
    return TrainingJobConfigResponse(
        job_id=job.id,
        config_hash=job.config_hash,
        training_config=dict(job.training_config or {}),
        model_configuration=dict(job.model_config or {}),
        model_snapshot=dict(job.model_snapshot or {}),
        dataset_snapshot=dict(job.dataset_snapshot or {}),
        strategy_snapshot=dict(job.strategy_snapshot or {}),
        reproducibility=dict(job.reproducibility) if job.reproducibility else None,
    )


def get_errors(db: Session, owner_id: str, job_id: str) -> TrainingJobErrorsResponse:
    reconcile_stale_jobs(db)
    job = _require_job(db, owner_id, job_id)
    return TrainingJobErrorsResponse(
        job_id=job.id,
        status=job.status,
        error_code=job.error_code,
        error_message=job.error_message,
        error_details=dict(job.error_details) if job.error_details else None,
        current_step=job.current_step,
        current_epoch=job.current_epoch,
        finished_at=job.finished_at,
    )
