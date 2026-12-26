from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.engine.tokenizers.base import SUPPORTED_ALGORITHMS
from app.schemas.common import UtcDatetime
from app.schemas.model import clean_version
from app.schemas.project import clean_identifier

TokenizerAlgorithm = Literal["bpe", "wordpiece", "unigram"]
TokenizerStatus = Literal["queued", "training", "ready", "failed"]
TokenizerSource = Literal["trained", "imported"]
TokenizerNormalizer = Literal[
    "none", "nfc", "nfd", "nfkc", "nfkd", "lowercase", "nfc_lowercase", "nfkc_lowercase"
]
TokenizerPreTokenizer = Literal["byte_level", "whitespace", "bert", "metaspace"]
TokenizerDecoder = Literal["none", "byte_level", "wordpiece", "metaspace", "bpe"]
CorpusSplit = Literal["train", "validation", "test"]
DatasetTokenizationStatus = Literal["queued", "running", "completed", "failed"]

ALGORITHM_PRE_TOKENIZERS = {
    "bpe": ("byte_level", "whitespace"),
    "wordpiece": ("bert", "whitespace"),
    "unigram": ("metaspace", "whitespace"),
}
ALGORITHM_DECODERS = {
    "bpe": ("byte_level", "bpe", "none"),
    "wordpiece": ("wordpiece", "none"),
    "unigram": ("metaspace", "none"),
}
ALGORITHM_DEFAULTS = {
    "bpe": {"normalizer": "none", "pre_tokenizer": "byte_level", "decoder": "byte_level"},
    "wordpiece": {"normalizer": "nfkc_lowercase", "pre_tokenizer": "bert", "decoder": "wordpiece"},
    "unigram": {"normalizer": "nfkc_lowercase", "pre_tokenizer": "metaspace", "decoder": "metaspace"},
}
ALGORITHM_DEFAULT_SPECIAL_TOKENS = {
    "bpe": ["<unk>"],
    "wordpiece": ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"],
    "unigram": ["<unk>"],
}

_TOKEN_CONTROL = re.compile(r"[\x00-\x20\x7f]")
_LANGUAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,31}$")


def clean_tokenizer_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Tokenizer name is required.")
    cleaned = value.strip()
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValueError("Tokenizer name must be 2 to 80 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise ValueError("Tokenizer name cannot contain control characters.")
    return cleaned


def clean_identifier(value: object) -> str:
    try:
        return _clean_identifier(value)
    except ValueError as exc:
        raise ValueError(str(exc).replace("identifier", "tokenizer identifier")) from exc


def _clean_identifier(value: object) -> str:
    from app.schemas.project import clean_identifier as project_clean_identifier

    return project_clean_identifier(value)


def clean_special_tokens(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("Special tokens must be a list of strings.")
    if len(value) > 64:
        raise ValueError("Use no more than 64 special tokens.")
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("Each special token must be a string.")
        token = item.strip()
        if not token:
            raise ValueError("Special tokens cannot be empty.")
        if len(token) > 64:
            raise ValueError("Each special token must be 64 characters or fewer.")
        if _TOKEN_CONTROL.search(token):
            raise ValueError("Special tokens cannot contain whitespace or control characters.")
        if token in cleaned:
            raise ValueError(f"Special token '{token}' is listed more than once.")
        cleaned.append(token)
    return cleaned


def clean_languages(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("Language metadata must be a list of strings.")
    if len(value) > 12:
        raise ValueError("List no more than 12 languages.")
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("Each language must be a string.")
        language = item.strip()
        if not _LANGUAGE_RE.fullmatch(language):
            raise ValueError("Language entries use 1 to 32 letters, numbers, spaces, hyphens, or underscores.")
        if language.lower() in {entry.lower() for entry in cleaned}:
            raise ValueError(f"Language '{language}' is listed more than once.")
        cleaned.append(language)
    return cleaned


class TokenizerCorpus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_version_id: str = Field(min_length=1, max_length=64)
    split: CorpusSplit | None = None
    include_duplicates: bool = False

    @field_validator("dataset_version_id", mode="before")
    @classmethod
    def validate_version_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""


class TokenizerTrainRequest(BaseModel):
    """Validated request for a real tokenizer training run."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=64)
    name: str
    identifier: str
    version: str = "v0.1"
    algorithm: TokenizerAlgorithm = "bpe"
    vocab_size: int = Field(ge=2, le=1_000_000)
    min_frequency: int | None = Field(default=None, ge=1, le=1_000_000)
    special_tokens: list[str] = Field(default_factory=list)
    normalizer: TokenizerNormalizer | None = None
    pre_tokenizer: TokenizerPreTokenizer | None = None
    decoder: TokenizerDecoder | None = None
    language_metadata: list[str] = Field(default_factory=list)
    corpus: TokenizerCorpus

    @field_validator("project_id", mode="before")
    @classmethod
    def validate_project_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_tokenizer_name(value)

    @field_validator("identifier", mode="before")
    @classmethod
    def validate_tokenizer_identifier(cls, value: object) -> str:
        return clean_identifier(value)

    @field_validator("version", mode="before")
    @classmethod
    def validate_version(cls, value: object) -> str:
        return clean_version(value)

    @field_validator("special_tokens", mode="before")
    @classmethod
    def validate_special_tokens(cls, value: object) -> list[str]:
        return clean_special_tokens(value)

    @field_validator("language_metadata", mode="before")
    @classmethod
    def validate_languages(cls, value: object) -> list[str]:
        return clean_languages(value)

    @model_validator(mode="after")
    def resolve_algorithm_rules(self) -> "TokenizerTrainRequest":
        defaults = ALGORITHM_DEFAULTS[self.algorithm]
        if "special_tokens" not in self.model_fields_set:
            self.special_tokens = list(ALGORITHM_DEFAULT_SPECIAL_TOKENS[self.algorithm])
        if self.normalizer is None:
            self.normalizer = defaults["normalizer"]  # type: ignore[assignment]
        if self.pre_tokenizer is None:
            self.pre_tokenizer = defaults["pre_tokenizer"]  # type: ignore[assignment]
        if self.decoder is None:
            self.decoder = defaults["decoder"]  # type: ignore[assignment]

        allowed_pre = ALGORITHM_PRE_TOKENIZERS[self.algorithm]
        if self.pre_tokenizer not in allowed_pre:
            raise ValueError(
                f"Pre-tokenizer '{self.pre_tokenizer}' is not compatible with {self.algorithm}. "
                f"Choose one of: {', '.join(allowed_pre)}."
            )
        allowed_dec = ALGORITHM_DECODERS[self.algorithm]
        if self.decoder not in allowed_dec:
            raise ValueError(
                f"Decoder '{self.decoder}' is not compatible with {self.algorithm}. "
                f"Choose one of: {', '.join(allowed_dec)}."
            )
        if self.algorithm == "bpe":
            if (self.pre_tokenizer == "byte_level") != (self.decoder == "byte_level"):
                raise ValueError(
                    "Byte-level pre-tokenization requires the byte-level decoder, and the byte-level "
                    "decoder requires byte-level pre-tokenization."
                )
            if self.vocab_size <= len(self.special_tokens):
                raise ValueError("Vocabulary size must be larger than the number of special tokens.")
            if self.pre_tokenizer == "byte_level":
                minimum = 256 + len(self.special_tokens)
                if self.vocab_size < minimum:
                    raise ValueError(
                        f"Byte-level BPE needs a vocabulary size of at least {minimum:,} "
                        f"(256 byte symbols plus {len(self.special_tokens)} special tokens). "
                        "Increase vocab_size or use the whitespace pre-tokenizer."
                    )
            if self.min_frequency is None:
                self.min_frequency = 2
        elif self.algorithm == "wordpiece":
            if "[UNK]" not in self.special_tokens:
                raise ValueError("WordPiece requires the [UNK] special token.")
            if self.vocab_size <= len(self.special_tokens):
                raise ValueError("Vocabulary size must be larger than the number of special tokens.")
            if self.min_frequency is None:
                self.min_frequency = 2
        else:
            if self.min_frequency is not None:
                raise ValueError(
                    "Unigram training does not support a minimum token frequency setting."
                )
            if "<unk>" not in self.special_tokens:
                raise ValueError("Unigram requires the <unk> special token.")
            if self.vocab_size <= len(self.special_tokens):
                raise ValueError("Vocabulary size must be larger than the number of special tokens.")
        return self


class TokenizerInspectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=20_000)


class TokenizerInspectResponse(BaseModel):
    text: str
    token_ids: list[int]
    pieces: list[str]
    token_count: int
    decoded: str


class TokenizerSummary(BaseModel):
    id: str
    project_id: str
    project_name: str
    name: str
    identifier: str
    version: str
    algorithm: TokenizerAlgorithm
    vocab_size: int
    actual_vocab_size: int | None
    status: TokenizerStatus
    source: TokenizerSource
    special_tokens_count: int
    created_at: UtcDatetime


class TokenizerResponse(BaseModel):
    id: str
    project_id: str
    project_name: str
    name: str
    identifier: str
    version: str
    algorithm: TokenizerAlgorithm
    vocab_size: int
    actual_vocab_size: int | None
    special_tokens: list[str]
    normalization: dict[str, Any]
    pre_tokenization: dict[str, Any]
    decoder: dict[str, Any]
    training_config: dict[str, Any]
    source: TokenizerSource
    source_provenance: dict[str, Any]
    status: TokenizerStatus
    artifact_sha256: str | None
    artifact_size_bytes: int | None
    error_code: str | None
    error_message: str | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class TokenizerVersionSummary(BaseModel):
    id: str
    version: str
    status: TokenizerStatus
    source: TokenizerSource
    algorithm: TokenizerAlgorithm
    actual_vocab_size: int | None
    created_at: UtcDatetime


class TokenizerModelAssociation(BaseModel):
    model_id: str
    model_name: str
    model_identifier: str
    version_id: str
    version: str


class TokenizerDatasetAssociation(BaseModel):
    dataset_id: str
    dataset_name: str
    dataset_identifier: str
    version_id: str
    version: str
    tokenization_id: str
    run_number: int
    status: DatasetTokenizationStatus
    token_count: int | None
    document_count: int | None
    created_at: UtcDatetime


class TokenizerDetailResponse(TokenizerResponse):
    version_history: list[TokenizerVersionSummary]
    associated_models: list[TokenizerModelAssociation]
    associated_datasets: list[TokenizerDatasetAssociation]
    artifact_checksum_valid: bool | None


class TokenizerListResponse(BaseModel):
    items: list[TokenizerSummary]
    total: int
    limit: int
    offset: int


class TokenizerEngineInfo(BaseModel):
    algorithm: str
    engine: str
    engine_installed: bool
    engine_version: str | None


class TokenizerCapabilitiesResponse(BaseModel):
    algorithms: list[TokenizerEngineInfo]
    normalizers: list[str]
    pre_tokenizers: dict[str, list[str]]
    decoders: dict[str, list[str]]
    defaults: dict[str, dict[str, str]]
    default_special_tokens: dict[str, list[str]]
    max_tokenizer_file_bytes: int
    compatible_algorithms: list[str] = list(SUPPORTED_ALGORITHMS)


class UnexusKnownProfile(BaseModel):
    model: str = "uNexus v0.1"
    algorithm: str = "bpe"
    vocab_size: int = 16000
    languages: list[str] = Field(default_factory=lambda: ["es", "en"])
    original_corpus: str = "Original uNexus v0.1 training corpus"


class UnexusInspectedFile(BaseModel):
    filename: str
    exists: bool
    valid: bool
    compatible: bool
    byte_size: int | None = None
    sha256: str | None = None
    algorithm: str | None = None
    vocab_size: int | None = None
    issues: list[str] = Field(default_factory=list)


class UnexusImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1, max_length=64)
    name: str = "uNexus v0.1 Tokenizer"
    identifier: str = "unexus-v01-tokenizer"
    version: str = "v0.1"

    @field_validator("project_id", mode="before")
    @classmethod
    def validate_project_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        return clean_tokenizer_name(value)

    @field_validator("identifier", mode="before")
    @classmethod
    def validate_identifier(cls, value: object) -> str:
        return clean_identifier(value)

    @field_validator("version", mode="before")
    @classmethod
    def validate_version(cls, value: object) -> str:
        return clean_version(value)


class UnexusCompatibilityResponse(BaseModel):
    status: Literal["available", "unavailable", "incompatible"]
    source_configured: bool
    compatibility_verified: bool
    message: str
    known_profile: UnexusKnownProfile
    inspected_files: list[UnexusInspectedFile]
    unverified: list[str]
    never_modified_originals: bool = True


class DatasetTokenizationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tokenizer_id: str = Field(min_length=1, max_length=64)
    force_rerun: bool = False
    include_duplicates: bool = False

    @field_validator("tokenizer_id", mode="before")
    @classmethod
    def validate_tokenizer_id(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""


class DatasetTokenizationResponse(BaseModel):
    id: str
    dataset_id: str
    dataset_version_id: str
    dataset_version: str
    tokenizer_id: str
    tokenizer_name: str
    tokenizer_identifier: str
    tokenizer_version: str
    tokenizer_algorithm: TokenizerAlgorithm
    tokenizer_status: TokenizerStatus
    run_number: int
    token_count: int | None
    document_count: int | None
    failed_document_count: int | None
    status: DatasetTokenizationStatus
    processing_config: dict[str, Any]
    result_metadata: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    created_at: UtcDatetime
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None


class DatasetTokenizationListResponse(BaseModel):
    items: list[DatasetTokenizationResponse]
    total: int


class ModelTokenizerLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tokenizer_id: str | None = Field(default=None, max_length=64)
    confirm_replace: bool = False

    @field_validator("tokenizer_id", mode="before")
    @classmethod
    def validate_tokenizer_id(cls, value: object) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None
