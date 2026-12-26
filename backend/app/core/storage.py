from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

from app.core.config import get_settings


class ArtifactStore:
    """Content-addressed file storage shared by datasets, models, and future checkpoints.

    Callers never supply a filesystem path. Storage keys are derived only from a SHA-256
    hash, so user input cannot escape the artifact root.
    """

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or get_settings().artifact_root).resolve()

    @staticmethod
    def storage_key(sha256: str) -> str:
        if len(sha256) != 64 or any(char not in "0123456789abcdef" for char in sha256):
            raise ValueError("Invalid SHA-256 digest for an artifact.")
        return f"sha256/{sha256[:2]}/{sha256}"

    def path_for(self, storage_key: str) -> Path:
        parts = storage_key.split("/")
        if (
            len(parts) != 3
            or parts[0] != "sha256"
            or len(parts[1]) != 2
            or len(parts[2]) != 64
            or any(char not in "0123456789abcdef" for char in parts[2])
            or parts[2][:2] != parts[1]
        ):
            raise ValueError("Invalid artifact storage key.")
        path = (self.root / parts[0] / parts[1] / parts[2]).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Invalid artifact storage key.")
        return path

    def write(self, data: bytes) -> tuple[str, str]:
        """Write bytes atomically unless content with the same hash already exists."""

        sha256 = hashlib.sha256(data).hexdigest()
        key = self.storage_key(sha256)
        target = self.path_for(key)
        if target.exists() and target.stat().st_size == len(data):
            return sha256, key

        target.parent.mkdir(parents=True, exist_ok=True)
        temp_dir = self.root / "tmp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix="artifact-", dir=temp_dir)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
        return sha256, key

    @staticmethod
    def _validate_run_id(run_id: str) -> str:
        if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", run_id or ""):
            raise ValueError("Invalid pipeline staging identifier.")
        return run_id

    def staging_dir(self, run_id: str) -> Path:
        """Return the safe staging folder for a pipeline run. Only generated IDs are valid."""

        safe_id = self._validate_run_id(run_id)
        staging_root = (self.root / "staging" / "pipeline").resolve()
        path = (staging_root / safe_id).resolve()
        if path.parent != staging_root or not path.is_relative_to(self.root):
            raise ValueError("Invalid pipeline staging path.")
        return path

    def remove_staging(self, run_id: str) -> None:
        path = self.staging_dir(run_id)
        shutil.rmtree(path, ignore_errors=True)

    def write_file(self, source_path: Path) -> tuple[str, str, int]:
        """Hash and copy a file atomically without loading it into memory."""

        digest = hashlib.sha256()
        size = 0
        with open(source_path, "rb") as source:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
        sha256 = digest.hexdigest()
        key = self.storage_key(sha256)
        target = self.path_for(key)
        if target.exists() and target.stat().st_size == size:
            return sha256, key, size
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_dir = self.root / "tmp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix="artifact-", dir=temp_dir)
        try:
            with os.fdopen(fd, "wb") as handle, open(source_path, "rb") as source:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
        return sha256, key, size

    def exists(self, storage_key: str) -> bool:
        return self.path_for(storage_key).is_file()

    def read(self, storage_key: str) -> bytes:
        return self.path_for(storage_key).read_bytes()

    def remove(self, storage_key: str) -> bool:
        path = self.path_for(storage_key)
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return False
