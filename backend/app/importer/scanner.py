"""Read-only source discovery, inventory, checksums, and safe archive handling.

The scanner never extracts archives to disk and never follows symbolic links. All
reading goes through a resolved root boundary with generated, content-addressed
storage keys; caller-supplied relative names are treated as untrusted input.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import stat
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Iterator

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.utils import new_id
from app.importer.constants import (
    ARCHITECTURE_FIELD_ALIASES,
    DATASET_EXTENSIONS,
    MODEL_CONFIG_KEYS,
    TOKENIZER_FILENAMES,
    TRAINING_CONFIG_KEYS,
)

EXCLUDED_DIR_NAMES = {".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv"}
MAX_PATH_LENGTH = 512
MAX_SCAN_DEPTH = 24
JSON_PEEK_BYTES = 2_000_000


@dataclass
class ScanLimits:
    max_file_bytes: int
    max_total_bytes: int
    max_files: int
    archive_max_bytes: int
    archive_max_members: int
    max_compression_ratio: int

    @classmethod
    def current(cls) -> "ScanLimits":
        s = get_settings()
        return cls(
            max_file_bytes=s.source_import_max_file_bytes,
            max_total_bytes=s.source_import_max_total_bytes,
            max_files=s.source_import_max_files,
            archive_max_bytes=s.source_import_archive_max_bytes,
            archive_max_members=s.source_import_archive_max_members,
            max_compression_ratio=s.source_import_max_compression_ratio,
        )


def _utc_from_timestamp(value: float) -> str:
    return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()


def _utc_from_zip(value: tuple[int, int, int, int, int, int]) -> str:
    return datetime(*value, tzinfo=timezone.utc).isoformat()


def _sha256_stream(handle: BinaryIO, max_bytes: int) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while True:
        chunk = handle.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > max_bytes:
            raise AppError(
                status_code=413,
                code="source_file_too_large",
                message="A source file exceeds the configured import size limit.",
            )
        digest.update(chunk)
    return digest.hexdigest(), size


def _validate_relative_path(value: str) -> str:
    """Return a normalized POSIX relative path or reject traversal/odd names."""

    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        raise AppError(422, "unsafe_source_path", "The source contains an invalid relative path.")
    if len(value) > MAX_PATH_LENGTH:
        raise AppError(422, "unsafe_source_path", "A source path exceeds the supported length.")
    if value.startswith("/") or value.startswith("~") or (len(value) > 1 and value[1] == ":"):
        raise AppError(422, "unsafe_source_path", "Absolute source paths are not allowed.")
    parts = PurePosixPath(value).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise AppError(422, "unsafe_source_path", "Path traversal is not allowed in the source.")
    if any(part.startswith(".") and part not in (".env",) for part in parts[-1:]):
        pass
    return "/".join(parts)


def _safe_label(value: str, fallback: str) -> str:
    cleaned = "".join(ch for ch in (value or "") if 32 <= ord(ch) < 127 and ch not in "/\\")
    return (cleaned.strip() or fallback)[:120]


@dataclass
class SourceAccess:
    """Bounded, read-only access to an authorized directory or ZIP archive."""

    root: Path
    kind: str
    limits: ScanLimits
    _zip: zipfile.ZipFile | None = field(default=None, repr=False)
    _members: dict[str, zipfile.ZipInfo] = field(default_factory=dict, repr=False)

    @classmethod
    def open(cls, source_path: str | Path | None) -> "SourceAccess":
        settings = get_settings()
        configured = source_path if source_path is not None else settings.unexus_source_dir
        if configured is None or not str(configured).strip():
            raise AppError(
                status_code=422,
                code="source_directory_unavailable",
                message=(
                    "No authorized source directory is configured. Set GENESIS_UNEXUS_SOURCE_DIR "
                    "or provide a source_path in the scan request."
                ),
            )
        raw = Path(str(configured).strip()).expanduser()
        try:
            if not raw.exists():
                raise AppError(
                    status_code=422,
                    code="source_directory_unavailable",
                    message="The configured source directory or archive does not exist.",
                )
            if raw.is_symlink():
                raise AppError(
                    status_code=422,
                    code="source_symlink_rejected",
                    message="The source root must not be a symbolic link.",
                )
            root = raw.resolve(strict=True)
        except OSError:
            raise AppError(
                status_code=422,
                code="source_directory_unavailable",
                message="The configured source directory or archive cannot be accessed.",
            ) from None
        limits = ScanLimits.current()
        if root.is_dir():
            return cls(root=root, kind="directory", limits=limits)
        if root.is_file():
            if root.suffix.lower() != ".zip":
                raise AppError(
                    status_code=422,
                    code="source_format_unsupported",
                    message="A source file must be a ZIP archive or a directory.",
                )
            if root.stat().st_size > limits.archive_max_bytes:
                raise AppError(
                    status_code=413,
                    code="unsafe_archive",
                    message="The source archive exceeds the configured archive size limit.",
                )
            try:
                archive = zipfile.ZipFile(root, "r")
            except (OSError, zipfile.BadZipFile):
                raise AppError(422, "unsafe_archive", "The source archive is not a valid ZIP file.") from None
            members: dict[str, zipfile.ZipInfo] = {}
            total = 0
            if len(archive.infolist()) > limits.archive_max_members:
                archive.close()
                raise AppError(422, "unsafe_archive", "The archive contains too many members.")
            for info in archive.infolist():
                name = info.filename
                if info.is_dir():
                    # Directory entries are allowed only when their names are safe.
                    _validate_relative_path(name.rstrip("/"))
                    continue
                try:
                    rel = _validate_relative_path(name)
                except AppError:
                    archive.close()
                    raise AppError(
                        422,
                        "unsafe_archive",
                        f"The archive contains an unsafe member path '{name[:80]}'.",
                    ) from None
                if info.flag_bits & 0x1:
                    archive.close()
                    raise AppError(422, "unsafe_archive", "Encrypted archives are not allowed.")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == stat.S_IFLNK:
                    archive.close()
                    raise AppError(422, "unsafe_archive", "Symbolic links inside archives are not allowed.")
                if info.file_size > limits.max_file_bytes:
                    archive.close()
                    raise AppError(413, "unsafe_archive", "An archive member exceeds the file size limit.")
                if info.compress_size > 0 and info.file_size / info.compress_size > limits.max_compression_ratio:
                    archive.close()
                    raise AppError(422, "unsafe_archive", "An archive member has a suspicious compression ratio.")
                total += info.file_size
                if total > limits.max_total_bytes:
                    archive.close()
                    raise AppError(413, "unsafe_archive", "The archive expands beyond the configured total limit.")
                if rel in members:
                    archive.close()
                    raise AppError(422, "unsafe_archive", "The archive contains duplicate member names.")
                members[rel] = info
            return cls(root=root, kind="archive", limits=limits, _zip=archive, _members=members)
        raise AppError(
            status_code=422,
            code="source_directory_unavailable",
            message="The authorized source must be a directory or a ZIP archive.",
        )

    def close(self) -> None:
        if self._zip is not None:
            try:
                self._zip.close()
            except OSError:
                pass
            self._zip = None

    def __enter__(self) -> "SourceAccess":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def label(self) -> str:
        return _safe_label(self.root.name, "source")

    @property
    def source_directory_id(self) -> str:
        canonical = self.root.as_posix().encode("utf-8", errors="replace")
        return hashlib.sha256(canonical).hexdigest()[:32]

    def _safe_member_path(self, rel_path: str) -> str:
        rel = _validate_relative_path(rel_path)
        if rel not in self._members:
            raise AppError(404, "source_file_missing", "The requested source file is not in the archive.")
        return rel

    def _safe_disk_path(self, rel_path: str) -> Path:
        rel = _validate_relative_path(rel_path)
        candidate = (self.root / Path(*rel.split("/"))).resolve()
        if candidate != self.root and not candidate.is_relative_to(self.root):
            raise AppError(422, "unsafe_source_path", "The source path escapes the authorized directory.")
        return candidate

    @contextlib.contextmanager
    def open_binary(self, rel_path: str) -> Iterator[BinaryIO]:
        if self.kind == "archive":
            name = self._safe_member_path(rel_path)
            assert self._zip is not None
            try:
                with self._zip.open(self._members[name], "r") as handle:
                    yield handle
            except (OSError, zipfile.BadZipFile, RuntimeError):
                raise AppError(422, "source_archive_corrupt", "The source archive member could not be read.") from None
            return
        path = self._safe_disk_path(rel_path)
        try:
            if path.is_symlink():
                raise AppError(422, "source_symlink_rejected", "Symbolic links are not read from the source.")
            with open(path, "rb") as handle:
                yield handle
        except FileNotFoundError:
            raise AppError(404, "source_file_missing", "The source file no longer exists.") from None
        except OSError:
            raise AppError(422, "source_unreadable", "The source file could not be read.") from None

    def read_bytes(self, rel_path: str, *, max_bytes: int | None = None) -> bytes:
        limit = max_bytes or self.limits.max_file_bytes
        with self.open_binary(rel_path) as handle:
            data = handle.read(limit + 1)
        if len(data) > limit:
            raise AppError(413, "source_file_too_large", "The source file exceeds the configured limit.")
        return data

    def size(self, rel_path: str) -> int:
        if self.kind == "archive":
            return int(self._members[self._safe_member_path(rel_path)].file_size)
        path = self._safe_disk_path(rel_path)
        if path.is_symlink() or not path.is_file():
            raise AppError(404, "source_file_missing", "The source file is missing.")
        return int(path.stat().st_size)

    def sha256(self, rel_path: str) -> str:
        digest = hashlib.sha256()
        with self.open_binary(rel_path) as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()


def _classify(name: str, ext: str, rel_path: str, access: SourceAccess) -> tuple[str, dict[str, Any]]:
    lower_name = name.lower()
    lower_path = rel_path.lower()
    meta: dict[str, Any] = {}
    if lower_name == "tokenizer.json" or lower_name.endswith(".tokenizer.json"):
        return "tokenizer", meta
    if ext == ".safetensors":
        if any(token in lower_name for token in ("state_tensors", "optimizer", "rng_tensors")) or (
            "checkpoint" in lower_path and "state" in lower_name
        ):
            return "checkpoint_state_tensors", meta
        return "model_weights", meta
    if ext in (".pt", ".pth", ".ckpt", ".bin", ".pkl", ".pickle") or ext == ".gckpt":
        return "checkpoint", meta
    if ext == ".pack":
        return "checkpoint", meta
    if ext in (".md", ".rst"):
        if lower_name in ("readme.md", "license", "license.md", "provenance.md") or "provenance" in lower_name:
            return "provenance", meta
        return "other", meta
    if lower_name in ("manifest.json", "provenance.json"):
        return "provenance", meta
    if ext == ".json":
        parsed: Any = None
        try:
            if access.size(rel_path) <= JSON_PEEK_BYTES:
                parsed = json.loads(access.read_bytes(rel_path, max_bytes=JSON_PEEK_BYTES).decode("utf-8"))
        except (AppError, UnicodeDecodeError, json.JSONDecodeError):
            parsed = None
        if isinstance(parsed, dict):
            keys = set(parsed.keys())
            if "datasets" in keys and isinstance(parsed.get("datasets"), list):
                return "dataset_metadata", meta
            if ("checkpoint_type" in keys and ("weights" in keys or "weights_file" in keys)) or (
                lower_name.startswith("checkpoint") and ("step" in keys or "weights" in keys)
            ):
                return "checkpoint_metadata", meta
            if "metrics" in keys or "history" in keys or any(
                token in lower_name for token in ("history", "metrics", "validation")
            ):
                return "training_history", meta
            model_hits = sum(1 for key in MODEL_CONFIG_KEYS if key in keys)
            nested = parsed.get("model") if isinstance(parsed.get("model"), dict) else {}
            arch = parsed.get("architecture") if isinstance(parsed.get("architecture"), dict) else {}
            if model_hits or any(key in nested or key in arch for key in MODEL_CONFIG_KEYS) or lower_name in (
                "config.json",
                "architecture.json",
                "model_config.json",
                "unexus_config.json",
            ):
                return "architecture_config", meta
            train_hits = sum(1 for key in TRAINING_CONFIG_KEYS if key in keys)
            if train_hits or "training" in lower_name or "train_config" in lower_name:
                return "training_config", meta
            if "dataset" in keys or "splits" in keys or "dataset" in lower_name:
                return "dataset_metadata", meta
        return "other", meta
    if ext == ".jsonl":
        if any(token in lower_name for token in ("history", "metrics", "train_log", "training_log")):
            return "training_history", meta
        return "dataset", meta
    if ext == ".parquet":
        return "dataset", meta
    if ext == ".csv":
        if "metrics" in lower_name:
            return "training_history", meta
        return "dataset", meta
    if ext == ".txt":
        if any(token in lower_name for token in ("requirements", "license", "notice")):
            return "provenance", meta
        if any(token in lower_name for token in ("history", "metrics", "training_log", "train_log", "validation_metrics")):
            return "training_history", meta
        if any(token in lower_path for token in ("dataset", "data/", "corpus/", "train", "valid", "test")):
            return "dataset", meta
        return "dataset", meta
    return "other", meta


def _file_type_hint(file_type: str) -> str:
    return file_type


def scan_source(access: SourceAccess) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Return (inventory, rejected_entries, stats). Never modifies the source."""

    limits = access.limits
    inventory: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    total_bytes = 0
    seen_paths: set[str] = set()

    def add_rejected(rel: str, code: str, message: str) -> None:
        rejected.append({"relative_path": rel[:512], "code": code, "message": message})

    if access.kind == "archive":
        for rel, info in sorted(access._members.items()):
            if len(inventory) + len(rejected) >= limits.max_files:
                add_rejected(rel, "file_limit_exceeded", "The source exceeds the configured file count limit.")
                break
            size = int(info.file_size)
            total_bytes += size
            if total_bytes > limits.max_total_bytes:
                add_rejected(rel, "total_size_limit_exceeded", "The source exceeds the configured total size limit.")
                break
            digest = hashlib.sha256()
            try:
                assert access._zip is not None
                with access._zip.open(info, "r") as handle:
                    while True:
                        chunk = handle.read(1024 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
            except (OSError, zipfile.BadZipFile, RuntimeError):
                add_rejected(rel, "archive_member_unreadable", "The archive member failed its integrity check.")
                continue
            pure = PurePosixPath(rel)
            file_type, meta = _classify(pure.name, pure.suffix.lower(), rel, access)
            inventory.append(
                {
                    "relative_path": rel,
                    "filename": pure.name,
                    "file_type": file_type,
                    "extension": pure.suffix.lower(),
                    "size_bytes": size,
                    "sha256": digest.hexdigest(),
                    "modified_at": _utc_from_zip(info.date_time),
                    "compatibility": "Unverified",
                    "verification_status": "checksum_verified",
                    "issues": [],
                    "metadata": meta,
                }
            )
        stats = {
            "source_kind": "archive",
            "files_discovered": len(inventory),
            "files_rejected": len(rejected),
            "total_bytes": total_bytes,
            "archive_members": len(access._members),
        }
        return inventory, rejected, stats

    # Directory source: use lstat-based walking without following symlinks.
    for dirpath, dirnames, filenames in os.walk(access.root, followlinks=False, topdown=True):
        current = Path(dirpath)
        rel_dir = current.relative_to(access.root)
        depth = len(rel_dir.parts)
        if depth > MAX_SCAN_DEPTH:
            dirnames[:] = []
            for name in filenames:
                add_rejected((rel_dir / name).as_posix(), "depth_limit_exceeded", "The directory tree is too deep.")
            continue
        kept: list[str] = []
        for dirname in sorted(dirnames):
            if dirname in EXCLUDED_DIR_NAMES:
                continue
            child = current / dirname
            rel_child = (rel_dir / dirname).as_posix() if rel_dir.parts else dirname
            if child.is_symlink():
                add_rejected(rel_child, "symlink_not_followed", "Symbolic link directories are not followed.")
                continue
            kept.append(dirname)
        dirnames[:] = kept
        for name in sorted(filenames):
            rel = (rel_dir / name).as_posix() if rel_dir.parts else name
            if len(inventory) + len(rejected) >= limits.max_files:
                add_rejected(rel, "file_limit_exceeded", "The source exceeds the configured file count limit.")
                break
            child = current / name
            try:
                st = child.lstat()
            except OSError:
                add_rejected(rel, "source_unreadable", "The source file could not be inspected.")
                continue
            pure_path = PurePosixPath(rel)
            if stat.S_ISLNK(st.st_mode):
                inventory.append(
                    {
                        "relative_path": rel,
                        "filename": name,
                        "file_type": "symlink",
                        "extension": pure_path.suffix.lower(),
                        "size_bytes": 0,
                        "sha256": None,
                        "modified_at": _utc_from_timestamp(st.st_mtime),
                        "compatibility": "Incompatible",
                        "verification_status": "rejected",
                        "issues": ["Symbolic links are not followed or imported."],
                        "metadata": {},
                    }
                )
                continue
            if not stat.S_ISREG(st.st_mode):
                add_rejected(rel, "special_file_rejected", "Special files are not read from the source.")
                continue
            size = int(st.st_size)
            if size > limits.max_file_bytes:
                inventory.append(
                    {
                        "relative_path": rel,
                        "filename": name,
                        "file_type": _classify(name, pure_path.suffix.lower(), rel, access)[0],
                        "extension": pure_path.suffix.lower(),
                        "size_bytes": size,
                        "sha256": None,
                        "modified_at": _utc_from_timestamp(st.st_mtime),
                        "compatibility": "Incompatible",
                        "verification_status": "rejected",
                        "issues": ["The file exceeds the configured per-file import size limit."],
                        "metadata": {},
                    }
                )
                continue
            if total_bytes + size > limits.max_total_bytes:
                add_rejected(rel, "total_size_limit_exceeded", "The source exceeds the configured total size limit.")
                continue
            # Re-check containment after resolving the exact file path.
            resolved = child.resolve()
            if not resolved.is_relative_to(access.root):
                add_rejected(rel, "path_traversal", "The file resolves outside the authorized source directory.")
                continue
            try:
                with open(child, "rb") as handle:
                    digest, actual_size = _sha256_stream(handle, limits.max_file_bytes)
            except AppError:
                add_rejected(rel, "file_size_limit_exceeded", "The file grew beyond the configured size limit.")
                continue
            except OSError:
                add_rejected(rel, "source_unreadable", "The source file could not be read.")
                continue
            total_bytes += actual_size
            file_type, meta = _classify(name, pure_path.suffix.lower(), rel, access)
            inventory.append(
                {
                    "relative_path": rel,
                    "filename": name,
                    "file_type": file_type,
                    "extension": pure_path.suffix.lower(),
                    "size_bytes": actual_size,
                    "sha256": digest,
                    "modified_at": _utc_from_timestamp(st.st_mtime),
                    "compatibility": "Unverified",
                    "verification_status": "checksum_verified",
                    "issues": [],
                    "metadata": meta,
                }
            )
    stats = {
        "source_kind": "directory",
        "files_discovered": len(inventory),
        "files_rejected": len(rejected),
        "total_bytes": total_bytes,
        "archive_members": 0,
    }
    return inventory, rejected, stats


def update_inventory(
    inventory: list[dict[str, Any]], rel_path: str, **changes: Any
) -> None:
    for item in inventory:
        if item.get("relative_path") == rel_path:
            issues = list(item.get("issues") or [])
            extra = changes.pop("add_issues", None)
            metadata = changes.pop("metadata", None)
            for issue in extra or []:
                if issue not in issues:
                    issues.append(issue)
            item.update(changes)
            item["issues"] = issues
            if metadata is not None:
                item["metadata"] = metadata
            return


def build_inventory_map(inventory: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item["relative_path"]): item for item in inventory if item.get("relative_path")}


def stable_source_label(root_name: str) -> str:
    return _safe_label(root_name, "source")


def new_temp_source_id() -> str:
    return new_id()


def open_memory(data: bytes) -> io.BytesIO:
    return io.BytesIO(data)
