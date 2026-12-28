from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import UtcDatetime

ComputeProvider = Literal[
    "colab",
    "kaggle",
    "runpod",
    "vast_ai",
    "lambda_labs",
    "paperspace",
    "lightning_ai",
    "custom",
    "local",
    "remote_linux",
]
EnvironmentStatus = Literal["pending", "connected", "disconnected", "revoked"]
RuntimeStatus = Literal["unknown", "active", "terminated"]
WorkloadKind = Literal["unknown", "idle", "genesis_job", "external"]
GpuStatus = Literal["available", "occupied", "unknown"]


def clean_environment_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Environment name is required.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValueError("Environment name must be 2 to 80 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise ValueError("Environment name cannot contain control characters.")
    return cleaned


class ComputeEnvironmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    provider: ComputeProvider

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_environment_name(value)


class AgentPairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pairing_code: str = Field(min_length=8, max_length=128)
    agent_version: str = Field(default="unknown", min_length=1, max_length=40)


class AgentPairResponse(BaseModel):
    environment_id: str
    environment_name: str
    agent_token: str
    token_expires_at: UtcDatetime
    token_ttl_seconds: int
    heartbeat_interval_seconds: int
    message: str


class GpuHeartbeatItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_index: int = Field(ge=0, le=15)
    name: str = Field(min_length=1, max_length=120)
    memory_total_mb: int = Field(ge=128, le=1_048_576)
    memory_used_mb: int | None = Field(default=None, ge=0, le=1_048_576)
    utilization_percent: float | None = Field(default=None, ge=0.0, le=100.0)

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
                raise ValueError("GPU name cannot contain control characters.")
            return cleaned
        return value

    @model_validator(mode="after")
    def validate_memory(self) -> "GpuHeartbeatItem":
        if self.memory_used_mb is not None and self.memory_used_mb > self.memory_total_mb:
            raise ValueError("memory_used_mb cannot exceed memory_total_mb.")
        return self


class AgentWorkloadReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: WorkloadKind = "unknown"
    job_id: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_job(self) -> "AgentWorkloadReport":
        if self.kind != "genesis_job" and self.job_id is not None:
            raise ValueError("job_id is only valid when workload.kind is 'genesis_job'.")
        return self


class AgentHeartbeatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_version: str = Field(default="unknown", min_length=1, max_length=40)
    runtime_status: Literal["active", "terminated"] = "active"
    workload: AgentWorkloadReport = Field(default_factory=AgentWorkloadReport)
    gpus: list[GpuHeartbeatItem] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def validate_unique_devices(self) -> "AgentHeartbeatRequest":
        indexes = [gpu.device_index for gpu in self.gpus]
        if len(indexes) != len(set(indexes)):
            raise ValueError("gpus contains duplicate device_index values.")
        return self


class AgentHeartbeatResponse(BaseModel):
    ok: Literal[True] = True
    environment_id: str
    environment_status: EnvironmentStatus
    runtime_status: RuntimeStatus
    server_time: UtcDatetime
    next_heartbeat_seconds: int


class AgentDisconnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="agent_stopped", min_length=1, max_length=120)
    runtime_status: Literal["terminated", "active"] = "terminated"


class AgentDisconnectResponse(BaseModel):
    ok: Literal[True] = True
    environment_id: str
    environment_status: EnvironmentStatus
    server_time: UtcDatetime


class GpuDeviceResponse(BaseModel):
    device_index: int
    name: str
    memory_total_mb: int
    memory_used_mb: int | None
    free_memory_mb: int | None
    utilization_percent: float | None
    present: bool
    status: GpuStatus
    last_seen_at: UtcDatetime | None


class WorkloadResponse(BaseModel):
    kind: WorkloadKind
    job_id: str | None


class EligibleJobResponse(BaseModel):
    job_id: str
    title: str
    project_id: str
    project_name: str
    state: str
    eligible: bool
    reasons: list[str]
    required_memory_mb: int | None
    compatible_gpu_indexes: list[int]


class ComputeEnvironmentResponse(BaseModel):
    id: str
    name: str
    provider: ComputeProvider
    status: EnvironmentStatus
    runtime_status: RuntimeStatus
    workload: WorkloadResponse
    agent_version: str | None
    last_heartbeat_at: UtcDatetime | None
    heartbeat_age_seconds: int | None
    heartbeat_timeout_seconds: int
    stale: bool
    gpus: list[GpuDeviceResponse]
    eligible_jobs: list[EligibleJobResponse]
    connected_at: UtcDatetime | None
    revoked_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ComputeEnvironmentListResponse(BaseModel):
    items: list[ComputeEnvironmentResponse]
    total: int


class PairingCodeResponse(BaseModel):
    environment: ComputeEnvironmentResponse
    pairing_code: str
    pairing_expires_at: UtcDatetime
    pairing_code_ttl_minutes: int
    message: str


class ComputeSummaryResponse(BaseModel):
    environments_total: int
    environments_connected: int
    environments_disconnected: int
    environments_pending: int
    environments_revoked: int
    gpus_total: int
    gpus_available: int
    queued_training_jobs: int
    eligible_jobs: int
    generated_at: UtcDatetime


class ComputeEventResponse(BaseModel):
    id: str
    environment_id: str
    device_index: int | None
    event_type: str
    summary: str
    details: dict | None
    created_at: UtcDatetime


class ComputeEventListResponse(BaseModel):
    items: list[ComputeEventResponse]
    total: int


class AgentDatasetItem(BaseModel):
    dataset_id: str
    dataset_name: str
    dataset_identifier: str
    version_id: str
    version: str
    format: str
    source_filename: str
    byte_size: int
    sha256: str
    record_count: int
    created_at: UtcDatetime


class AgentDatasetListResponse(BaseModel):
    items: list[AgentDatasetItem]
    total: int
