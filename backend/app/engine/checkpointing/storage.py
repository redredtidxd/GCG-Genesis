"""Safe checkpoint staging, atomic archive creation, and bounded ZIP reading."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
import zipfile
from pathlib import Path

from app.engine.checkpointing.registry import ALLOWED_ARCHIVE_MEMBERS

ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,63}$")
MAX_MEMBERS = 8
MAX_MEMBER_BYTES = 4_000_000_000
MAX_TOTAL_BYTES = 4_000_000_000


class CheckpointStorageError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class CheckpointStorage:
    """Filesystem boundary for checkpoint bundles.

    User input never becomes a path. Staging directory names must be generated
    identifiers. Reads reject traversal, absolute paths, duplicates, unknown
    members, oversize entries, and corrupt archives.
    """

    def __init__(self, artifact_root: str | Path) -> None:
        self.artifact_root = Path(artifact_root).resolve()
        self.staging_root = (self.artifact_root / "staging" / "checkpoints").resolve()

    @staticmethod
    def validate_id(value: str, *, label: str = "checkpoint") -> str:
        if not isinstance(value, str) or not ID_PATTERN.fullmatch(value) or ".." in value:
            raise CheckpointStorageError(
                "checkpoint_invalid_id", f"Invalid {label} identifier."
            )
        return value

    def staging_dir(self, checkpoint_id: str, *, create: bool = True) -> Path:
        safe = self.validate_id(checkpoint_id)
        self.staging_root.mkdir(parents=True, exist_ok=True)
        path = (self.staging_root / safe).resolve()
        if path.parent != self.staging_root or not path.is_relative_to(self.artifact_root):
            raise CheckpointStorageError("checkpoint_invalid_path", "Invalid checkpoint staging path.")
        if create:
            path.mkdir(parents=True, exist_ok=True)
        return path

    def remove_staging(self, checkpoint_id: str) -> None:
        try:
            path = self.staging_dir(checkpoint_id, create=False)
        except CheckpointStorageError:
            return
        shutil.rmtree(path, ignore_errors=True)

    @staticmethod
    def write_atomic_bytes(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with open(temp, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        except BaseException:
            try:
                temp.unlink()
            except OSError:
                pass
            raise

    @staticmethod
    def file_sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def file_size(path: Path) -> int:
        return path.stat().st_size

    def package_directory(self, staging_dir: Path, zip_path: Path) -> tuple[str, int]:
        """Package allowlisted staging files into a deterministic ZIP atomically."""

        names = [name for name in ALLOWED_ARCHIVE_MEMBERS if (staging_dir / name).is_file()]
        if "manifest.json" not in names:
            raise CheckpointStorageError("checkpoint_manifest_missing", "Checkpoint manifest is missing.")
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        temp = zip_path.with_name(f".{zip_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
                for name in names:
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o600 << 16
                    archive.writestr(info, (staging_dir / name).read_bytes())
            with open(temp, "rb+") as handle:
                os.fsync(handle.fileno())
            os.replace(temp, zip_path)
        except BaseException:
            try:
                temp.unlink()
            except OSError:
                pass
            raise
        return self.file_sha256(zip_path), self.file_size(zip_path)

    def _inspect_archive(self, path: Path) -> zipfile.ZipFile:
        try:
            archive = zipfile.ZipFile(path, "r")
        except (OSError, zipfile.BadZipFile):
            raise CheckpointStorageError(
                "checkpoint_archive_corrupt", "Checkpoint archive is missing or is not a valid ZIP file."
            ) from None
        try:
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS:
                raise CheckpointStorageError(
                    "checkpoint_archive_unsafe", "Checkpoint archive contains too many members."
                )
            seen: set[str] = set()
            total = 0
            for info in infos:
                name = info.filename
                if (
                    not name
                    or info.is_dir()
                    or "\\" in name
                    or name.startswith("/")
                    or ".." in name.split("/")
                    or name not in ALLOWED_ARCHIVE_MEMBERS
                ):
                    raise CheckpointStorageError(
                        "checkpoint_archive_unsafe",
                        f"Checkpoint archive contains a disallowed member '{name[:80]}'.",
                    )
                if name in seen:
                    raise CheckpointStorageError(
                        "checkpoint_archive_unsafe", "Checkpoint archive contains duplicate members."
                    )
                seen.add(name)
                if info.file_size < 0 or info.file_size > MAX_MEMBER_BYTES:
                    raise CheckpointStorageError(
                        "checkpoint_archive_unsafe", "Checkpoint archive member size is outside limits."
                    )
                total += info.file_size
                if total > MAX_TOTAL_BYTES:
                    raise CheckpointStorageError(
                        "checkpoint_archive_unsafe", "Checkpoint archive exceeds the uncompressed size limit."
                    )
        except BaseException:
            archive.close()
            raise
        return archive

    def read_members(self, path: Path) -> dict[str, bytes]:
        """Read a verified-name allowlisted ZIP into bounded bytes. No extraction occurs."""

        archive = self._inspect_archive(path)
        members: dict[str, bytes] = {}
        try:
            for info in archive.infolist():
                chunks: list[bytes] = []
                size = 0
                with archive.open(info, "r") as handle:
                    while True:
                        chunk = handle.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > MAX_MEMBER_BYTES or size > info.file_size:
                            raise CheckpointStorageError(
                                "checkpoint_archive_unsafe",
                                "Checkpoint archive member exceeds its declared size.",
                            )
                        chunks.append(chunk)
                if size != info.file_size:
                    raise CheckpointStorageError(
                        "checkpoint_archive_corrupt", "Checkpoint archive member size does not match its header."
                    )
                members[info.filename] = b"".join(chunks)
        except CheckpointStorageError:
            raise
        except (OSError, zipfile.BadZipFile, RuntimeError, ValueError):
            raise CheckpointStorageError(
                "checkpoint_archive_corrupt", "Checkpoint archive is corrupt or failed its CRC check."
            ) from None
        finally:
            archive.close()
        return members

    def read_member(self, path: Path, name: str) -> bytes:
        if name not in ALLOWED_ARCHIVE_MEMBERS:
            raise CheckpointStorageError(
                "checkpoint_archive_unsafe", "Checkpoint member name is not allowed."
            )
        members = self.read_members(path)
        if name not in members:
            raise CheckpointStorageError(
                "checkpoint_member_missing", f"Checkpoint member '{name}' is missing."
            )
        return members[name]
