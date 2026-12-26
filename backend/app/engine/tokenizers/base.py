from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

SUPPORTED_ALGORITHMS = ("bpe", "wordpiece", "unigram")


class TokenizerAdapterError(Exception):
    """Base error raised by tokenizer adapters."""


class TokenizerConfigError(TokenizerAdapterError):
    """The requested tokenizer configuration is invalid or unsupported."""


class TokenizerFormatError(TokenizerAdapterError):
    """An imported tokenizer artifact is invalid, incomplete, or unsupported."""


@dataclass
class TrainedTokenizer:
    data: bytes
    algorithm: str
    requested_vocab_size: int
    actual_vocab_size: int
    special_tokens: list[str]
    normalization: dict[str, Any]
    pre_tokenization: dict[str, Any]
    decoder: dict[str, Any]
    engine: str
    engine_version: str


@dataclass
class ImportedTokenizer:
    data: bytes
    algorithm: str
    vocab_size: int
    special_tokens: list[str]
    normalization: dict[str, Any]
    pre_tokenization: dict[str, Any]
    decoder: dict[str, Any]
    training_config: dict[str, Any]
    engine: str
    engine_version: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class InspectionResult:
    token_ids: list[int]
    pieces: list[str]
    token_count: int
    decoded: str


class TokenizerBatchEncoder(ABC):
    """Loaded tokenizer session for incremental batch encoding."""

    @abstractmethod
    def token_to_id(self, token: str) -> int | None:
        """Return the actual token ID for a token string, or None when absent."""

    @abstractmethod
    def encode_batch_ids(self, texts: list[str]) -> list[list[int]]:
        """Encode texts into real token IDs without adding special tokens."""


class TokenizerAdapter(ABC):
    """Algorithm-specific tokenizer operations.

    Implementations must not change requested training settings. They return the
    actual vocabulary size produced by the engine alongside the requested size.
    """

    algorithm: str
    engine_name: str

    @abstractmethod
    def engine_version(self) -> str | None:
        """Return the runtime version, or None when the optional extra is missing."""

    @abstractmethod
    def train(self, config: dict[str, Any], texts: Any) -> TrainedTokenizer:
        """Train a new tokenizer from an iterable of texts."""

    @abstractmethod
    def validate_import(self, data: bytes, *, max_bytes: int) -> ImportedTokenizer:
        """Validate tokenizer.json bytes and extract metadata without changing them."""

    @abstractmethod
    def inspect(self, data: bytes, text: str) -> InspectionResult:
        """Encode and decode text using the actual tokenizer artifact."""

    @abstractmethod
    def encode_documents(self, data: bytes, texts: Any) -> tuple[int, int]:
        """Count real tokens and failed documents using the actual tokenizer."""

    @abstractmethod
    def open_batch_encoder(self, data: bytes) -> TokenizerBatchEncoder:
        """Load the tokenizer once for repeated batch encoding and token lookup."""
