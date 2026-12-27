"""Database and artifact backup, verification, encryption, retention and restore.

Usage (from the backend directory):

    python -m app.ops.backup backup --output backups
    python -m app.ops.backup verify backups/genesis-backup-YYYYMMDD-HHMMSS[.tar.gz.enc]
    python -m app.ops.backup restore backups/genesis-backup-YYYYMMDD-HHMMSS --force

Stop the API before a restore. SQLite backups use the online backup API, so they are
consistent while the API runs. PostgreSQL backups call ``pg_dump`` and restores call
``pg_restore``; both tools must be on PATH.

When GENESIS_BACKUP_ENCRYPTION_KEY is set, the backup is written as a single
AES-256-GCM encrypted archive (``genesis-backup-<ts>.tar.gz.enc``) with a companion
``.sha256`` file. Without a key the legacy unencrypted folder format is kept and the
readiness panel reports it as a warning.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

from app import __version__
from app.core.config import Settings, get_settings
from app.ops.crypto import BackupCryptoError, decrypt_file, encrypt_file

logger = logging.getLogger("genesis.backup")

BACKUP_FORMAT = "genesis.backup.v1"


class BackupError(RuntimeError):
    """A backup or restore could not be completed safely."""


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_path(database_url: str) -> Path:
    url = make_url(database_url)
    if not url.drivername.startswith("sqlite"):
        raise BackupError("The configured database is not SQLite.")
    if not url.database or url.database == ":memory:":
        raise BackupError("An in-memory SQLite database cannot be backed up.")
    return Path(url.database)


def _postgres_connection(database_url: str) -> tuple[str, dict[str, str]]:
    url = make_url(database_url)
    if not url.drivername.startswith("postgresql"):
        raise BackupError("The configured database is not PostgreSQL.")
    env = dict(os.environ)
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    libpq_url = url.set(drivername="postgresql", password=None)
    return libpq_url.render_as_string(hide_password=False), env


def _postgres_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise BackupError(
            f"{name} was not found on PATH. Install PostgreSQL client tools before using PostgreSQL backups."
        )
    return path


def _database_dialect(database_url: str) -> str:
    url = make_url(database_url)
    if url.drivername.startswith("sqlite"):
        return "sqlite"
    if url.drivername.startswith("postgresql"):
        return "postgresql"
    raise BackupError(f"Unsupported database dialect for backups: {url.drivername}")


def _sqlite_integrity_check(path: Path) -> None:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    finally:
        connection.close()
    if not result or result[0] != "ok":
        raise BackupError(f"SQLite integrity check failed for {path.name}.")


def _artifact_files(artifact_root: Path) -> list[dict[str, Any]]:
    base = artifact_root / "sha256"
    if not base.is_dir():
        return []
    files: list[dict[str, Any]] = []
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(artifact_root).as_posix()
        files.append(
            {"path": relative, "size_bytes": path.stat().st_size, "sha256": sha256_file(path)}
        )
    return files


def _unique_backup_name(output_dir: Path, timestamp: str) -> str:
    candidate = f"genesis-backup-{timestamp}"
    suffix = 1
    while (output_dir / candidate).exists() or (output_dir / f"{candidate}.tar.gz.enc").exists():
        candidate = f"genesis-backup-{timestamp}-{suffix}"
        suffix += 1
    return candidate


def _encryption_key(settings: Settings) -> str:
    return (settings.backup_encryption_key or "").strip()


def _write_checksum(path: Path) -> Path:
    checksum_path = path.with_name(path.name + ".sha256")
    checksum_path.write_text(f"{sha256_file(path)}  {path.name}\n", encoding="utf-8")
    return checksum_path


def _create_archive(source_dir: Path, archive_path: Path) -> None:
    with tarfile.open(archive_path, "w:gz") as archive:
        for entry in sorted(source_dir.rglob("*")):
            archive.add(entry, arcname=entry.relative_to(source_dir).as_posix(), recursive=False)


def _safe_extract(archive_path: Path, target_dir: Path) -> None:
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            for member in archive.getmembers():
                if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                    raise BackupError("The backup archive contains unsupported entries.")
                relative = Path(member.name)
                if relative.is_absolute() or ".." in relative.parts:
                    raise BackupError("The backup archive contains an unsafe path.")
                destination = (target_dir / relative).resolve()
                if not destination.is_relative_to(target_dir.resolve()):
                    raise BackupError("The backup archive contains an unsafe path.")
            archive.extractall(target_dir, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise BackupError(f"The backup archive could not be extracted: {exc}") from None


def _open_backup_source(source: Path, settings: Settings) -> tuple[Path, Path | None]:
    """Return (backup_directory, temporary_dir_to_clean). Accepts dir or archive."""

    if source.is_dir():
        return source, None
    if not source.is_file():
        raise BackupError("The backup path does not exist.")
    name = source.name
    checksum_path = source.with_name(name + ".sha256")
    if checksum_path.is_file():
        expected = checksum_path.read_text(encoding="utf-8").split()[0].strip()
        if sha256_file(source) != expected:
            raise BackupError("The backup archive SHA-256 does not match its .sha256 file.")
    temp_dir = Path(tempfile.mkdtemp(prefix="genesis-backup-open-"))
    try:
        if name.endswith(".tar.gz.enc"):
            key = _encryption_key(settings)
            if not key:
                raise BackupError(
                    "This backup is encrypted. Set GENESIS_BACKUP_ENCRYPTION_KEY before verifying or restoring it."
                )
            plain_archive = temp_dir / "backup.tar.gz"
            try:
                decrypt_file(source, plain_archive, key)
            except BackupCryptoError as exc:
                raise BackupError(str(exc)) from None
            extract_dir = temp_dir / "content"
            extract_dir.mkdir()
            _safe_extract(plain_archive, extract_dir)
        elif name.endswith(".tar.gz"):
            extract_dir = temp_dir / "content"
            extract_dir.mkdir()
            _safe_extract(source, extract_dir)
        else:
            raise BackupError("Unsupported backup file type.")
    except BaseException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    candidates = [item for item in extract_dir.iterdir() if item.is_dir() and item.name.startswith("genesis-backup-")]
    content = candidates[0] if len(candidates) == 1 else extract_dir
    return content, temp_dir


def create_backup(settings: Settings, output_dir: str | Path) -> Path:
    """Create a verified backup directory or encrypted archive."""

    dialect = _database_dialect(settings.database_url)
    artifact_root = Path(settings.artifact_root)
    target_parent = Path(output_dir).resolve()
    target_parent.mkdir(parents=True, exist_ok=True)
    name = _unique_backup_name(
        target_parent, datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    )
    staging_dir = target_parent / name
    staging_dir.mkdir(parents=False)
    key = _encryption_key(settings)
    partial: list[Path] = []
    try:
        if dialect == "sqlite":
            source = _sqlite_path(settings.database_url)
            if not source.is_file():
                raise BackupError(f"SQLite database not found at {source}.")
            db_filename = "database.sqlite"
            db_path = staging_dir / db_filename
            src = sqlite3.connect(str(source), timeout=30)
            dst = sqlite3.connect(str(db_path))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            _sqlite_integrity_check(db_path)
            method = "sqlite-backup-api"
        else:
            db_filename = "database.dump"
            db_path = staging_dir / db_filename
            libpq_url, env = _postgres_connection(settings.database_url)
            tool = _postgres_tool("pg_dump")
            result = subprocess.run(
                [
                    tool,
                    "--format=custom",
                    "--no-owner",
                    "--no-privileges",
                    f"--file={db_path}",
                    f"--dbname={libpq_url}",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                raise BackupError(f"pg_dump failed: {result.stderr.strip()[-500:]}")
            method = "pg_dump-custom"

        artifacts_included = False
        files: list[dict[str, Any]] = []
        if artifact_root.is_dir():
            artifacts_included = True
            for entry in _artifact_files(artifact_root):
                source_file = artifact_root / entry["path"]
                destination = staging_dir / "artifacts" / entry["path"]
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, destination)
                files.append(entry)

        manifest = {
            "format": BACKUP_FORMAT,
            "created_at": _iso_now(),
            "app_version": __version__,
            "database": {
                "dialect": dialect,
                "filename": db_filename,
                "method": method,
                "size_bytes": db_path.stat().st_size,
                "sha256": sha256_file(db_path),
            },
            "artifacts": {"included": artifacts_included, "files": files},
        }
        manifest_path = staging_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        verify_backup(staging_dir)

        if key:
            archive_path = target_parent / f"{name}.tar.gz.enc"
            plain_archive = target_parent / f"{name}.tar.gz.tmp"
            partial.extend([plain_archive, archive_path])
            _create_archive(staging_dir, plain_archive)
            encrypt_file(plain_archive, archive_path, key)
            plain_archive.unlink(missing_ok=True)
            checksum_path =             _write_checksum(archive_path)
            partial.append(checksum_path)
            verify_backup(archive_path, settings)
            shutil.rmtree(staging_dir, ignore_errors=True)
            result_path = archive_path
        else:
            result_path = staging_dir

        _prune_old_backups(target_parent, settings.backup_retention_count)
        _run_offsite_command(settings, result_path)
        return result_path
    except BaseException:
        shutil.rmtree(staging_dir, ignore_errors=True)
        for item in partial:
            try:
                item.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _backup_candidates(output_dir: Path) -> list[tuple[float, Path]]:
    items: list[tuple[float, Path]] = []
    for entry in output_dir.iterdir():
        if not entry.name.startswith("genesis-backup-"):
            continue
        is_archive = entry.is_file() and (
            entry.name.endswith(".tar.gz.enc") or entry.name.endswith(".tar.gz")
        )
        if entry.is_dir() or is_archive:
            items.append((entry.stat().st_mtime, entry))
    items.sort(key=lambda item: item[0], reverse=True)
    return items


def _prune_old_backups(output_dir: Path, keep: int) -> list[str]:
    keep = max(1, int(keep))
    removed: list[str] = []
    try:
        items = _backup_candidates(output_dir)
    except OSError:
        return removed
    for _mtime, entry in items[keep:]:
        try:
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()
                sidecar = entry.with_name(entry.name + ".sha256")
                sidecar.unlink(missing_ok=True)
            removed.append(entry.name)
        except OSError:
            logger.warning("backup_prune_failed name=%s", entry.name)
    if removed:
        logger.info("backup_pruned count=%s names=%s", len(removed), ",".join(removed))
    return removed


def _run_offsite_command(settings: Settings, backup_path: Path) -> None:
    command = (settings.backup_offsite_command or "").strip()
    if not command:
        return
    try:
        result = subprocess.run(
            [*shlex.split(command), str(backup_path)],
            capture_output=True,
            text=True,
            timeout=1800,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.error("backup_offsite_failed error_type=%s", type(exc).__name__)
        return
    if result.returncode != 0:
        logger.error(
            "backup_offsite_failed returncode=%s detail=%s",
            result.returncode,
            (result.stderr or "").strip()[-300:],
        )
    else:
        logger.info("backup_offsite_completed backup=%s", backup_path.name)


def verify_backup(backup_dir: str | Path, settings: Settings | None = None) -> dict[str, Any]:
    """Validate structure, hashes, and SQLite integrity of a backup folder or archive."""

    settings = settings or get_settings()
    source = Path(backup_dir).resolve()
    directory, temp_dir = _open_backup_source(source, settings)
    try:
        return _verify_backup_directory(directory)
    finally:
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)


def _verify_backup_directory(directory: Path) -> dict[str, Any]:
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise BackupError("Backup manifest.json is missing.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BackupError(f"Backup manifest cannot be read: {exc}") from None
    if not isinstance(manifest, dict) or manifest.get("format") != BACKUP_FORMAT:
        raise BackupError("Unsupported backup format.")
    database = manifest.get("database")
    if not isinstance(database, dict) or not database.get("filename") or not database.get("sha256"):
        raise BackupError("Backup manifest is missing database details.")
    db_path = directory / str(database["filename"])
    if not db_path.is_file():
        raise BackupError("The database backup file is missing.")
    if db_path.stat().st_size != database.get("size_bytes"):
        raise BackupError("The database backup size does not match the manifest.")
    if sha256_file(db_path) != database.get("sha256"):
        raise BackupError("The database backup hash does not match the manifest.")
    if database.get("dialect") == "sqlite":
        _sqlite_integrity_check(db_path)

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict) or not isinstance(artifacts.get("files"), list):
        raise BackupError("Backup manifest is missing artifact details.")
    artifacts_root = (directory / "artifacts").resolve()
    for entry in artifacts["files"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise BackupError("Backup manifest contains an invalid artifact entry.")
        relative = Path(entry["path"])
        if relative.is_absolute() or ".." in relative.parts or relative.parts[:1] != ("sha256",):
            raise BackupError("Backup manifest contains an unsafe artifact path.")
        file_path = (artifacts_root / relative).resolve()
        if not file_path.is_relative_to(artifacts_root) or not file_path.is_file():
            raise BackupError(f"Artifact file is missing: {entry['path']}")
        if file_path.stat().st_size != entry.get("size_bytes") or sha256_file(file_path) != entry.get("sha256"):
            raise BackupError(f"Artifact file does not match the manifest: {entry['path']}")
    return manifest


def restore_backup(settings: Settings, backup_dir: str | Path, *, force: bool = False) -> dict[str, Any]:
    """Restore a verified backup. Existing data is overwritten only with force=True."""

    if not force:
        raise BackupError("Restore overwrites the configured database. Stop the API and pass --force.")
    source = Path(backup_dir).resolve()
    extracted_dir, temp_dir = _open_backup_source(source, settings)
    try:
        manifest = _verify_backup_directory(extracted_dir)
        directory = extracted_dir
        database = manifest["database"]
        dialect = _database_dialect(settings.database_url)
        if database["dialect"] != dialect:
            raise BackupError(
                f"Backup dialect '{database['dialect']}' does not match configured database '{dialect}'."
            )
        db_backup = directory / str(database["filename"])

        if dialect == "sqlite":
            target = _sqlite_path(settings.database_url)
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix="genesis-restore-", suffix=".db", dir=target.parent)
            os.close(fd)
            try:
                shutil.copyfile(db_backup, temp_name)
                _sqlite_integrity_check(Path(temp_name))
                os.replace(temp_name, target)
            except BaseException:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise
            # Old WAL files would belong to the previous database generation.
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{target}{suffix}")
                if sidecar.exists():
                    sidecar.unlink()
        else:
            libpq_url, env = _postgres_connection(settings.database_url)
            tool = _postgres_tool("pg_restore")
            result = subprocess.run(
                [
                    tool,
                    "--clean",
                    "--if-exists",
                    "--no-owner",
                    "--no-privileges",
                    "--single-transaction",
                    "--exit-on-error",
                    f"--dbname={libpq_url}",
                    str(db_backup),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                raise BackupError(f"pg_restore failed: {result.stderr.strip()[-500:]}")

        artifact_root = Path(settings.artifact_root).resolve()
        for entry in manifest.get("artifacts", {}).get("files", []):
            relative = Path(entry["path"])
            source_file = directory / "artifacts" / relative
            destination = (artifact_root / relative).resolve()
            if not destination.is_relative_to(artifact_root):
                raise BackupError("Backup manifest contains an unsafe artifact path.")
            if destination.is_file():
                if (
                    destination.stat().st_size == entry.get("size_bytes")
                    and sha256_file(destination) == entry.get("sha256")
                ):
                    continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix="artifact-restore-", dir=destination.parent)
            os.close(fd)
            try:
                shutil.copyfile(source_file, temp_name)
                os.replace(temp_name, destination)
            except BaseException:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise
        return manifest
    finally:
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.ops.backup",
        description="Back up, verify, or restore the GCG Genesis database and artifact store.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    backup_parser = subparsers.add_parser("backup", help="Create a verified backup")
    backup_parser.add_argument("--output", default="backups", help="Directory that receives the backup")
    backup_parser.add_argument(
        "--keep", type=int, default=None, help="Override GENESIS_BACKUP_RETENTION_COUNT"
    )

    verify_parser = subparsers.add_parser("verify", help="Verify a backup folder or archive")
    verify_parser.add_argument("backup_dir")

    restore_parser = subparsers.add_parser("restore", help="Restore a backup (stop the API first)")
    restore_parser.add_argument("backup_dir")
    restore_parser.add_argument("--force", action="store_true", help="Confirm overwriting the current database")

    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        if args.command == "backup":
            if args.keep is not None:
                settings.backup_retention_count = max(1, args.keep)
            path = create_backup(settings, args.output)
            print(f"Backup created: {path}")
        elif args.command == "verify":
            manifest = verify_backup(args.backup_dir, settings)
            print(
                f"Backup OK: {manifest['created_at']} "
                f"({len(manifest['artifacts']['files'])} artifact files)"
            )
        elif args.command == "restore":
            restore_backup(settings, args.backup_dir, force=args.force)
            print(f"Restore completed from {args.backup_dir}")
        return 0
    except BackupError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
