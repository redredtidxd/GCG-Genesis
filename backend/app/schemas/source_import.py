from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import UtcDatetime


class SourceScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=64)
    source_path: str | None = Field(default=None, max_length=1024)
    provider: str = Field(default="unexus", max_length=24)
    project_identifier: str | None = Field(default=None, max_length=80)

    @field_validator("project_id", mode="before")
    @classmethod
    def clean_project_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""

    @field_validator("provider", mode="before")
    @classmethod
    def clean_provider(cls, value: object) -> str:
        raw = str(value or "unexus").strip().lower()
        cleaned = "".join(ch for ch in raw if ch.isalnum() or ch in "-_")
        if not cleaned or len(cleaned) > 24:
            raise ValueError("provider must be 1 to 24 letters, digits, hyphens, or underscores.")
        return cleaned

    @field_validator("source_path", mode="before")
    @classmethod
    def clean_source_path(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @field_validator("project_identifier", mode="before")
    @classmethod
    def clean_project_identifier(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text[:80] or None


class SourceImportSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    import_architecture: bool = True
    import_tokenizer: bool = True
    import_datasets: bool = True
    import_weights: bool = True
    import_checkpoints: bool = True
    import_training_history: bool = True
    model_name: str | None = Field(default=None, max_length=80)
    model_identifier: str | None = Field(default=None, max_length=40)
    model_version: str | None = Field(default=None, max_length=24)
    dataset_identifiers: list[str] | None = None

    @field_validator("model_name", "model_identifier", "model_version", mode="before")
    @classmethod
    def clean_optional_text(cls, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None


class SourceImportExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool = False
    selection: SourceImportSelection = Field(default_factory=SourceImportSelection)


class ImportedCheckpointResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str = Field(min_length=1, max_length=64)
    mode: str = "full"

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, value: str) -> str:
        if value not in ("full", "weights_only"):
            raise ValueError("mode must be full or weights_only.")
        return value


class ImportedResourceResponse(BaseModel):
    id: str
    import_id: str
    project_id: str
    provider: str
    resource_type: str
    resource_id: str
    original_project_identifier: str
    source_directory_id: str
    source_label: str
    source_relative_path: str
    source_sha256: str | None
    importer_version: str
    verification_status: str
    warnings: list[str]
    details: dict[str, Any]
    created_at: UtcDatetime


class SourceImportResponse(BaseModel):
    id: str
    project_id: str
    provider: str
    original_project_identifier: str
    source_label: str
    source_directory_id: str
    source_dir: str
    source_kind: str
    importer_version: str
    status: str
    inventory: list[dict[str, Any]]
    rejected_entries: list[dict[str, Any]]
    preview: dict[str, Any]
    selection: dict[str, Any]
    report: dict[str, Any]
    warnings: list[str]
    error_code: str | None
    error_message: str | None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    completed_at: UtcDatetime | None


class SourceImportListResponse(BaseModel):
    items: list[SourceImportResponse]
    total: int
    limit: int
    offset: int


class ImportedResourceListResponse(BaseModel):
    items: list[ImportedResourceResponse]
    total: int
    limit: int
    offset: int


class SourceStatusResponse(BaseModel):
    source_configured: bool
    provider: str
    source_dir: str | None
    source_label: str | None
    source_available: bool
    message: str


class ProviderProfileResponse(BaseModel):
    provider: str
    importer_version: str
    documented_profile: dict[str, Any] | None
    supported_dataset_formats: list[str]
    parquet_supported: bool
    note: str


class UnexusProjectResponse(BaseModel):
    project_id: str
    project_name: str
    project_identifier: str
    source: dict[str, Any]
    imports: list[SourceImportResponse]
    resources: list[ImportedResourceResponse]
    models: list[dict[str, Any]]
    tokenizers: list[dict[str, Any]]
    datasets: list[dict[str, Any]]
    weights: list[dict[str, Any]]
    checkpoints: list[dict[str, Any]]
    training_history: list[dict[str, Any]]
    validation_metrics: dict[str, Any]
    provenance: list[dict[str, Any]]
    verification: dict[str, Any]
    compatibility_warnings: list[str]
    architecture: dict[str, Any] | None
    tokenizer: dict[str, Any] | None
    limitations: list[str]
