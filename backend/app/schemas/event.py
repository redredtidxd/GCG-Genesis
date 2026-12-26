from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import UtcDatetime


class JobEventResponse(BaseModel):
    id: int
    project_id: str | None
    training_job_id: str | None
    evaluation_run_id: str | None
    job_id: str | None
    worker_id: str | None
    event_type: str
    summary: str
    details: dict[str, Any] | None
    created_at: UtcDatetime


class JobEventListResponse(BaseModel):
    items: list[JobEventResponse]
    next_cursor: int
    has_more: bool
    limit: int


class JobEventCreate(BaseModel):
    """Internal shape for event emission helpers."""

    event_type: str = Field(min_length=1, max_length=48)
    summary: str = Field(min_length=1, max_length=300)
    details: dict[str, Any] | None = None
