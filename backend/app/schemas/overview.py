from typing import Literal

from pydantic import BaseModel, Field

from app.core.utils import utcnow
from app.schemas.common import UtcDatetime
from app.schemas.project import ProjectResponse


class DashboardCounts(BaseModel):
    projects_total: int = 0
    projects_active: int = 0
    models_total: int = 0
    datasets_total: int = 0
    storage_bytes: int = 0
    active_jobs: int = 0
    compute_environments: int = 0
    checkpoints: int = 0


class TrainingJobSummary(BaseModel):
    id: str
    name: str
    project_id: str
    project_name: str
    status: str
    current_step: int = 0
    max_steps: int = 0


class ComputeEnvironmentSummary(BaseModel):
    id: str
    name: str
    provider: str
    status: Literal["pending", "connected", "disconnected", "revoked"]


class GpuResourceSummary(BaseModel):
    id: str
    name: str
    provider: str
    memory_total_mb: int
    utilization_percent: float | None = None


class ExperimentSummary(BaseModel):
    id: str
    name: str
    project_id: str
    project_name: str
    created_at: UtcDatetime


class CheckpointSummary(BaseModel):
    id: str
    label: str
    project_id: str
    project_name: str
    step: int
    created_at: UtcDatetime


class OverviewResponse(BaseModel):
    generated_at: UtcDatetime = Field(default_factory=utcnow, validate_default=True)
    counts: DashboardCounts
    recent_projects: list[ProjectResponse]
    active_jobs: list[TrainingJobSummary]
    compute_environments: list[ComputeEnvironmentSummary]
    gpu_resources: list[GpuResourceSummary]
    recent_experiments: list[ExperimentSummary]
    recent_checkpoints: list[CheckpointSummary]


class HealthResponse(BaseModel):
    """Public health payload. Internal host and database details stay private."""

    status: Literal["ok"]
    service: str
    version: str
    database: Literal["ok"]


class PublicStatusResponse(BaseModel):
    """Minimal public service status. Never includes server or VPS details."""

    status: Literal["ok"]
    available: bool = True
    service: str
    version: str
