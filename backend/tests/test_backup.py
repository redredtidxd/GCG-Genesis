import json
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.config import Settings
from app.core.storage import ArtifactStore
from app.core.utils import new_id, utcnow
from app.db.base import Base
from app.models.artifact import Artifact
from app.models.project import Project
from app.models.user import User
from app.ops.backup import (
    BackupError,
    create_backup,
    main,
    restore_backup,
    verify_backup,
)


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        database_url=f"sqlite:///{(tmp_path / 'source.db').as_posix()}",
        artifact_root=str(tmp_path / "artifacts"),
        _env_file=None,
    )


def _seed_database(settings: Settings) -> tuple[str, str]:
    engine = create_engine(settings.database_url)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    store = ArtifactStore(settings.artifact_root)
    data = b"backup artifact bytes\n"
    sha256, key = store.write(data)
    user_id = new_id()
    project_id = new_id()
    with session_factory() as db:
        db.add(
            User(
                id=user_id,
                email="backup@gcg.example",
                name="Backup Owner",
                password_hash="not-used-in-this-test",
                role="owner",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            Artifact(
                id=new_id(),
                owner_id=user_id,
                sha256=sha256,
                size_bytes=len(data),
                media_type="text/plain",
                filename="backup.txt",
                kind="dataset_source",
                storage_key=key,
                created_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            Project(
                id=project_id,
                owner_id=user_id,
                name="Backed Up Project",
                identifier="backed-up-project",
                description="",
                objective="pretraining",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.commit()
    engine.dispose()
    return user_id, project_id


def test_sqlite_backup_verify_and_restore_roundtrip(tmp_path):
    settings = _make_settings(tmp_path)
    user_id, project_id = _seed_database(settings)
    artifact_file = tmp_path / "artifacts" / "sha256"
    assert list(artifact_file.rglob("*"))

    backup_dir = create_backup(settings, tmp_path / "backups")
    manifest = verify_backup(backup_dir)
    assert manifest["format"] == "genesis.backup.v1"
    assert manifest["database"]["dialect"] == "sqlite"
    assert manifest["database"]["filename"] == "database.sqlite"
    assert len(manifest["artifacts"]["files"]) == 1
    artifact_rel = manifest["artifacts"]["files"][0]["path"]
    assert (backup_dir / "artifacts" / artifact_rel).is_file()
    assert (backup_dir / "database.sqlite").is_file()

    # Change the live database and delete the live artifact after the backup.
    engine = create_engine(settings.database_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        db.add(
            Project(
                id=new_id(),
                owner_id=user_id,
                name="Added After Backup",
                identifier="added-after-backup",
                description="",
                objective="experimental",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.commit()
    engine.dispose()
    ArtifactStore(settings.artifact_root).remove(artifact_rel)
    assert not ArtifactStore(settings.artifact_root).exists(artifact_rel)

    with pytest.raises(BackupError):
        restore_backup(settings, backup_dir, force=False)

    restored = restore_backup(settings, backup_dir, force=True)
    assert restored["created_at"] == manifest["created_at"]

    connection = sqlite3.connect(str(tmp_path / "source.db"))
    try:
        projects = connection.execute("SELECT identifier FROM projects ORDER BY identifier").fetchall()
        users = connection.execute("SELECT id FROM users").fetchall()
    finally:
        connection.close()
    assert projects == [("backed-up-project",)]
    assert users == [(user_id,)]
    # No stale WAL files remain after a restore.
    assert not Path(f"{tmp_path / 'source.db'}-wal").exists()
    assert not Path(f"{tmp_path / 'source.db'}-shm").exists()
    assert ArtifactStore(settings.artifact_root).exists(artifact_rel)
    assert ArtifactStore(settings.artifact_root).read(artifact_rel) == b"backup artifact bytes\n"


def test_backup_verification_detects_tampering(tmp_path):
    settings = _make_settings(tmp_path)
    _seed_database(settings)
    backup_dir = create_backup(settings, tmp_path / "backups")

    database_file = backup_dir / "database.sqlite"
    original = database_file.read_bytes()
    database_file.write_bytes(original + b"tampered")
    with pytest.raises(BackupError):
        verify_backup(backup_dir)
    database_file.write_bytes(original)

    manifest_path = backup_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifact_entry = manifest["artifacts"]["files"][0]
    artifact_path = backup_dir / "artifacts" / artifact_entry["path"]
    artifact_path.write_bytes(b"changed")
    with pytest.raises(BackupError):
        verify_backup(backup_dir)

    artifact_entry["path"] = "../../outside.txt"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(BackupError):
        verify_backup(backup_dir)


def test_backup_cli_commands(tmp_path, monkeypatch, capsys):
    settings = _make_settings(tmp_path)
    _seed_database(settings)
    import app.ops.backup as backup_module

    monkeypatch.setattr(backup_module, "get_settings", lambda: settings)
    output = tmp_path / "backups"
    assert main(["backup", "--output", str(output)]) == 0
    created = Path(capsys.readouterr().out.strip().split("Backup created: ", 1)[1])
    assert created.is_dir()

    assert main(["verify", str(created)]) == 0
    assert "Backup OK" in capsys.readouterr().out

    assert main(["restore", str(created)]) == 1
    assert "pass --force" in capsys.readouterr().err

    assert main(["restore", str(created), "--force"]) == 0
    assert "Restore completed" in capsys.readouterr().out
