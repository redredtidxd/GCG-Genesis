from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import UtcDatetime


class DriveStatusResponse(BaseModel):
    configured: bool
    connected: bool
    account_email: str | None = None
    scope: str | None = None
    scope_requested: str = ""
    redirect_uri: str
    redirect_uri_https: bool
    https_required: bool
    missing_config: list[str] = Field(default_factory=list)
    hint: str | None = None
    connected_at: UtcDatetime | None = None


class DriveConnectResponse(BaseModel):
    authorization_url: str
    expires_in_minutes: int
    scope: str


class DriveFileItem(BaseModel):
    id: str
    name: str
    kind: Literal["folder", "model", "tokenizer", "config", "dataset", "other"]
    format: str
    mime_type: str
    size_bytes: int | None = None
    modified_time: str | None = None
    is_folder: bool = False
    import_status: Literal["not_imported", "imported", "failed"] = "not_imported"
    import_id: str | None = None
    imported_resource_type: str | None = None
    imported_resource_id: str | None = None


class DriveFileListResponse(BaseModel):
    items: list[DriveFileItem]
    folder_id: str | None = None
    next_page_token: str | None = None
    supported_formats: list[str] = Field(default_factory=list)
    total: int


class DriveImportRequest(BaseModel):
    file_id: str = Field(min_length=1, max_length=255)
    project_id: str | None = Field(default=None, max_length=64)
    dataset_id: str | None = Field(default=None, max_length=64)
    dataset_version: str | None = Field(default=None, max_length=24)
    text_field: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)
    model_name: str | None = Field(default=None, max_length=80)
    model_identifier: str | None = Field(default=None, max_length=80)
    model_series: str = Field(default="U", max_length=16)
    version: str = Field(default="v0.1", max_length=24)
    description: str = Field(default="", max_length=500)


class DriveImportResponse(BaseModel):
    id: str
    drive_file_id: str
    file_name: str
    mime_type: str
    size_bytes: int | None = None
    model_format: str
    status: Literal["imported", "failed"]
    resource_type: str | None = None
    resource_id: str | None = None
    artifact_sha256: str | None = None
    message: str = ""
    created_at: UtcDatetime
    updated_at: UtcDatetime


class DriveImportListResponse(BaseModel):
    items: list[DriveImportResponse]
    total: int
