import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, ValidationInfo

from app.schemas.common import UtcDatetime
from app.schemas.project import clean_description, clean_identifier

ModelSeries = Literal["U", "D", "N", "custom"]
ModelStatus = Literal["active", "archived"]
ModelArchitecture = Literal["decoder_only_transformer"]
TokenizerKind = Literal["bpe", "unigram", "wordpiece", "byte"]

_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def clean_model_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Model name is required.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValueError("Model name must be 2 to 80 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise ValueError("Model name cannot contain control characters.")
    return cleaned


def clean_version(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Version is required.")
    cleaned = value.strip()
    if len(cleaned) < 1 or len(cleaned) > 24:
        raise ValueError("Version must be 1 to 24 characters.")
    if not _VERSION_RE.fullmatch(cleaned):
        raise ValueError("Version can use letters, numbers, dots, hyphens, and underscores. Start with a letter or number.")
    return cleaned


class TokenizerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: TokenizerKind = "bpe"
    vocab_size: int = Field(ge=2, le=1_000_000)


class ModelConfig(BaseModel):
    """Validated decoder-only Transformer definition.

    Unknown fields are rejected. Every numeric bound and cross-field rule below is
    enforced before a version is stored, and the parameter estimate uses only these
    stored values.
    """

    model_config = ConfigDict(extra="forbid")

    architecture: ModelArchitecture = "decoder_only_transformer"
    hidden_size: int = Field(ge=8, le=16384)
    num_layers: int = Field(ge=1, le=256)
    attention_heads: int = Field(ge=1, le=512)
    num_kv_heads: int | None = Field(default=None, ge=1, le=512)
    feed_forward_size: int = Field(ge=8, le=131072)
    context_length: int = Field(ge=1, le=1_048_576)
    vocab_size: int = Field(ge=2, le=1_000_000)
    positional_encoding: Literal["rope", "learned"] = "rope"
    norm: Literal["rmsnorm", "layernorm"] = "rmsnorm"
    activation: Literal["swiglu", "gelu"] = "swiglu"
    tie_embeddings: bool = True
    bias: bool = False
    dropout: float = Field(default=0.0, ge=0.0, le=0.5)
    tokenizer: TokenizerConfig

    @field_validator("attention_heads")
    @classmethod
    def validate_attention_heads(cls, value: int, info: ValidationInfo) -> int:
        hidden_size = info.data.get("hidden_size")
        if hidden_size is not None and hidden_size % value != 0:
            raise ValueError("attention_heads must divide hidden_size evenly.")
        return value

    @field_validator("num_kv_heads")
    @classmethod
    def validate_kv_heads(cls, value: int | None, info: ValidationInfo) -> int | None:
        if value is None:
            return value
        heads = info.data.get("attention_heads")
        if heads is not None and (value > heads or heads % value != 0):
            raise ValueError("num_kv_heads must divide attention_heads evenly and cannot exceed it.")
        return value

    @field_validator("tokenizer")
    @classmethod
    def validate_tokenizer(cls, value: TokenizerConfig, info: ValidationInfo) -> TokenizerConfig:
        vocab_size = info.data.get("vocab_size")
        if vocab_size is not None and value.vocab_size > vocab_size:
            raise ValueError("Tokenizer vocabulary size cannot exceed the model vocabulary size.")
        return value


class ParamBreakdown(BaseModel):
    embedding: int
    attention: int
    feed_forward: int
    norm: int
    output_head: int
    total: int


class ModelCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)
    name: str
    identifier: str
    series: ModelSeries = "U"
    description: str = ""

    @field_validator("project_id", mode="before")
    @classmethod
    def validate_project_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_model_name(value)

    @field_validator("identifier", mode="before")
    @classmethod
    def validate_identifier(cls, value: object) -> str:
        return clean_identifier(value)

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: object) -> str:
        return clean_description(value)


class ModelUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    status: ModelStatus | None = None

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> object:
        return None if value is None else clean_model_name(value)

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: object) -> object:
        return None if value is None else clean_description(value)

    @model_validator(mode="after")
    def require_a_change(self) -> "ModelUpdate":
        if not self.model_dump(exclude_unset=True, exclude_none=True):
            raise ValueError("Provide at least one field to update.")
        return self


class ModelVersionCreate(BaseModel):
    version: str
    config: ModelConfig
    tokenizer_id: str | None = None

    @field_validator("version", mode="before")
    @classmethod
    def validate_version(cls, value: object) -> str:
        return clean_version(value)

    @field_validator("tokenizer_id", mode="before")
    @classmethod
    def validate_tokenizer_id(cls, value: object) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


class ModelImportRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)
    name: str
    identifier: str
    series: ModelSeries = "U"
    description: str = ""
    version: str = "v0.1"
    config: ModelConfig
    tokenizer_id: str | None = None

    @field_validator("tokenizer_id", mode="before")
    @classmethod
    def validate_tokenizer_id(cls, value: object) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("project_id", mode="before")
    @classmethod
    def validate_project_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_model_name(value)

    @field_validator("identifier", mode="before")
    @classmethod
    def validate_identifier(cls, value: object) -> str:
        return clean_identifier(value)

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, value: object) -> str:
        return clean_description(value)

    @field_validator("version", mode="before")
    @classmethod
    def validate_version(cls, value: object) -> str:
        return clean_version(value)


class ModelVersionSummary(BaseModel):
    id: str
    version: str
    param_count: int
    created_at: UtcDatetime


class ModelTokenizerReference(BaseModel):
    id: str
    name: str
    identifier: str
    version: str
    algorithm: TokenizerKind
    vocab_size: int
    actual_vocab_size: int | None
    artifact_sha256: str | None


class ModelVersionResponse(BaseModel):
    id: str
    model_id: str
    version: str
    config: ModelConfig
    param_count: int
    param_breakdown: ParamBreakdown
    tokenizer_id: str | None = None
    tokenizer: ModelTokenizerReference | None = None
    created_at: UtcDatetime


class ModelSummary(BaseModel):
    id: str
    project_id: str
    project_name: str
    name: str
    identifier: str
    series: ModelSeries
    description: str
    status: ModelStatus
    version_count: int
    latest_version: ModelVersionSummary | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ModelDetailResponse(ModelSummary):
    versions: list[ModelVersionResponse]


class ModelListResponse(BaseModel):
    items: list[ModelSummary]
    total: int
    limit: int
    offset: int


class ModelExportResponse(BaseModel):
    format: Literal["genesis.model.v1"] = "genesis.model.v1"
    name: str
    identifier: str
    series: ModelSeries
    description: str
    version: str
    config: ModelConfig
