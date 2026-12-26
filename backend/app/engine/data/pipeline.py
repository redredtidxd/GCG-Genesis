"""Pure, deterministic helpers for the M3 dataset pipeline.

Nothing here reads the database or the filesystem. The worker composes these
functions with bounded queries and streaming files so large datasets never need
to fit in memory.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from typing import Any

SPLIT_ALGORITHM = "sha256-bucket-v1"
SHUFFLE_ALGORITHM = "affine-permutation-v1"
PIPELINE_ALGORITHM = "streaming-batch-v1"
_INVALID_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_NORMALIZERS = {
    "none": None,
    "nfc": "NFC",
    "nfd": "NFD",
    "nfkc": "NFKC",
    "nfkd": "NFKD",
}
Splits = ("train", "validation", "test")


class PipelineDocumentError(Exception):
    """A document violates a policy configured as ``fail``, or the corpus is empty."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def normalize_document(
    text: str,
    *,
    normalization: str = "none",
    lowercase: bool = False,
    collapse_whitespace: bool = True,
) -> str:
    """Normalize one document without mutating the stored dataset record."""

    form = _NORMALIZERS.get(normalization)
    if normalization not in _NORMALIZERS:
        raise ValueError(f"Unsupported normalization '{normalization}'.")
    value = text
    if form:
        value = unicodedata.normalize(form, value)
    if lowercase:
        value = value.lower()
    if collapse_whitespace:
        value = " ".join(value.split())
    return value


def is_invalid_document(normalized: str) -> bool:
    """Reject control characters that survive normalization. NUL is always invalid."""

    return bool(_INVALID_CONTROL.search(normalized))


def _digest_uint64(seed: int, record_index: int) -> int:
    digest = hashlib.sha256(f"{seed}:{record_index}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def assign_split(
    seed: int,
    record_index: int,
    train_percent: int,
    validation_percent: int,
) -> str:
    """Assign a record to a split with the same rule as the M1 split manifest."""

    bucket = _digest_uint64(seed, record_index) % 10_000
    train_limit = train_percent * 100
    validation_limit = train_limit + validation_percent * 100
    if bucket < train_limit:
        return "train"
    if bucket < validation_limit:
        return "validation"
    return "test"


def shuffle_params(seed: int, total: int) -> tuple[int, int]:
    """Return ``(a, b)`` for the deterministic permutation ``(a * i + b) mod total``.

    ``gcd(a, total) == 1`` makes the mapping a bijection over ``0..total-1``.
    The parameters depend only on the shuffle seed and the eligible document count.
    """

    if total <= 1:
        return 1, 0
    digest = hashlib.sha256(f"genesis-pipeline-shuffle-v1:{seed}".encode("utf-8")).digest()
    raw_a = int.from_bytes(digest[:8], "big")
    raw_b = int.from_bytes(digest[8:16], "big")
    span = total - 1
    chosen = 1
    for offset in range(span):
        candidate = 1 + ((raw_a + offset) % span)
        if math.gcd(candidate, total) == 1:
            chosen = candidate
            break
    return chosen, raw_b % total


def shuffle_ordinal(position: int, *, seed: int, total: int, enabled: bool) -> int:
    """Map a processing position in shuffled order back to the source ordinal."""

    if not enabled or total <= 1:
        return position
    a, b = shuffle_params(seed, total)
    return (a * position + b) % total


def _truncate(raw_ids: list[int], max_content: int, policy: str, record_index: int) -> tuple[list[int], bool]:
    if max_content < 1:
        raise PipelineDocumentError(
            "pipeline_config_invalid",
            "Sequence length leaves no room for content tokens after special tokens.",
        )
    if len(raw_ids) <= max_content:
        return raw_ids, False
    if policy == "truncate_end":
        return raw_ids[:max_content], True
    if policy == "truncate_start":
        return raw_ids[-max_content:], True
    if policy == "skip":
        return [], True
    raise PipelineDocumentError(
        "pipeline_document_too_long",
        f"Document {record_index} is longer than the {max_content}-token content limit and truncation is set to fail.",
    )


class SequenceAssembler:
    """Build training sequences from encoded documents in processing order.

    Packing state (``pending``) can be serialized between batches and restored
    after a restart. A packed sequence never mixes documents from different
    splits, and every sequence records its source ``document_ids``.
    """

    def __init__(
        self,
        config: dict[str, Any],
        special_ids: dict[str, int | None],
        *,
        pending: dict[str, Any] | None = None,
        next_index: int = 0,
    ) -> None:
        self.config = config
        self.special_ids = special_ids
        self.sequence_length = int(config["sequence_length"])
        self.packing = bool(config["packing"])
        self.truncation = str(config["truncation"])
        self.padding = str(config["padding"]) == "max_length"
        self.add_bos = bool(config["add_bos"])
        self.add_eos = bool(config["add_eos"])
        self.separator = str(config.get("document_separator") or "none")
        self.pad_id = special_ids.get("pad")
        self.bos_id = special_ids.get("bos")
        self.eos_id = special_ids.get("eos")
        self.next_index = int(next_index)
        self.pending: dict[str, Any] | None = self._clean_pending(pending)
        self.emitted: list[dict[str, Any]] = []
        self.last_skip_reason: str | None = None
        self.last_truncated = False
        if self.padding and self.pad_id is None:
            raise PipelineDocumentError(
                "pipeline_config_invalid", "Padding to max_length requires a pad token in the tokenizer."
            )
        if self.add_bos and self.bos_id is None:
            raise PipelineDocumentError(
                "pipeline_config_invalid", "add_bos requires a bos token in the tokenizer."
            )
        if self.add_eos and self.eos_id is None:
            raise PipelineDocumentError(
                "pipeline_config_invalid", "add_eos requires an eos token in the tokenizer."
            )
        if self.packing and self.separator == "eos" and self.eos_id is None:
            raise PipelineDocumentError(
                "pipeline_config_invalid",
                "Packing with the eos document separator requires an eos token in the tokenizer.",
            )

    @staticmethod
    def _clean_pending(pending: dict[str, Any] | None) -> dict[str, Any] | None:
        if not pending:
            return None
        ids = [int(item) for item in pending.get("ids") or []]
        doc_ids = [int(item) for item in pending.get("doc_ids") or []]
        if not ids and not doc_ids:
            return None
        return {
            "split": str(pending.get("split") or "train"),
            "ids": ids,
            "doc_ids": doc_ids,
            "truncated": bool(pending.get("truncated", False)),
        }

    def state(self) -> dict[str, Any]:
        return {"pending": self.pending, "next_sequence_index": self.next_index}

    def _emit(self, split: str, ids: list[int], doc_ids: list[int], truncated: bool) -> None:
        token_count = len(ids)
        if token_count > self.sequence_length:
            raise PipelineDocumentError(
                "pipeline_sequence_overflow", "A prepared sequence exceeded the configured sequence length."
            )
        pad_count = 0
        if self.padding:
            pad_count = self.sequence_length - token_count
            input_ids = ids + [int(self.pad_id)] * pad_count  # type: ignore[arg-type]
            attention_mask = [1] * token_count + [0] * pad_count
        else:
            input_ids = list(ids)
            attention_mask = [1] * token_count
        self.emitted.append(
            {
                "sequence_index": self.next_index,
                "split": split,
                "document_ids": list(doc_ids),
                "input_ids": input_ids,
                "attention_mask": attention_mask,
                "token_count": token_count,
                "padded_tokens": pad_count,
                "truncated": bool(truncated),
            }
        )
        self.next_index += 1

    def flush_pending(self) -> int:
        """Emit the open packed sequence, if any. Returns the number of sequences emitted."""

        if not self.packing or self.pending is None:
            return 0
        pending = self.pending
        self.pending = None
        ids = list(pending["ids"])
        if self.add_eos and self.eos_id is not None:
            ids.append(int(self.eos_id))
        self._emit(pending["split"], ids, list(pending["doc_ids"]), pending["truncated"])
        return 1

    def add_document(self, record_index: int, split: str, token_ids: list[int]) -> bool:
        """Add one tokenized document. Returns False when it was skipped by policy."""

        self.last_skip_reason = None
        self.last_truncated = False
        if not token_ids:
            self.last_skip_reason = "empty_tokens"
            return False

        if not self.packing:
            prefix = [int(self.bos_id)] if self.add_bos and self.bos_id is not None else []
            suffix = [int(self.eos_id)] if self.add_eos and self.eos_id is not None else []
            max_content = self.sequence_length - len(prefix) - len(suffix)
            if len(token_ids) > max_content and self.truncation == "skip":
                self.last_skip_reason = "overlong"
                return False
            content, truncated = _truncate(token_ids, max_content, self.truncation, record_index)
            self.last_truncated = truncated
            self._emit(split, prefix + content + suffix, [record_index], truncated)
            return True

        # Packing mode: finish the open sequence when the split changes.
        if self.pending is not None and self.pending["split"] != split:
            self.flush_pending()

        prefix_len = 1 if self.add_bos else 0
        suffix_len = 1 if self.add_eos else 0
        max_content = self.sequence_length - prefix_len - suffix_len
        if max_content < 1:
            raise PipelineDocumentError(
                "pipeline_config_invalid", "Sequence length leaves no room for content tokens."
            )
        sep_len = 1 if self.separator == "eos" else 0

        if self.pending is not None:
            available = self.sequence_length - len(self.pending["ids"]) - sep_len - suffix_len
            if len(token_ids) <= available:
                if sep_len and self.eos_id is not None:
                    self.pending["ids"].append(int(self.eos_id))
                self.pending["ids"].extend(token_ids)
                self.pending["doc_ids"].append(record_index)
                return True
            self.flush_pending()

        # Start a new packed sequence. Truncate only when the document cannot fit
        # even in an empty sequence; otherwise it must start the next sequence.
        if len(token_ids) > max_content:
            if self.truncation == "skip":
                self.last_skip_reason = "overlong"
                return False
            content, truncated = _truncate(token_ids, max_content, self.truncation, record_index)
        else:
            content, truncated = token_ids, False
        self.last_truncated = truncated
        ids = ([int(self.bos_id)] if self.add_bos and self.bos_id is not None else []) + content
        self.pending = {
            "split": split,
            "ids": list(ids),
            "doc_ids": [record_index],
            "truncated": truncated,
        }
        return True
