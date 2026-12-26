import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import UtcDatetime
from app.schemas.project import clean_description, clean_identifier
from app.schemas.model import clean_version

DatasetStatus = Literal["active", "archived"]
DatasetFormat = Literal["txt", "jsonl", "csv", "json"]
RecordSplit = Literal["train", "validation", "test"]

TEXT_FIELD_MAX_LENGTH = 80
NOTES_MAX_LENGTH = 2000
_BAD_FIELD_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def clean_dataset_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Dataset name is required.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValueError("Dataset name must be 2 to 80 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise ValueError("Dataset name cannot contain control characters.")
    return cleaned


def clean_text_field(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Text field must be a string.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > TEXT_FIELD_MAX_LENGTH:
        raise ValueError(f"Text field must be {TEXT_FIELD_MAX_LENGTH} characters or fewer.")
    if _BAD_FIELD_CHARS.search(cleaned):
        raise ValueError("Text field cannot contain control characters.")
    return cleaned


def clean_notes(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("Notes must be text.")
    cleaned = value.strip()
    if len(cleaned) > NOTES_MAX_LENGTH:
        raise ValueError(f"Notes must be {NOTES_MAX_LENGTH} characters or fewer.")
    return cleaned


class DatasetCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)
    name: str
    identifier: str
    description: str = ""

    @field_validator("project_id", mode="before")
    @classmethod
    def validate_project_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_dataset_name(value)

    @field_validator("identifier", mode="before")
    @classmethod
    def validate_identifier(cls, value: object) -> str:
        return clean_identifier(value)

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: object) -> str:
        return clean_description(value)


class DatasetUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    status: DatasetStatus | None = None

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> object:
        return None if value is None else clean_dataset_name(value)

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: object) -> object:
        return None if value is None else clean_description(value)

    @model_validator(mode="after")
    def require_a_change(self) -> "DatasetUpdate":
        if not self.model_dump(exclude_unset=True, exclude_none=True):
            raise ValueError("Provide at least one field to update.")
        return self


class DatasetIssue(BaseModel):
    line: int
    reason: str


class SplitRatios(BaseModel):
    train: int
    validation: int
    test: int


class SplitCounts(BaseModel):
    train: int
    validation: int
    test: int


class SplitManifest(BaseModel):
    algorithm: Literal["sha256-bucket-v1"] = "sha256-bucket-v1"
    seed: int
    ratios: SplitRatios
    counts: SplitCounts
    duplicates_excluded: bool = True
    source_sha256: str


class DatasetVersionResponse(BaseModel):
    id: str
    dataset_id: str
    version: str
    format: DatasetFormat
    source_filename: str
    text_field: str | None
    notes: str
    byte_size: int
    sha256: str
    encoding: str
    record_count: int
    unique_count: int
    duplicate_count: int
    malformed_count: int
    empty_count: int
    char_count: int
    token_count: None = None
    train_count: int = 0
    validation_count: int = 0
    test_count: int = 0
    issues: list[DatasetIssue]
    split: SplitManifest | None = None
    split_created_at: UtcDatetime | None = None
    created_at: UtcDatetime


class DatasetVersionSummary(BaseModel):
    id: str
    version: str
    format: DatasetFormat
    record_count: int
    duplicate_count: int
    malformed_count: int
    has_split: bool
    created_at: UtcDatetime


class DatasetSummary(BaseModel):
    id: str
    project_id: str
    project_name: str
    name: str
    identifier: str
    description: str
    status: DatasetStatus
    version_count: int
    latest_version: DatasetVersionSummary | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class DatasetDetailResponse(DatasetSummary):
    versions: list[DatasetVersionResponse]


class DatasetListResponse(BaseModel):
    items: list[DatasetSummary]
    total: int
    limit: int
    offset: int


class DatasetRecordResponse(BaseModel):
    record_index: int
    line_no: int
    split: RecordSplit | None
    text: str
    char_count: int
    is_duplicate: bool


class DatasetRecordListResponse(BaseModel):
    items: list[DatasetRecordResponse]
    total: int
    limit: int
    offset: int


class DatasetSplitRequest(BaseModel):
    seed: int = Field(ge=0, le=2_147_483_647)
    train_percent: int = Field(ge=0, le=100)
    validation_percent: int = Field(ge=0, le=100)
    test_percent: int = Field(ge=0, le=100)

    @field_validator("train_percent")
    @classmethod
    def require_train_split(cls, value: int) -> int:
        if value < 1:
            raise ValueError("Give the training split at least 1 percent.")
        return value

    @model_validator(mode="after")
    def require_full_split(self) -> "DatasetSplitRequest":
        if self.train_percent + self.validation_percent + self.test_percent != 100:
            raise ValueError("Split percentages must add up to 100.")
        return self


def validate_version_label(value: object) -> str:
    try:
        return clean_version(value)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
