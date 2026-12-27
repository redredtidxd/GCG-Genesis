from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.engine.config import TrainingConfig
from app.schemas.common import UtcDatetime
from app.schemas.model import ModelConfig

TrainingStrategyKey = Literal["causal_lm", "sft"]
TrainingPriority = Literal["low", "normal", "high"]
TrainingStatus = Literal[
    "queued",
    "preparing",
    "running",
    "validating",
    "completed",
    "failed",
    "cancelling",
    "cancelled",
    "interrupted",
]


class TrainingJobCreate(BaseModel):
    """Create a durable training job. Client filesystem paths are never accepted."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=64)
    model_id: str = Field(min_length=1, max_length=64)
    model_version_id: str = Field(min_length=1, max_length=64)
    dataset_version_id: str = Field(min_length=1, max_length=64)
    pipeline_run_id: str = Field(min_length=1, max_length=64)
    tokenizer_id: str = Field(min_length=1, max_length=64)
    strategy: TrainingStrategyKey
    config: TrainingConfig
    experiment_id: str | None = Field(default=None, max_length=64)
    priority: TrainingPriority = "normal"

    @field_validator(
        "project_id",
        "model_id",
        "model_version_id",
        "dataset_version_id",
        "pipeline_run_id",
        "tokenizer_id",
        "experiment_id",
        mode="before",
    )
    @classmethod
    def clean_reference(cls, value: object) -> str:
        return value.strip() if isinstance(value, str) else ""


class TrainingJobResponse(BaseModel):
    id: str
    project_id: str
    model_id: str
    model_name: str
    model_identifier: str
    model_series: str
    model_version_id: str
    model_version: str
    architecture: str
    dataset_id: str
    dataset_name: str
    dataset_identifier: str
    dataset_version_id: str
    dataset_version: str
    pipeline_run_id: str
    tokenizer_id: str
    tokenizer_name: str
    tokenizer_identifier: str
    tokenizer_version: str
    tokenizer_algorithm: str
    job_id: str

    status: TrainingStatus
    strategy: TrainingStrategyKey
    optimizer: str
    lr_schedule: str
    config_hash: str
    sequence_length: int
    micro_batch_size: int
    gradient_accumulation_steps: int
    max_steps: int
    max_epochs: int | None
    training_config: dict[str, Any]
    model_configuration: dict[str, Any]

    requested_device: str
    assigned_device: str | None
    device_used: str | None
    precision: str
    precision_used: str | None
    cpu_fallback_used: bool
    fallback_reason: str | None

    current_epoch: int
    current_step: int
    tokens_processed: int
    train_loss: float | None
    validation_loss: float | None
    throughput_tokens_per_second: float | None
    progress_percent: float

    dataset_summary: dict[str, Any] | None
    result_metadata: dict[str, Any] | None
    reproducibility: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    error_details: dict[str, Any] | None

    dispatch_requested: bool
    cancel_requested: bool
    checkpoint_requested: bool
    checkpoint_request_type: str | None
    resumed_from_checkpoint_id: str | None
    resume_mode: str | None
    can_request_checkpoint: bool
    can_start: bool
    can_cancel: bool
    experiment_id: str | None
    priority: TrainingPriority
    assigned_worker_id: str | None
    schedule_reason: str | None
    lease_fence: int
    resource_requirements: dict[str, Any] | None
    lease_owner: str | None
    lease_expires_at: UtcDatetime | None
    heartbeat_at: UtcDatetime | None
    attempt_count: int
    created_at: UtcDatetime
    updated_at: UtcDatetime
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None


class TrainingJobListResponse(BaseModel):
    items: list[TrainingJobResponse]
    total: int
    limit: int
    offset: int


class TrainingMetricResponse(BaseModel):
    id: int
    kind: Literal["train", "validation"]
    step: int
    epoch: int
    loss: float
    learning_rate: float | None
    grad_norm: float | None
    tokens_processed: int
    tokens_per_second: float | None
    created_at: UtcDatetime


class TrainingMetricsResponse(BaseModel):
    job_id: str
    status: TrainingStatus
    current_epoch: int
    current_step: int
    max_steps: int
    tokens_processed: int
    train_loss: float | None
    validation_loss: float | None
    throughput_tokens_per_second: float | None
    items: list[TrainingMetricResponse]
    total: int


class TrainingJobConfigResponse(BaseModel):
    job_id: str
    config_hash: str
    training_config: dict[str, Any]
    model_configuration: dict[str, Any]
    model_snapshot: dict[str, Any]
    dataset_snapshot: dict[str, Any]
    strategy_snapshot: dict[str, Any]
    reproducibility: dict[str, Any] | None


class TrainingJobErrorsResponse(BaseModel):
    job_id: str
    status: TrainingStatus
    error_code: str | None
    error_message: str | None
    error_details: dict[str, Any] | None
    current_step: int
    current_epoch: int
    finished_at: UtcDatetime | None


class TrainingHardwareDevice(BaseModel):
    device: str
    kind: str
    name: str
    total_memory_mb: int | None = None
    free_memory_mb: int | None = None


class TrainingHardwareResponse(BaseModel):
    torch_installed: bool
    torch_version: str | None = None
    cuda_available: bool = False
    cuda_version: str | None = None
    cuda_device_count: int = 0
    devices: list[TrainingHardwareDevice] = Field(default_factory=list)
    message: str = ""
    hostname: str = ""


class TrainingStrategyInfo(BaseModel):
    key: str
    display_name: str
    description: str
    training_type: str


class TrainingCatalogItem(BaseModel):
    key: str
    display_name: str
    description: str | None = None


class TrainingPrecisionInfo(BaseModel):
    key: str
    label: str
    requires_cuda: bool
    description: str


class TrainingCapabilitiesResponse(BaseModel):
    strategies: list[TrainingStrategyInfo]
    optimizers: list[TrainingCatalogItem]
    schedulers: list[TrainingCatalogItem]
    precisions: list[TrainingPrecisionInfo]
    hardware: TrainingHardwareResponse | None = None
    torch_installed: bool | None = None
    cuda_available: bool | None = None
    checkpoint_contract_version: str
    limits: dict[str, Any]
    notes: list[str]
