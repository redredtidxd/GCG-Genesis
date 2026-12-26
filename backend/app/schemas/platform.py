from typing import Literal

from pydantic import BaseModel

from app.schemas.common import UtcDatetime

JobState = Literal[
    "queued",
    "preparing",
    "running",
    "validating",
    "cancelling",
    "interrupted",
    "completed",
    "failed",
    "cancelled",
]


class AuditEventResponse(BaseModel):
    id: str
    actor_id: str
    actor_name: str
    action: str
    resource_type: str
    resource_id: str
    summary: str
    details: dict | None = None
    created_at: UtcDatetime


class AuditListResponse(BaseModel):
    items: list[AuditEventResponse]
    total: int
    limit: int
    offset: int


class StorageUsage(BaseModel):
    used_bytes: int
    limit_bytes: int
    artifacts: int
    kinds: dict[str, int]


class ResourceLimits(BaseModel):
    max_upload_bytes: int
    max_storage_bytes: int
    max_dataset_records: int
    max_record_chars: int


class ResourceCounts(BaseModel):
    models: int
    model_versions: int
    datasets: int
    dataset_versions: int
    dataset_records: int
    jobs_total: int
    jobs_active: int


class ResourceSummaryResponse(BaseModel):
    storage: StorageUsage
    limits: ResourceLimits
    counts: ResourceCounts


class JobResponse(BaseModel):
    id: str
    project_id: str
    project_name: str
    kind: str
    title: str
    state: JobState
    params: dict | None = None
    result: dict | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: UtcDatetime
    started_at: UtcDatetime | None = None
    finished_at: UtcDatetime | None = None


class JobListResponse(BaseModel):
    items: list[JobResponse]
    total: int
    limit: int
    offset: int
