from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import UtcDatetime

PipelineStatus = Literal[
    "queued", "running", "cancelling", "interrupted", "cancelled", "completed", "failed"
]
PipelineSplit = Literal["train", "validation", "test"]
DuplicatePolicy = Literal["exclude", "include", "fail"]
DocumentPolicy = Literal["skip", "fail"]
ErrorPolicy = Literal["skip", "fail"]
NormalizationName = Literal["none", "nfc", "nfd", "nfkc", "nfkd"]
TruncationPolicy = Literal["truncate_end", "truncate_start", "skip", "fail"]
PaddingPolicy = Literal["none", "max_length"]
DocumentSeparator = Literal["none", "eos"]

_TOKEN_CONTROL = re.compile(r"[\x00-\x20\x7f]")
SEED_MAX = 2_147_483_647


def _clean_token(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a token string.")
    if not value or len(value) > 64:
        raise ValueError(f"{field_name} must be 1 to 64 characters.")
    if _TOKEN_CONTROL.search(value):
        raise ValueError(f"{field_name} cannot contain whitespace or control characters.")
    return value


class DatasetPipelineConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_size: int = Field(default=64, ge=1, le=512)
    seed: int = Field(default=42, ge=0, le=SEED_MAX)
    train_percent: int = Field(default=90, ge=0, le=100)
    validation_percent: int = Field(default=5, ge=0, le=100)
    test_percent: int = Field(default=5, ge=0, le=100)
    duplicate_policy: DuplicatePolicy = "exclude"

    normalization: NormalizationName = "none"
    lowercase: bool = False
    collapse_whitespace: bool = True
    empty_policy: DocumentPolicy = "skip"
    invalid_policy: DocumentPolicy = "skip"
    error_policy: ErrorPolicy = "skip"

    shuffle: bool = True
    shuffle_seed: int = Field(default=42, ge=0, le=SEED_MAX)

    sequence_length: int = Field(default=128, ge=2, le=32768)
    truncation: TruncationPolicy = "truncate_end"
    padding: PaddingPolicy = "none"
    packing: bool = False
    document_separator: DocumentSeparator = "eos"
    add_bos: bool = False
    add_eos: bool = False
    bos_token: str | None = None
    eos_token: str | None = None
    pad_token: str | None = None

    @field_validator("bos_token", mode="before")
    @classmethod
    def validate_bos_token(cls, value: object) -> str | None:
        return _clean_token(value, "bos_token")

    @field_validator("eos_token", mode="before")
    @classmethod
    def validate_eos_token(cls, value: object) -> str | None:
        return _clean_token(value, "eos_token")

    @field_validator("pad_token", mode="before")
    @classmethod
    def validate_pad_token(cls, value: object) -> str | None:
        return _clean_token(value, "pad_token")

    @field_validator("train_percent")
    @classmethod
    def require_train_split(cls, value: int) -> int:
        if value < 1:
            raise ValueError("Give the training split at least 1 percent.")
        return value

    @model_validator(mode="after")
    def validate_config(self) -> "DatasetPipelineConfig":
        if self.train_percent + self.validation_percent + self.test_percent != 100:
            raise ValueError("Split percentages must add up to 100.")
        if self.add_bos and not self.bos_token:
            raise ValueError("add_bos requires bos_token.")
        if self.add_eos and not self.eos_token:
            raise ValueError("add_eos requires eos_token.")
        if self.padding == "max_length" and not self.pad_token:
            raise ValueError("Padding to max_length requires pad_token.")
        if self.packing and self.document_separator == "eos" and not self.eos_token:
            raise ValueError("Packing with the eos document separator requires eos_token.")
        special_slots = int(self.add_bos) + int(self.add_eos)
        if self.sequence_length <= special_slots:
            raise ValueError("Sequence length must leave room for at least one content token.")
        return self


class DatasetPipelineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tokenizer_id: str = Field(min_length=1, max_length=64)
    config: DatasetPipelineConfig = Field(default_factory=DatasetPipelineConfig)

    @field_validator("tokenizer_id", mode="before")
    @classmethod
    def clean_tokenizer_id(cls, value: object) -> str:
        return value.strip() if isinstance(value, str) else ""


class PipelineSplitStats(BaseModel):
    documents: int = 0
    sequences: int = 0
    tokens: int = 0
    padded_tokens: int = 0
    truncated_documents: int = 0


class DatasetPipelineArtifact(BaseModel):
    id: str
    format: str
    filename: str
    sha256: str
    size_bytes: int
    media_type: str
    created_at: UtcDatetime


class DatasetPipelineRunResponse(BaseModel):
    id: str
    dataset_id: str
    dataset_version_id: str
    dataset_version: str
    project_id: str
    tokenizer_id: str
    tokenizer_name: str
    tokenizer_identifier: str
    tokenizer_version: str
    tokenizer_algorithm: str
    job_id: str
    run_number: int
    status: PipelineStatus
    config_hash: str
    processing_config: dict
    batch_size: int
    sequence_length: int
    cursor: int
    selected_documents: int
    processed_documents: int
    failed_documents: int
    remaining_documents: int
    skipped_duplicate_documents: int
    processed_batches: int
    total_batches: int | None
    progress_percent: float
    sequence_count: int | None
    total_tokens: int | None
    total_padded_tokens: int | None
    split_stats: dict[str, PipelineSplitStats] | None
    artifact: DatasetPipelineArtifact | None
    result_metadata: dict | None
    error_code: str | None
    error_message: str | None
    cancel_requested: bool
    can_cancel: bool
    can_resume: bool
    attempt_count: int
    resumed_count: int
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None
    updated_at: UtcDatetime


class DatasetPipelineRunListResponse(BaseModel):
    items: list[DatasetPipelineRunResponse]
    total: int


class PipelineSequenceResponse(BaseModel):
    sequence_index: int
    split: PipelineSplit
    document_ids: list[int]
    input_ids: list[int]
    attention_mask: list[int]
    token_count: int
    padded_tokens: int
    truncated: bool


class PipelineSequenceListResponse(BaseModel):
    run_id: str
    artifact_sha256: str
    artifact_format: str
    checksum_valid: bool
    split: PipelineSplit | None = None
    items: list[PipelineSequenceResponse]
    total: int
    limit: int
    offset: int
