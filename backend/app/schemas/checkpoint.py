from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import UtcDatetime

CheckpointType = Literal["full", "weights_only"]
CheckpointTrigger = Literal["interval", "manual", "best", "final"]
CheckpointVerificationStatus = Literal["pending", "verified", "failed"]


class ManualCheckpointRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checkpoint_type: CheckpointType = "full"


class ManualCheckpointRequestResponse(BaseModel):
    training_job_id: str
    requested: bool
    checkpoint_type: CheckpointType
    message: str


class CheckpointResponse(BaseModel):
    id: str
    project_id: str
    training_job_id: str
    model_id: str
    model_version_id: str
    checkpoint_type: CheckpointType
    trigger: CheckpointTrigger
    is_latest: bool
    is_best: bool
    pinned: bool
    pinned_at: UtcDatetime | None
    step: int
    epoch: int
    tokens_processed: int
    train_loss: float | None
    validation_loss: float | None
    best_validation_loss: float | None
    config_hash: str
    strategy: str
    precision: str
    device: str
    resumable: bool
    format_version: str
    contract_version: str
    manifest_hash: str
    artifact_sha256: str
    size_bytes: int
    weights_sha256: str
    weights_size_bytes: int
    state_sha256: str | None
    state_size_bytes: int | None
    verification_status: CheckpointVerificationStatus
    last_verified_at: UtcDatetime | None
    verification_error: str | None
    in_use: bool
    can_resume: bool
    can_load_weights: bool
    resume_blockers: list[str]
    compatibility_warnings: list[str]
    created_at: UtcDatetime
    updated_at: UtcDatetime


class CheckpointDetailResponse(CheckpointResponse):
    manifest: dict[str, Any]


class CheckpointListResponse(BaseModel):
    items: list[CheckpointResponse]
    total: int
    limit: int
    offset: int


class CheckpointPinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pinned: bool


class CheckpointStorageResponse(BaseModel):
    used_bytes: int
    checkpoint_count: int
    pinned_count: int
    resumable_count: int
    latest_count: int
    failed_verification_count: int
    by_type: dict[str, dict[str, int]] = Field(default_factory=dict)
    limit_bytes: int
    remaining_bytes: int
    over_limit: bool
    active_resume_references: int


class CheckpointResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["full", "weights_only"] = "full"
    model_version_id: str | None = Field(default=None, min_length=1, max_length=64)
