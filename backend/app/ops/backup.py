"""Database and artifact backup, verification, and restore.

Usage (from the backend directory):

    python -m app.ops.backup backup --output backups
    python -m app.ops.backup verify backups/genesis-backup-YYYYMMDD-HHMMSS
    python -m app.ops.backup restore backups/genesis-backup-YYYYMMDD-HHMMSS --force

Stop the API before a restore. SQLite backups use the online backup API, so they are
consistent while the API runs. PostgreSQL backups call ``pg_dump`` and restores call
``pg_restore``; both tools must be on PATH. Backups are not encrypted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

from app import __version__
from app.core.config import Settings, get_settings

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


def _unique_backup_dir(output_dir: Path, timestamp: str) -> Path:
    candidate = output_dir / f"genesis-backup-{timestamp}"
    suffix = 1
    while candidate.exists():
        candidate = output_dir / f"genesis-backup-{timestamp}-{suffix}"
        suffix += 1
    return candidate


def create_backup(settings: Settings, output_dir: str | Path) -> Path:
    """Create a verified backup directory containing the database and artifacts."""

    dialect = _database_dialect(settings.database_url)
    artifact_root = Path(settings.artifact_root)
    target_parent = Path(output_dir).resolve()
    target_parent.mkdir(parents=True, exist_ok=True)
    backup_dir = _unique_backup_dir(
        target_parent, datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    )
    backup_dir.mkdir(parents=False)
    try:
        if dialect == "sqlite":
            source = _sqlite_path(settings.database_url)
            if not source.is_file():
                raise BackupError(f"SQLite database not found at {source}.")
            db_filename = "database.sqlite"
            db_path = backup_dir / db_filename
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
            db_path = backup_dir / db_filename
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
                destination = backup_dir / "artifacts" / entry["path"]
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
        manifest_path = backup_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        verify_backup(backup_dir)
        return backup_dir
    except BaseException:
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise


def verify_backup(backup_dir: str | Path) -> dict[str, Any]:
    """Validate structure, hashes, and SQLite integrity of a backup directory."""

    directory = Path(backup_dir).resolve()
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
    directory = Path(backup_dir).resolve()
    manifest = verify_backup(directory)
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
        source = directory / "artifacts" / relative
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
            shutil.copyfile(source, temp_name)
            os.replace(temp_name, destination)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.ops.backup",
        description="Back up, verify, or restore the GCG Genesis database and artifact store.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    backup_parser = subparsers.add_parser("backup", help="Create a verified backup")
    backup_parser.add_argument("--output", default="backups", help="Directory that receives the backup folder")

    verify_parser = subparsers.add_parser("verify", help="Verify a backup folder")
    verify_parser.add_argument("backup_dir")

    restore_parser = subparsers.add_parser("restore", help="Restore a backup (stop the API first)")
    restore_parser.add_argument("backup_dir")
    restore_parser.add_argument("--force", action="store_true", help="Confirm overwriting the current database")

    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        if args.command == "backup":
            path = create_backup(settings, args.output)
            print(f"Backup created: {path}")
        elif args.command == "verify":
            manifest = verify_backup(args.backup_dir)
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
