from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import UtcDatetime

WorkerEnvironment = Literal["local", "remote", "server", "external"]
WorkerStatus = Literal["pending", "online", "offline", "draining", "disabled", "revoked"]
WorkerPrecision = Literal["fp32", "bf16", "fp16"]
PriorityKey = Literal["low", "normal", "high"]


class WorkerGpuInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0, le=31)
    name: str = Field(min_length=1, max_length=120)
    memory_total_mb: int = Field(gt=0, le=10_000_000)
    memory_used_mb: int | None = Field(default=None, ge=0, le=10_000_000)
    utilization_percent: float | None = Field(default=None, ge=0, le=100)
    temperature_c: float | None = Field(default=None, ge=-40, le=150)
    cuda_capability: str | None = Field(default=None, max_length=32)
    driver_version: str | None = Field(default=None, max_length=32)
    available: bool = False

    @model_validator(mode="after")
    def validate_usage(self) -> "WorkerGpuInfo":
        if (
            self.memory_used_mb is not None
            and self.memory_used_mb > self.memory_total_mb
        ):
            raise ValueError("memory_used_mb cannot exceed memory_total_mb.")
        if self.cuda_capability is not None and not self.cuda_capability.replace(".", "").isdigit():
            raise ValueError("cuda_capability must be a numeric version such as '8.9'.")
        return self


class WorkerCapabilitiesPayload(BaseModel):
    """Validated worker capability report. Unknown or inconsistent values are rejected."""

    model_config = ConfigDict(extra="forbid")

    worker_version: str = Field(min_length=1, max_length=40)
    os_name: str = Field(min_length=1, max_length=64)
    os_version: str = Field(default="", max_length=64)
    architecture: str = Field(min_length=1, max_length=32)
    cpu_model: str = Field(default="", max_length=160)
    cpu_count: int = Field(ge=1, le=4096)
    ram_total_mb: int = Field(ge=128, le=100_000_000)
    gpu_info: list[WorkerGpuInfo] = Field(default_factory=list, max_length=32)
    cuda_available: bool = False
    cuda_version: str | None = Field(default=None, max_length=32)
    cuda_capability: str | None = Field(default=None, max_length=32)
    torch_installed: bool = False
    torch_version: str | None = Field(default=None, max_length=32)
    precisions: list[WorkerPrecision] = Field(default_factory=list, max_length=3)
    supported_architectures: list[str] = Field(default_factory=list, max_length=64)
    supported_strategies: list[str] = Field(default_factory=list, max_length=64)

    @field_validator("supported_architectures", "supported_strategies")
    @classmethod
    def validate_keys(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("Capability keys must be non-empty strings.")
            key = item.strip()
            if len(key) > 64 or not all(ch.isalnum() or ch in "_-" for ch in key):
                raise ValueError("Capability keys may contain only letters, digits, '_' and '-'.")
            if key not in cleaned:
                cleaned.append(key)
        return cleaned

    @model_validator(mode="after")
    def validate_consistency(self) -> "WorkerCapabilitiesPayload":
        if self.cuda_available and not self.torch_installed:
            raise ValueError("cuda_available cannot be true when torch_installed is false.")
        if not self.torch_installed and self.precisions:
            raise ValueError("precisions must be empty when PyTorch is not installed.")
        if self.torch_installed and "fp32" not in self.precisions:
            raise ValueError("A PyTorch worker must support fp32.")
        if "fp16" in self.precisions and not self.cuda_available:
            raise ValueError("fp16 requires cuda_available=true.")
        if not self.cuda_available and any(gpu.available for gpu in self.gpu_info):
            raise ValueError("A GPU cannot be available when CUDA is not available.")
        if self.cuda_capability is not None and not self.cuda_capability.replace(".", "").isdigit():
            raise ValueError("cuda_capability must be a numeric version such as '8.9'.")
        return self

    def flattened(self) -> dict[str, Any]:
        return {
            "worker_version": self.worker_version,
            "os_name": self.os_name,
            "os_version": self.os_version,
            "architecture": self.architecture,
            "cpu_model": self.cpu_model,
            "cpu_count": self.cpu_count,
            "ram_total_mb": self.ram_total_mb,
            "gpu_info": [gpu.model_dump(mode="json") for gpu in self.gpu_info],
            "cuda_available": self.cuda_available,
            "cuda_version": self.cuda_version,
            "cuda_capability": self.cuda_capability,
            "torch_installed": self.torch_installed,
            "torch_version": self.torch_version,
            "precisions": list(self.precisions),
            "supported_architectures": list(self.supported_architectures),
            "supported_strategies": list(self.supported_strategies),
        }


class WorkerGpuUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0, le=31)
    utilization_percent: float | None = Field(default=None, ge=0, le=100)
    memory_used_mb: int | None = Field(default=None, ge=0, le=10_000_000)
    memory_total_mb: int | None = Field(default=None, gt=0, le=10_000_000)
    temperature_c: float | None = Field(default=None, ge=-40, le=150)
    available: bool | None = None

    @model_validator(mode="after")
    def validate_usage(self) -> "WorkerGpuUsage":
        if (
            self.memory_used_mb is not None
            and self.memory_total_mb is not None
            and self.memory_used_mb > self.memory_total_mb
        ):
            raise ValueError("memory_used_mb cannot exceed memory_total_mb.")
        return self


class WorkerUtilizationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cpu_utilization_percent: float | None = Field(default=None, ge=0, le=100)
    ram_used_mb: int | None = Field(default=None, ge=0, le=100_000_000)
    ram_available_mb: int | None = Field(default=None, ge=0, le=100_000_000)
    disk_free_mb: int | None = Field(default=None, ge=0, le=1_000_000_000)
    disk_total_mb: int | None = Field(default=None, gt=0, le=1_000_000_000)
    gpus: list[WorkerGpuUsage] = Field(default_factory=list, max_length=32)
    process_status: Literal["idle", "busy", "draining", "disabled"] = "idle"

    @model_validator(mode="after")
    def validate_disk(self) -> "WorkerUtilizationPayload":
        if (
            self.disk_free_mb is not None
            and self.disk_total_mb is not None
            and self.disk_free_mb > self.disk_total_mb
        ):
            raise ValueError("disk_free_mb cannot exceed disk_total_mb.")
        return self


class WorkerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=80)
    display_name: str = Field(default="", max_length=120)
    environment: WorkerEnvironment = "local"
    description: str = Field(default="", max_length=300)
    tags: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned.replace("-", "").replace("_", "").isalnum():
            raise ValueError("name may contain only letters, digits, '-' and '_'.")
        return cleaned

    @field_validator("display_name")
    @classmethod
    def clean_display(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def default_display_name(self) -> "WorkerCreate":
        if not self.display_name:
            self.display_name = self.name
        return self

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            tag = str(item).strip()
            if not tag:
                continue
            if len(tag) > 24 or not all(ch.isalnum() or ch in "_.-" for ch in tag):
                raise ValueError("Each tag must be 1-24 characters: letters, digits, '_', '-' or '.'.")
            if tag not in cleaned:
                cleaned.append(tag)
        return cleaned


class WorkerEnrollmentResponse(BaseModel):
    worker_id: str
    name: str
    status: WorkerStatus
    enrollment_token: str
    enrollment_expires_at: UtcDatetime
    message: str


class WorkerEnrollRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enrollment_token: str = Field(min_length=16, max_length=200)
    capabilities: WorkerCapabilitiesPayload


class WorkerEnrollResult(BaseModel):
    worker_id: str
    name: str
    worker_token: str
    token_expires_at: UtcDatetime
    heartbeat_interval_seconds: int
    message: str


class WorkerHeartbeatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    utilization: WorkerUtilizationPayload
    current_job_id: str | None = Field(default=None, max_length=64)
    current_task_kind: Literal["training", "evaluation", "remote_job"] | None = None

    @model_validator(mode="after")
    def validate_job(self) -> "WorkerHeartbeatRequest":
        if self.current_job_id and not self.current_task_kind:
            raise ValueError("current_task_kind is required when current_job_id is set.")
        return self


class WorkerHeartbeatResponse(BaseModel):
    worker_id: str
    status: WorkerStatus
    maintenance_mode: bool
    heartbeat_interval_seconds: int
    heartbeat_expires_at: UtcDatetime
    server_time: UtcDatetime
    cancel_requested_for_current_job: bool = False


class WorkerRotateResponse(BaseModel):
    worker_id: str
    worker_token: str
    token_expires_at: UtcDatetime
    message: str


class WorkerGpuResponse(BaseModel):
    index: int
    name: str
    memory_total_mb: int
    memory_used_mb: int | None = None
    utilization_percent: float | None = None
    temperature_c: float | None = None
    cuda_capability: str | None = None
    driver_version: str | None = None
    available: bool = False


class WorkerHardwareResponse(BaseModel):
    os_name: str | None = None
    os_version: str | None = None
    architecture: str | None = None
    cpu_model: str | None = None
    cpu_count: int | None = None
    ram_total_mb: int | None = None
    gpus: list[WorkerGpuResponse] = Field(default_factory=list)
    cuda_available: bool = False
    cuda_version: str | None = None
    cuda_capability: str | None = None
    torch_installed: bool = False
    torch_version: str | None = None


class WorkerCapabilitiesResponse(BaseModel):
    precisions: list[str] = Field(default_factory=list)
    supported_architectures: list[str] = Field(default_factory=list)
    supported_strategies: list[str] = Field(default_factory=list)
    worker_version: str | None = None


class ReservationResponse(BaseModel):
    id: str
    worker_id: str
    training_job_id: str | None = None
    evaluation_run_id: str | None = None
    task_kind: str
    resource_type: str
    units: int
    device_index: int | None = None
    fencing_token: int
    status: str
    created_at: UtcDatetime
    released_at: UtcDatetime | None = None
    release_reason: str | None = None


class WorkerAvailableResources(BaseModel):
    cpu_cores: int | None = None
    ram_mb: int | None = None
    gpus: list[dict[str, Any]] = Field(default_factory=list)
    note: str = ""


class WorkerResponse(BaseModel):
    id: str
    name: str
    display_name: str
    environment: WorkerEnvironment
    status: WorkerStatus
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    enabled: bool
    maintenance_mode: bool
    heartbeat_fresh: bool
    enrollment_expires_at: UtcDatetime | None = None
    connection_status: str
    hardware: WorkerHardwareResponse
    capabilities: WorkerCapabilitiesResponse
    resource_utilization: dict[str, Any] | None
    current_job_id: str | None
    current_task_kind: str | None
    last_heartbeat_at: UtcDatetime | None
    heartbeat_expires_at: UtcDatetime | None
    connected_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    active_reservations: list[ReservationResponse] = Field(default_factory=list)
    available_resources: WorkerAvailableResources


class WorkerListResponse(BaseModel):
    items: list[WorkerResponse]
    total: int
    limit: int
    offset: int


class WorkerEventResponse(BaseModel):
    id: str
    worker_id: str | None
    event_type: str
    summary: str
    details: dict[str, Any] | None
    created_at: UtcDatetime


class WorkerEventListResponse(BaseModel):
    items: list[WorkerEventResponse]
    total: int
    limit: int
    offset: int


class WorkerActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=200)


class SchedulerJobResponse(BaseModel):
    training_job_id: str
    job_id: str
    model_name: str
    model_version: str
    strategy: str
    status: str
    priority: PriorityKey
    dispatch_requested: bool
    queue_position: int | None = None
    waiting_seconds: float = 0.0
    resource_requirements: dict[str, Any]
    assigned_worker_id: str | None
    schedule_reason: str | None
    eligible_workers: list[dict[str, Any]] = Field(default_factory=list)
    rejected_workers: list[dict[str, Any]] = Field(default_factory=list)
    selection_reason: str | None = None
    created_at: UtcDatetime


class SchedulerQueueResponse(BaseModel):
    items: list[SchedulerJobResponse]
    total: int
    online_workers: int
    policy: dict[str, Any]


# ----------------------------------------------------------------------
# M5.1 remote compute agent jobs, pairing and compatibility
# ----------------------------------------------------------------------
RemoteJobKind = Literal["hardware_test", "training_smoke"]
RemoteJobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class RemoteJobCreate(BaseModel):
    """Owner request to send one bounded, isolated job to a remote agent."""

    model_config = ConfigDict(extra="forbid")

    kind: RemoteJobKind = "hardware_test"
    duration_seconds: int = Field(default=5, ge=1, le=60)
    steps: int = Field(default=20, ge=1, le=200)
    device: Literal["auto", "cpu", "cuda"] = "auto"


class HardwareTestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_passed: bool
    duration_ms: float = Field(ge=0, le=600_000)
    cpu_iterations: int = Field(ge=0, le=10_000_000_000)
    sha256_sample: str = Field(min_length=64, max_length=64)
    device: str = Field(min_length=1, max_length=24)
    torch_used: bool = False
    torch_version: str | None = Field(default=None, max_length=32)
    gpu_name: str | None = Field(default=None, max_length=120)
    memory_peak_mb: int | None = Field(default=None, ge=0, le=10_000_000)


class TrainingSmokeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_passed: bool
    steps_completed: int = Field(ge=0, le=1000)
    loss_start: float
    loss_end: float
    device: str = Field(min_length=1, max_length=24)
    torch_version: str = Field(min_length=1, max_length=32)
    duration_ms: float = Field(ge=0, le=600_000)
    parameter_count: int | None = Field(default=None, ge=0, le=100_000_000_000)


class RemoteJobProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    progress: int = Field(ge=0, le=100)
    message: str = Field(default="", max_length=200)


class RemoteJobResultRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["completed", "failed", "cancelled"]
    result: dict[str, Any] | None = None
    error_code: str | None = Field(default=None, max_length=64)
    error_message: str | None = Field(default=None, max_length=300)


class RemoteJobResponse(BaseModel):
    id: str
    worker_id: str
    kind: RemoteJobKind
    status: RemoteJobStatus
    progress: int
    progress_message: str
    result: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    cancel_requested: bool
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None


class RemoteJobListResponse(BaseModel):
    items: list[RemoteJobResponse]
    total: int


class RemoteJobAssignment(BaseModel):
    id: str
    kind: RemoteJobKind
    payload: dict[str, Any]
    lease_expires_at: UtcDatetime


class PairingCodeResponse(BaseModel):
    worker_id: str
    name: str
    status: WorkerStatus
    enrollment_token: str
    enrollment_expires_at: UtcDatetime
    message: str


class WorkerCompatibilityItem(BaseModel):
    worker_id: str
    name: str
    display_name: str
    status: WorkerStatus
    environment: WorkerEnvironment
    online: bool
    compatible: bool
    reasons: list[str]
    cpu_count: int | None
    ram_total_mb: int | None
    ram_free_mb: int | None
    gpu_count: int
    vram_total_mb: int | None
    vram_free_mb: int | None
    cuda_available: bool
    torch_installed: bool
    torch_version: str | None
    worker_version: str | None
    last_heartbeat_at: UtcDatetime | None


class WorkerCompatibilityResponse(BaseModel):
    items: list[WorkerCompatibilityItem]
    total: int
