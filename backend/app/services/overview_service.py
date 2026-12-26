from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import Dataset
from app.models.experiment import Experiment
from app.models.job import Job
from app.models.model import RegisteredModel
from app.models.project import Project
from app.models.training import TRAINING_ACTIVE_STATUSES, TrainingJob
from app.schemas.overview import (
    CheckpointSummary,
    ComputeEnvironmentSummary,
    DashboardCounts,
    ExperimentSummary,
    GpuResourceSummary,
    OverviewResponse,
    TrainingJobSummary,
)
from app.schemas.project import ProjectResponse
from app.services import compute_service
from app.services.project_service import count_projects, list_projects


def build_overview(db: Session, owner_id: str) -> OverviewResponse:
    """Return real owner-scoped workspace data.

    Counts, active jobs, experiments, and recent checkpoints come from the stored
    registries. Compute environments and GPU resources come from GPU Watcher rows;
    only GPUs verified as available are listed. Nothing is estimated.
    """

    total, active = count_projects(db, owner_id)
    recent, _ = list_projects(db, owner_id, limit=5, offset=0)
    models_total = (
        db.scalar(select(func.count(RegisteredModel.id)).where(RegisteredModel.owner_id == owner_id))
        or 0
    )
    datasets_total = (
        db.scalar(select(func.count(Dataset.id)).where(Dataset.owner_id == owner_id)) or 0
    )
    storage_bytes = int(
        db.scalar(
            select(func.coalesce(func.sum(Artifact.size_bytes), 0)).where(
                Artifact.owner_id == owner_id
            )
        )
        or 0
    )
    active_jobs_total = int(
        db.scalar(
            select(func.count(TrainingJob.id)).where(
                TrainingJob.owner_id == owner_id,
                TrainingJob.status.in_(TRAINING_ACTIVE_STATUSES),
            )
        )
        or 0
    )
    checkpoints_total = int(
        db.scalar(
            select(func.count(Checkpoint.id)).where(
                Checkpoint.owner_id == owner_id,
                Checkpoint.verification_status == "verified",
            )
        )
        or 0
    )

    job_rows = db.execute(
        select(TrainingJob, Job.title, Project.name)
        .join(Job, Job.id == TrainingJob.job_id)
        .join(Project, Project.id == TrainingJob.project_id)
        .where(
            TrainingJob.owner_id == owner_id,
            TrainingJob.status.in_(TRAINING_ACTIVE_STATUSES),
        )
        .order_by(TrainingJob.created_at.desc())
        .limit(5)
    ).all()
    active_jobs = [
        TrainingJobSummary(
            id=job.id,
            name=title or job.strategy,
            project_id=job.project_id,
            project_name=project_name,
            status=job.status,
            current_step=job.current_step,
            max_steps=job.max_steps,
        )
        for job, title, project_name in job_rows
    ]

    experiment_rows = db.execute(
        select(Experiment, Project.name)
        .join(Project, Project.id == Experiment.project_id)
        .where(Experiment.owner_id == owner_id)
        .order_by(Experiment.created_at.desc())
        .limit(5)
    ).all()
    recent_experiments = [
        ExperimentSummary(
            id=experiment.id,
            name=experiment.name,
            project_id=experiment.project_id,
            project_name=project_name,
            created_at=experiment.created_at,
        )
        for experiment, project_name in experiment_rows
    ]

    checkpoint_rows = db.execute(
        select(Checkpoint, Project.name)
        .join(Project, Project.id == Checkpoint.project_id)
        .where(
            Checkpoint.owner_id == owner_id,
            Checkpoint.verification_status == "verified",
        )
        .order_by(Checkpoint.created_at.desc())
        .limit(5)
    ).all()
    recent_checkpoints = [
        CheckpointSummary(
            id=checkpoint.id,
            label=(
                f"{checkpoint.checkpoint_type} checkpoint · {checkpoint.trigger} · "
                f"{checkpoint.precision}"
            ),
            project_id=checkpoint.project_id,
            project_name=project_name,
            step=checkpoint.step,
            created_at=checkpoint.created_at,
        )
        for checkpoint, project_name in checkpoint_rows
    ]

    environments = compute_service.list_environments(db, owner_id)
    compute_environments = [
        ComputeEnvironmentSummary(
            id=environment.id,
            name=environment.name,
            provider=environment.provider,
            status=environment.status,
        )
        for environment in environments.items
    ]
    gpu_resources: list[GpuResourceSummary] = []
    for environment in environments.items:
        if environment.status != "connected":
            continue
        for gpu in environment.gpus:
            if gpu.status != "available":
                continue
            gpu_resources.append(
                GpuResourceSummary(
                    id=f"{environment.id}:{gpu.device_index}",
                    name=gpu.name,
                    provider=environment.provider,
                    memory_total_mb=gpu.memory_total_mb,
                    utilization_percent=gpu.utilization_percent,
                )
            )

    return OverviewResponse(
        counts=DashboardCounts(
            projects_total=total,
            projects_active=active,
            models_total=models_total,
            datasets_total=datasets_total,
            storage_bytes=storage_bytes,
            active_jobs=active_jobs_total,
            compute_environments=len(compute_environments),
            checkpoints=checkpoints_total,
        ),
        recent_projects=[ProjectResponse.model_validate(project) for project in recent],
        active_jobs=active_jobs,
        compute_environments=compute_environments,
        gpu_resources=gpu_resources,
        recent_experiments=recent_experiments,
        recent_checkpoints=recent_checkpoints,
    )
