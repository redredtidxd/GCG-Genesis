from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import UtcDatetime
from app.schemas.training import TrainingJobResponse

ExperimentStatus = Literal["active", "archived"]
EvaluationStatus = Literal[
    "queued", "running", "completed", "failed", "cancelled", "interrupted"
]
EvaluationSplit = Literal["train", "validation", "test", "all"]


class ExperimentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)

    @field_validator("project_id")
    @classmethod
    def clean_project(cls, value: str) -> str:
        return value.strip()

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name cannot be empty.")
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str) -> str:
        return value.strip()


class ExperimentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    status: ExperimentStatus | None = None


class EvaluationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    micro_batch_size: int = Field(default=4, ge=1, le=1024)
    max_sequences: int | None = Field(default=None, ge=1, le=1_000_000)
    max_runtime_minutes: int = Field(default=30, ge=1, le=43_200)


class ExperimentResponse(BaseModel):
    id: str
    project_id: str
    project_name: str
    name: str
    description: str
    status: ExperimentStatus
    training_run_count: int
    evaluation_run_count: int
    checkpoint_count: int
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ExperimentListResponse(BaseModel):
    items: list[ExperimentResponse]
    total: int
    limit: int
    offset: int


class ExperimentRunCompareRow(BaseModel):
    training_job_id: str
    job_id: str
    model_id: str
    model_name: str
    model_version_id: str
    model_version: str
    dataset_version_id: str
    strategy: str
    status: str
    priority: str
    config_hash: str
    max_steps: int
    current_step: int
    current_epoch: int
    train_loss: float | None
    validation_loss: float | None
    tokens_processed: int
    device_used: str | None
    precision_used: str | None
    checkpoint_count: int
    latest_checkpoint_id: str | None
    resumed_from_checkpoint_id: str | None
    created_at: UtcDatetime
    finished_at: UtcDatetime | None


class ExperimentEvaluationCompareRow(BaseModel):
    evaluation_run_id: str
    name: str
    status: str
    split: str
    checkpoint_id: str | None
    model_version_id: str
    dataset_version_id: str
    metrics: dict[str, Any] | None
    created_at: UtcDatetime
    finished_at: UtcDatetime | None


class ExperimentDetailResponse(ExperimentResponse):
    training_jobs: list[TrainingJobResponse] = Field(default_factory=list)
    comparisons: list[ExperimentRunCompareRow] = Field(default_factory=list)
    evaluations: list[ExperimentEvaluationCompareRow] = Field(default_factory=list)


class ExperimentAttachRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    training_job_id: str = Field(min_length=1, max_length=64)


class ExperimentCompareResponse(BaseModel):
    experiment_id: str
    name: str
    training_runs: list[ExperimentRunCompareRow]
    evaluations: list[ExperimentEvaluationCompareRow]
    metric_keys: list[str]


class EvaluationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=64)
    experiment_id: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=120)
    model_id: str = Field(min_length=1, max_length=64)
    model_version_id: str = Field(min_length=1, max_length=64)
    checkpoint_id: str | None = Field(default=None, max_length=64)
    dataset_version_id: str = Field(min_length=1, max_length=64)
    pipeline_run_id: str = Field(min_length=1, max_length=64)
    split: EvaluationSplit = "validation"
    config: EvaluationConfig = Field(default_factory=EvaluationConfig)


class EvaluationResponse(BaseModel):
    id: str
    project_id: str
    experiment_id: str | None
    name: str
    model_id: str
    model_name: str
    model_version_id: str
    model_version: str
    checkpoint_id: str | None
    dataset_id: str
    dataset_name: str
    dataset_version_id: str
    dataset_version: str
    pipeline_run_id: str
    tokenizer_id: str
    job_id: str
    status: EvaluationStatus
    split: EvaluationSplit
    config: dict[str, Any]
    config_hash: str
    checkpoint_snapshot: dict[str, Any] | None
    dataset_snapshot: dict[str, Any]
    metrics: dict[str, Any] | None
    result_metadata: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    error_details: dict[str, Any] | None
    lease_owner: str | None
    lease_expires_at: UtcDatetime | None
    heartbeat_at: UtcDatetime | None
    attempt_count: int
    cancel_requested: bool
    can_cancel: bool
    created_at: UtcDatetime
    updated_at: UtcDatetime
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None


class EvaluationListResponse(BaseModel):
    items: list[EvaluationResponse]
    total: int
    limit: int
    offset: int


class EvaluationCompareRow(BaseModel):
    evaluation_run_id: str
    name: str
    model_version_id: str
    checkpoint_id: str | None
    dataset_version_id: str
    split: str
    status: str
    metrics: dict[str, Any] | None
    created_at: UtcDatetime
    finished_at: UtcDatetime | None


class EvaluationCompareResponse(BaseModel):
    items: list[EvaluationCompareRow]
    metric_keys: list[str]
