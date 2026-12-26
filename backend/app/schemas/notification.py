from pydantic import BaseModel, ConfigDict, model_validator

from app.schemas.common import UtcDatetime


class NotificationResponse(BaseModel):
    id: str
    environment_id: str | None
    event_type: str
    category: str
    title: str
    body: str
    severity: str
    resource_type: str | None
    resource_id: str | None
    read_at: UtcDatetime | None
    created_at: UtcDatetime


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_count: int
    limit: int
    offset: int


class NotificationReadAllResponse(BaseModel):
    updated: int
    unread_count: int


class NotificationPreferencesResponse(BaseModel):
    gpu_available: bool
    gpu_unavailable: bool
    session_disconnected: bool
    environment_recovered: bool
    runtime_terminated: bool
    job_interrupted: bool
    job_eligible: bool
    hardware_changed: bool
    updated_at: UtcDatetime | None = None


class NotificationPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gpu_available: bool | None = None
    gpu_unavailable: bool | None = None
    session_disconnected: bool | None = None
    environment_recovered: bool | None = None
    runtime_terminated: bool | None = None
    job_interrupted: bool | None = None
    job_eligible: bool | None = None
    hardware_changed: bool | None = None

    @model_validator(mode="after")
    def require_at_least_one(self) -> "NotificationPreferencesUpdate":
        if not self.model_dump(exclude_unset=True, exclude_none=True):
            raise ValueError("Provide at least one notification preference to update.")
        return self
