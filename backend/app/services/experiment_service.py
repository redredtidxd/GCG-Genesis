"""Owner-scoped experiment management and run comparison."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, field_error
from app.core.utils import new_id, utcnow
from app.models.checkpoint import Checkpoint
from app.models.experiment import EvaluationRun, Experiment
from app.models.model import ModelVersion, RegisteredModel
from app.models.project import Project
from app.models.training import TrainingJob
from app.schemas.experiment import (
    EvaluationCompareRow as ExperimentEvaluationRow,
    ExperimentCompareResponse,
    ExperimentCreate,
    ExperimentDetailResponse,
    ExperimentEvaluationCompareRow,
    ExperimentListResponse,
    ExperimentResponse,
    ExperimentRunCompareRow,
    ExperimentUpdate,
)
from app.services import audit_service, training_service


def _require_project(db: Session, owner_id: str, project_id: str) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise AppError(status_code=404, code="project_not_found", message="Project not found.")
    return project


def _require_experiment(db: Session, owner_id: str, experiment_id: str) -> Experiment:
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


def _counts(db: Session, owner_id: str, experiment_id: str) -> tuple[int, int, int]:
    run_count = int(
        db.scalar(
            select(func.count(TrainingJob.id)).where(
                TrainingJob.owner_id == owner_id,
                TrainingJob.experiment_id == experiment_id,
            )
        )
        or 0
    )
    eval_count = int(
        db.scalar(
            select(func.count(EvaluationRun.id)).where(
                EvaluationRun.owner_id == owner_id,
                EvaluationRun.experiment_id == experiment_id,
            )
        )
        or 0
    )
    checkpoint_count = int(
        db.scalar(
            select(func.count(Checkpoint.id))
            .join(TrainingJob, TrainingJob.id == Checkpoint.training_job_id)
            .where(
                Checkpoint.owner_id == owner_id,
                TrainingJob.experiment_id == experiment_id,
            )
        )
        or 0
    )
    return run_count, eval_count, checkpoint_count


def _response(db: Session, experiment: Experiment, project_name: str) -> ExperimentResponse:
    runs, evals, checkpoints = _counts(db, experiment.owner_id, experiment.id)
    return ExperimentResponse(
        id=experiment.id,
        project_id=experiment.project_id,
        project_name=project_name,
        name=experiment.name,
        description=experiment.description,
        status=experiment.status,  # type: ignore[arg-type]
        training_run_count=runs,
        evaluation_run_count=evals,
        checkpoint_count=checkpoints,
        created_at=experiment.created_at,
        updated_at=experiment.updated_at,
    )


def _run_comparison_rows(db: Session, owner_id: str, experiment_id: str) -> list[ExperimentRunCompareRow]:
    rows = db.execute(
        select(TrainingJob, RegisteredModel, ModelVersion)
        .join(RegisteredModel, RegisteredModel.id == TrainingJob.model_id)
        .join(ModelVersion, ModelVersion.id == TrainingJob.model_version_id)
        .where(
            TrainingJob.owner_id == owner_id,
            TrainingJob.experiment_id == experiment_id,
        )
        .order_by(TrainingJob.created_at.asc(), TrainingJob.id.asc())
    ).all()
    result: list[ExperimentRunCompareRow] = []
    for job, model, version in rows:
        checkpoint_count = int(
            db.scalar(
                select(func.count(Checkpoint.id)).where(
                    Checkpoint.owner_id == owner_id,
                    Checkpoint.training_job_id == job.id,
                )
            )
            or 0
        )
        latest = db.scalar(
            select(Checkpoint)
            .where(
                Checkpoint.owner_id == owner_id,
                Checkpoint.training_job_id == job.id,
                Checkpoint.is_latest.is_(True),
            )
            .order_by(Checkpoint.created_at.desc())
            .limit(1)
        )
        result.append(
            ExperimentRunCompareRow(
                training_job_id=job.id,
                job_id=job.job_id,
                model_id=model.id,
                model_name=model.name,
                model_version_id=version.id,
                model_version=version.version,
                dataset_version_id=job.dataset_version_id,
                strategy=job.strategy,
                status=job.status,
                priority=job.priority,
                config_hash=job.config_hash,
                max_steps=job.max_steps,
                current_step=job.current_step,
                current_epoch=job.current_epoch,
                train_loss=job.train_loss,
                validation_loss=job.validation_loss,
                tokens_processed=job.tokens_processed,
                device_used=job.device_used,
                precision_used=job.precision_used,
                checkpoint_count=checkpoint_count,
                latest_checkpoint_id=latest.id if latest else None,
                resumed_from_checkpoint_id=job.resumed_from_checkpoint_id,
                created_at=job.created_at,
                finished_at=job.finished_at,
            )
        )
    return result


def _evaluation_comparison_rows(
    db: Session, owner_id: str, experiment_id: str
) -> list[ExperimentEvaluationCompareRow]:
    rows = list(
        db.scalars(
            select(EvaluationRun)
            .where(
                EvaluationRun.owner_id == owner_id,
                EvaluationRun.experiment_id == experiment_id,
            )
            .order_by(EvaluationRun.created_at.asc(), EvaluationRun.id.asc())
        )
    )
    return [
        ExperimentEvaluationCompareRow(
            evaluation_run_id=run.id,
            name=run.name,
            status=run.status,
            split=run.split,
            checkpoint_id=run.checkpoint_id,
            model_version_id=run.model_version_id,
            dataset_version_id=run.dataset_version_id,
            metrics=dict(run.metrics) if run.metrics else None,
            created_at=run.created_at,
            finished_at=run.finished_at,
        )
        for run in rows
    ]


def list_experiments(
    db: Session, owner_id: str, *, limit: int = 50, offset: int = 0, project_id: str | None = None
) -> ExperimentListResponse:
    limit = max(1, min(limit, 100))
    offset = max(0, offset)
    conditions = [Experiment.owner_id == owner_id]
    if project_id:
        conditions.append(Experiment.project_id == project_id)
    total = int(db.scalar(select(func.count(Experiment.id)).where(*conditions)) or 0)
    rows = db.execute(
        select(Experiment, Project.name)
        .join(Project, Project.id == Experiment.project_id)
        .where(*conditions, Project.owner_id == owner_id)
        .order_by(Experiment.created_at.desc(), Experiment.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ExperimentListResponse(
        items=[_response(db, experiment, project_name) for experiment, project_name in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def create_experiment(
    db: Session, owner_id: str, actor_id: str, payload: ExperimentCreate
) -> ExperimentResponse:
    project = _require_project(db, owner_id, payload.project_id)
    now = utcnow()
    experiment = Experiment(
        id=new_id(),
        owner_id=owner_id,
        project_id=project.id,
        name=payload.name,
        description=payload.description,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(experiment)
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="experiment.created",
        resource_type="experiment",
        resource_id=experiment.id,
        summary=f"Created experiment '{experiment.name}' in project {project.identifier}.",
        details={"experiment_id": experiment.id, "project_id": project.id},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            status_code=409,
            code="experiment_name_exists",
            message="An experiment with this name already exists in the project.",
            fields=[field_error("name", "Choose a different experiment name.")],
        ) from None
    db.refresh(experiment)
    return _response(db, experiment, project.name)


def update_experiment(
    db: Session, owner_id: str, actor_id: str, experiment_id: str, payload: ExperimentUpdate
) -> ExperimentResponse:
    experiment = _require_experiment(db, owner_id, experiment_id)
    project = db.get(Project, experiment.project_id)
    if payload.name is not None:
        experiment.name = payload.name.strip()
        if not experiment.name:
            raise AppError(
                status_code=422,
                code="experiment_name_invalid",
                message="Experiment name cannot be empty.",
            )
    if payload.description is not None:
        experiment.description = payload.description.strip()
    if payload.status is not None:
        experiment.status = payload.status
    experiment.updated_at = utcnow()
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="experiment.updated",
        resource_type="experiment",
        resource_id=experiment.id,
        summary=f"Updated experiment '{experiment.name}'.",
        details={"status": experiment.status},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            status_code=409,
            code="experiment_name_exists",
            message="An experiment with this name already exists in the project.",
            fields=[field_error("name", "Choose a different experiment name.")],
        ) from None
    db.refresh(experiment)
    return _response(db, experiment, project.name if project else "")


def attach_training_job(
    db: Session, owner_id: str, actor_id: str, experiment_id: str, training_job_id: str
) -> ExperimentDetailResponse:
    experiment = _require_experiment(db, owner_id, experiment_id)
    if experiment.status != "active":
        raise AppError(
            status_code=409,
            code="experiment_archived",
            message="This experiment is archived. Restore it before adding runs.",
        )
    job = db.scalar(
        select(TrainingJob).where(
            TrainingJob.id == training_job_id, TrainingJob.owner_id == owner_id
        )
    )
    if job is None:
        raise AppError(
            status_code=404, code="training_job_not_found", message="Training job not found."
        )
    if job.project_id != experiment.project_id:
        raise AppError(
            status_code=422,
            code="experiment_project_mismatch",
            message="The training job belongs to a different project.",
            fields=[field_error("training_job_id", "Choose a training job in the same project.")],
        )
    job.experiment_id = experiment.id
    job.updated_at = utcnow()
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="experiment.run_attached",
        resource_type="experiment",
        resource_id=experiment.id,
        summary=f"Attached training job {job.id} to experiment '{experiment.name}'.",
        details={"training_job_id": job.id},
    )
    db.commit()
    return get_experiment(db, owner_id, experiment_id)


def get_experiment(db: Session, owner_id: str, experiment_id: str) -> ExperimentDetailResponse:
    experiment = _require_experiment(db, owner_id, experiment_id)
    project = db.get(Project, experiment.project_id)
    base = _response(db, experiment, project.name if project else "")
    jobs = list(
        db.scalars(
            select(TrainingJob)
            .where(
                TrainingJob.owner_id == owner_id,
                TrainingJob.experiment_id == experiment.id,
            )
            .order_by(TrainingJob.created_at.asc())
            .limit(50)
        )
    )
    job_responses = []
    for job in jobs:
        try:
            job_responses.append(training_service.get_job(db, owner_id, job.id))
        except AppError:
            continue
    return ExperimentDetailResponse(
        **base.model_dump(),
        training_jobs=job_responses,
        comparisons=_run_comparison_rows(db, owner_id, experiment.id),
        evaluations=_evaluation_comparison_rows(db, owner_id, experiment.id),
    )


def compare_experiment(
    db: Session, owner_id: str, experiment_id: str
) -> ExperimentCompareResponse:
    experiment = _require_experiment(db, owner_id, experiment_id)
    runs = _run_comparison_rows(db, owner_id, experiment.id)
    evaluations = _evaluation_comparison_rows(db, owner_id, experiment.id)
    metric_keys = ["train_loss", "validation_loss", "tokens_processed"]
    for evaluation in evaluations:
        for key in (evaluation.metrics or {}).keys():
            if key not in metric_keys:
                metric_keys.append(key)
    return ExperimentCompareResponse(
        experiment_id=experiment.id,
        name=experiment.name,
        training_runs=runs,
        evaluations=evaluations,
        metric_keys=metric_keys,
    )


def delete_experiment(
    db: Session, owner_id: str, actor_id: str, experiment_id: str, *, confirm: bool
) -> None:
    if not confirm:
        raise AppError(
            status_code=400,
            code="confirmation_required",
            message="Deleting an experiment requires explicit confirmation.",
            fields=[field_error("confirm", "Set confirm=true to delete this experiment.")],
        )
    experiment = _require_experiment(db, owner_id, experiment_id)
    from sqlalchemy import update

    db.execute(
        update(TrainingJob)
        .where(TrainingJob.owner_id == owner_id, TrainingJob.experiment_id == experiment.id)
        .values(experiment_id=None)
    )
    db.execute(
        update(EvaluationRun)
        .where(EvaluationRun.owner_id == owner_id, EvaluationRun.experiment_id == experiment.id)
        .values(experiment_id=None)
    )
    audit_service.record(
        db,
        owner_id=owner_id,
        actor_id=actor_id,
        action="experiment.deleted",
        resource_type="experiment",
        resource_id=experiment.id,
        summary=f"Deleted experiment '{experiment.name}'. Runs and checkpoints were kept.",
        details={"experiment_id": experiment.id},
    )
    db.delete(experiment)
    db.commit()
