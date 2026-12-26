"""Streaming adapter for M3 ``genesis.dataset.v1.jsonl`` training artifacts.

The adapter verifies the artifact SHA-256 once while building a compact byte
offset index per split. It never loads every sequence into memory. Each batch
reads only its own lines, applies explicit padding, and prepares causal or SFT
labels. Temporary/in-memory use is fine for tests; the worker always supplies a
verified ArtifactStore path.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterator

from app.engine.training.errors import TrainingEngineError

SPLITS = ("train", "validation", "test")


class DatasetAdapter:
    def __init__(
        self,
        path: Path,
        *,
        expected_sha256: str,
        sequence_length: int,
        strategy: str,
        vocab_size: int,
        sft_completion_only: bool = True,
    ) -> None:
        self.path = Path(path)
        self.expected_sha256 = expected_sha256
        self.sequence_length = int(sequence_length)
        self.strategy = strategy
        self.vocab_size = int(vocab_size)
        self.sft_completion_only = sft_completion_only
        self._offsets: dict[str, list[int]] = {split: [] for split in SPLITS}
        self._stats: dict[str, dict[str, int]] = {
            split: {"sequences": 0, "tokens": 0, "padded_tokens": 0} for split in SPLITS
        }
        self._handle = None
        self.summary: dict[str, Any] = {}
        self._indexed = False

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def __enter__(self) -> "DatasetAdapter":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @staticmethod
    def _is_int(value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool)

    def _validate_sequence_payload(self, payload: object, line_number: int) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                f"Artifact line {line_number} is not a JSON object.",
            )
        split = payload.get("split")
        if split not in SPLITS:
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                f"Artifact line {line_number} has an invalid split.",
            )
        input_ids = payload.get("input_ids")
        attention_mask = payload.get("attention_mask")
        if (
            not isinstance(input_ids, list)
            or not isinstance(attention_mask, list)
            or len(input_ids) != len(attention_mask)
            or not input_ids
        ):
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                f"Artifact line {line_number} has invalid input_ids or attention_mask.",
            )
        if len(input_ids) > self.sequence_length:
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                f"Artifact line {line_number} exceeds the configured sequence length.",
            )
        for token_id, mask in zip(input_ids, attention_mask):
            if not self._is_int(token_id) or token_id < 0 or token_id >= self.vocab_size:
                raise TrainingEngineError(
                    "training_dataset_artifact_corrupted",
                    f"Artifact line {line_number} has a token ID outside the model vocabulary.",
                )
            if not self._is_int(mask) or mask not in (0, 1):
                raise TrainingEngineError(
                    "training_dataset_artifact_corrupted",
                    f"Artifact line {line_number} has an invalid attention mask value.",
                )

        labels: list[int] | None = None
        if self.strategy == "sft":
            raw_labels = payload.get("labels")
            prompt_length = payload.get("prompt_length")
            if raw_labels is not None:
                if (
                    not isinstance(raw_labels, list)
                    or len(raw_labels) != len(input_ids)
                    or not all(
                        self._is_int(item) and (item == -100 or 0 <= item < self.vocab_size)
                        for item in raw_labels
                    )
                ):
                    raise TrainingEngineError(
                        "training_dataset_artifact_corrupted",
                        f"Artifact line {line_number} has invalid SFT labels.",
                    )
                labels = [int(item) for item in raw_labels]
            elif prompt_length is not None:
                if (
                    not self._is_int(prompt_length)
                    or prompt_length < 0
                    or prompt_length > len(input_ids)
                ):
                    raise TrainingEngineError(
                        "training_dataset_artifact_corrupted",
                        f"Artifact line {line_number} has an invalid prompt_length.",
                    )
                labels = list(input_ids)
                for index in range(prompt_length):
                    labels[index] = -100
            elif self.sft_completion_only:
                raise TrainingEngineError(
                    "training_sft_labels_missing",
                    (
                        "SFT with completion-only training needs 'labels' or 'prompt_length' "
                        "in each artifact sequence."
                    ),
                )
            else:
                labels = list(input_ids)
            # Padding positions never contribute to the objective, even when a
            # sequence supplied labels or covers the full input.
            for index, mask in enumerate(attention_mask):
                if mask == 0:
                    labels[index] = -100
            if not any(item != -100 for item in labels):
                raise TrainingEngineError(
                    "training_sft_labels_empty",
                    f"Artifact line {line_number} has no trainable completion labels.",
                )

        return {
            "sequence_index": int(payload.get("sequence_index", line_number - 1)),
            "split": split,
            "input_ids": [int(item) for item in input_ids],
            "attention_mask": [int(item) for item in attention_mask],
            "labels": labels,
            "tokens": sum(int(item) for item in attention_mask),
            "padded_tokens": sum(1 for item in attention_mask if item == 0),
        }

    def build_index(self) -> dict[str, Any]:
        if self._indexed:
            return dict(self.summary)
        if not self.expected_sha256 or len(self.expected_sha256) != 64:
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                "The pipeline artifact checksum metadata is invalid.",
            )
        try:
            handle = open(self.path, "rb")
        except OSError:
            raise TrainingEngineError(
                "training_dataset_artifact_missing",
                "The pipeline artifact file is missing from storage.",
            ) from None
        digest = hashlib.sha256()
        size = 0
        line_number = 0
        try:
            while True:
                offset = handle.tell()
                raw = handle.readline()
                if not raw:
                    break
                digest.update(raw)
                size += len(raw)
                line_number += 1
                if not raw.strip():
                    continue
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise TrainingEngineError(
                        "training_dataset_artifact_corrupted",
                        f"Artifact line {line_number} is not valid UTF-8 JSON.",
                    ) from None
                record = self._validate_sequence_payload(payload, line_number)
                split = record["split"]
                self._offsets[split].append(offset)
                stats = self._stats[split]
                stats["sequences"] += 1
                stats["tokens"] += record["tokens"]
                stats["padded_tokens"] += record["padded_tokens"]
        finally:
            handle.close()
        if digest.hexdigest() != self.expected_sha256:
            self._offsets = {split: [] for split in SPLITS}
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                "The pipeline artifact checksum does not match its stored SHA-256.",
            )
        try:
            self._handle = open(self.path, "rb")
        except OSError:
            raise TrainingEngineError(
                "training_dataset_artifact_missing",
                "The pipeline artifact file could not be reopened.",
            ) from None
        self._indexed = True
        self.summary = {
            "format": "genesis.dataset.v1.jsonl",
            "sequence_length": self.sequence_length,
            "artifact_size_bytes": size,
            "artifact_sha256": self.expected_sha256,
            "splits": {split: dict(self._stats[split]) for split in SPLITS},
        }
        return dict(self.summary)

    def _read_record(self, offset: int) -> dict[str, Any]:
        if self._handle is None:
            self._handle = open(self.path, "rb")
        self._handle.seek(offset)
        raw = self._handle.readline()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise TrainingEngineError(
                "training_dataset_artifact_corrupted",
                "A pipeline artifact sequence became unreadable after indexing.",
            ) from None
        return self._validate_sequence_payload(payload, 0)

    def _collate(
        self, records: list[dict[str, Any]], pad_token_id: int
    ) -> dict[str, Any]:
        input_ids: list[list[int]] = []
        attention_masks: list[list[int]] = []
        labels: list[list[int]] | None = [] if self.strategy == "sft" else None
        indices: list[int] = []
        for record in records:
            padding = self.sequence_length - len(record["input_ids"])
            input_ids.append(record["input_ids"] + [pad_token_id] * padding)
            attention_masks.append(record["attention_mask"] + [0] * padding)
            if labels is not None:
                record_labels = record["labels"]
                labels.append(list(record_labels) + [-100] * padding)
            indices.append(record["sequence_index"])
        return {
            "input_ids": input_ids,
            "attention_mask": attention_masks,
            "labels": labels,
            "sequence_indices": indices,
        }

    def iter_batches(
        self,
        split: str,
        batch_size: int,
        *,
        pad_token_id: int,
        start_index: int = 0,
    ) -> Iterator[dict[str, Any]]:
        if split not in self._offsets:
            raise TrainingEngineError("training_dataset_invalid", f"Unknown split '{split}'.")
        if not self._indexed:
            raise TrainingEngineError(
                "training_dataset_invalid", "Build the dataset index before reading batches."
            )
        offsets = self._offsets[split]
        if not isinstance(start_index, int) or start_index < 0 or start_index > len(offsets):
            raise TrainingEngineError(
                "training_dataset_cursor_invalid", "Dataset start position is outside the split."
            )
        if start_index % batch_size != 0:
            raise TrainingEngineError(
                "training_dataset_cursor_invalid",
                "Checkpoint dataset position is not aligned to a microbatch boundary.",
            )
        for start in range(start_index, len(offsets), batch_size):
            records = [self._read_record(offset) for offset in offsets[start : start + batch_size]]
            if records:
                yield self._collate(records, pad_token_id)

    def split_count(self, split: str) -> int:
        return len(self._offsets.get(split, []))
