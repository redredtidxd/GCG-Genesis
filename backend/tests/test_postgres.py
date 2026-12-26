"""PostgreSQL integration tests.

These tests are skipped unless ``GENESIS_TEST_POSTGRES_URL`` points to a disposable
PostgreSQL database. Run them against a temporary server; the test deletes rows.
"""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.config import get_settings
from app.core.migrations import run_migrations
from app.db.base import Base
from app.db.session import create_app_engine, get_db
from app.main import create_app
from tests.conftest import OWNER_PAYLOAD
from tests.helpers import API, make_model_config
from tests.test_training_api import _payload, _setup_training_ready

PG_URL = os.environ.get("GENESIS_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(
    not PG_URL, reason="Set GENESIS_TEST_POSTGRES_URL to run PostgreSQL integration tests."
)


def test_postgres_end_to_end(monkeypatch):
    artifact_root = tempfile.mkdtemp(prefix="gcg-genesis-pg-artifacts-")
    monkeypatch.setenv("GENESIS_DATABASE_URL", PG_URL or "")
    monkeypatch.setenv("GENESIS_ARTIFACT_ROOT", artifact_root)
    monkeypatch.setenv("GENESIS_AUTO_MIGRATE", "false")
    get_settings.cache_clear()
    engine = None
    try:
        settings = get_settings()
        run_migrations(settings)
        engine = create_app_engine(PG_URL or "")
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(table.delete())
        session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

        def override_get_db():
            db = session_factory()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        application = create_app()
        application.dependency_overrides[get_db] = override_get_db
        with TestClient(application) as client:
            setup = client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD)
            assert setup.status_code == 201, setup.text
            owner = {"X-CSRF-Token": setup.json()["csrf_token"]}

            project_response = client.post(
                f"{API}/projects",
                json={
                    "name": "PostgreSQL Project",
                    "identifier": "postgres-project",
                    "description": "Integration check.",
                    "objective": "pretraining",
                },
                headers=owner,
            )
            assert project_response.status_code == 201, project_response.text
            project = project_response.json()

            model_response = client.post(
                f"{API}/models",
                json={
                    "project_id": project["id"],
                    "name": "uNexus PG",
                    "identifier": "unexus-pg",
                    "series": "U",
                    "description": "",
                },
                headers=owner,
            )
            assert model_response.status_code == 201, model_response.text
            model = model_response.json()
            version_response = client.post(
                f"{API}/models/{model['id']}/versions",
                json={"version": "v0.1", "config": make_model_config()},
                headers=owner,
            )
            assert version_response.status_code == 201, version_response.text
            version = version_response.json()
            assert version["param_count"] == 88640

            export_response = client.get(
                f"{API}/models/{model['id']}/versions/{version['id']}/export"
            )
            assert export_response.status_code == 200
            exported = export_response.json()
            imported = client.post(
                f"{API}/models/import",
                json={
                    "project_id": project["id"],
                    "name": "uNexus PG Imported",
                    "identifier": "unexus-pg-imported",
                    "series": exported["series"],
                    "description": "",
                    "version": exported["version"],
                    "config": exported["config"],
                },
                headers=owner,
            )
            assert imported.status_code == 201, imported.text
            assert imported.json()["versions"][0]["param_count"] == 88640

            dataset_response = client.post(
                f"{API}/datasets",
                json={
                    "project_id": project["id"],
                    "name": "PG Corpus",
                    "identifier": "pg-corpus",
                    "description": "",
                },
                headers=owner,
            )
            assert dataset_response.status_code == 201, dataset_response.text
            dataset = dataset_response.json()
            content = ("alpha\n\nhello world\nhello   world\nbeta\n" * 1).encode("utf-8")
            imported_version = client.post(
                f"{API}/datasets/{dataset['id']}/versions/import",
                files={"file": ("pg.txt", content, "text/plain")},
                data={"version": "v0.1", "notes": "PostgreSQL import."},
                headers=owner,
            )
            assert imported_version.status_code == 201, imported_version.text
            dataset_version = imported_version.json()
            assert dataset_version["record_count"] == 4
            assert dataset_version["duplicate_count"] == 1
            assert dataset_version["empty_count"] == 1

            split = client.post(
                f"{API}/datasets/{dataset['id']}/versions/{dataset_version['id']}/split",
                json={"seed": 42, "train_percent": 80, "validation_percent": 10, "test_percent": 10},
                headers=owner,
            )
            assert split.status_code == 200, split.text
            split_body = split.json()
            assert (
                split_body["train_count"] + split_body["validation_count"] + split_body["test_count"]
                == 3
            )

            search = client.get(
                f"{API}/datasets/{dataset['id']}/versions/{dataset_version['id']}/records"
                "?duplicate=only&search=hello"
            )
            assert search.status_code == 200
            assert search.json()["total"] == 1

            resources = client.get(f"{API}/resources").json()
            assert resources["counts"]["models"] == 2
            assert resources["counts"]["model_versions"] == 2
            assert resources["counts"]["dataset_versions"] == 1
            assert resources["counts"]["dataset_records"] == 4
            assert resources["counts"]["jobs_total"] == 1
            assert resources["storage"]["used_bytes"] == len(content)

            audit = client.get(f"{API}/audit?limit=100").json()
            actions = {item["action"] for item in audit["items"]}
            assert {
                "project.created",
                "model.created",
                "model.version_created",
                "model.imported",
                "dataset.version_imported",
                "dataset.split_created",
            } <= actions

            deleted = client.delete(f"{API}/projects/{project['id']}", headers=owner)
            assert deleted.status_code == 204
            assert client.get(f"{API}/projects/{project['id']}").status_code == 404
            assert client.get(f"{API}/models/{model['id']}").status_code == 404
            assert client.get(f"{API}/datasets/{dataset['id']}").status_code == 404
            resources = client.get(f"{API}/resources").json()
            assert resources["storage"]["used_bytes"] == 0
            assert resources["counts"]["model_versions"] == 0
            assert resources["counts"]["dataset_records"] == 0
            assert resources["counts"]["jobs_total"] == 0
    finally:
        if engine is not None:
            engine.dispose()
        get_settings.cache_clear()


def test_postgres_backup_and_restore(tmp_path, monkeypatch):
    import shutil

    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.core.config import Settings
    from app.core.storage import ArtifactStore
    from app.core.utils import new_id, utcnow
    from app.models.project import Project
    from app.models.user import User
    from app.ops.backup import BackupError, create_backup, restore_backup, verify_backup

    if not shutil.which("pg_dump") or not shutil.which("pg_restore"):
        pytest.skip("pg_dump and pg_restore must be on PATH for the PostgreSQL backup test.")

    artifact_root = tmp_path / "artifacts"
    settings = Settings(
        environment="test",
        database_url=PG_URL or "",
        artifact_root=str(artifact_root),
        _env_file=None,
    )
    run_migrations(settings)
    engine = create_app_engine(PG_URL or "")
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())

    store = ArtifactStore(artifact_root)
    data = b"postgres backup artifact\n"
    sha256, key = store.write(data)
    store.remove(key)  # keep only the backup copy separate from any earlier run
    sha256, key = store.write(data)

    user_id = new_id()
    with Session(engine) as db:
        db.add(
            User(
                id=user_id,
                email="pg-backup@gcg.example",
                name="PG Backup Owner",
                password_hash="not-used-in-this-test",
                role="owner",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            Project(
                id=new_id(),
                owner_id=user_id,
                name="PG Backup Project",
                identifier="pg-backup-project",
                description="",
                objective="pretraining",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.commit()
    engine.dispose()

    backup_dir = create_backup(settings, tmp_path / "backups")
    manifest = verify_backup(backup_dir)
    assert manifest["database"]["dialect"] == "postgresql"
    assert (backup_dir / "database.dump").is_file()
    assert len(manifest["artifacts"]["files"]) == 1

    engine = create_app_engine(PG_URL or "")
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    engine.dispose()
    store.remove(key)

    with pytest.raises(BackupError):
        restore_backup(settings, backup_dir, force=False)
    restore_backup(settings, backup_dir, force=True)

    engine = create_app_engine(PG_URL or "")
    try:
        with engine.connect() as connection:
            projects = connection.execute(text("SELECT identifier FROM projects")).scalars().all()
            users = connection.execute(text("SELECT id FROM users")).scalars().all()
    finally:
        engine.dispose()
    assert projects == ["pg-backup-project"]
    assert users == [user_id]
    assert store.exists(key)
    assert store.read(key) == data


def test_postgres_training_checkpoints_constraints_lifecycle_and_resume(monkeypatch):
    """M5 prepared PG test: checkpoint rows, indexes, concurrent claim, and CPU resume."""

    from concurrent.futures import ThreadPoolExecutor

    import pytest as _pytest
    from sqlalchemy import inspect

    from app.engine.checkpointing.storage import CheckpointStorage
    from app.worker.training_worker import claim_job, process_claimed_job, run_worker_once

    _pytest.importorskip("torch")
    artifact_root = tempfile.mkdtemp(prefix="gcg-genesis-pg-checkpoint-artifacts-")
    monkeypatch.setenv("GENESIS_DATABASE_URL", PG_URL or "")
    monkeypatch.setenv("GENESIS_ARTIFACT_ROOT", artifact_root)
    monkeypatch.setenv("GENESIS_AUTO_MIGRATE", "false")
    monkeypatch.setenv("GENESIS_TRAINING_INLINE_EXECUTION", "false")
    get_settings.cache_clear()
    engine = None
    try:
        settings = get_settings()
        run_migrations(settings)
        engine = create_app_engine(PG_URL or "")
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(table.delete())
        session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

        def override_get_db():
            db = session_factory()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        application = create_app()
        application.dependency_overrides[get_db] = override_get_db
        with TestClient(application) as client:
            setup = client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD)
            assert setup.status_code == 201, setup.text
            owner = {"X-CSRF-Token": setup.json()["csrf_token"]}
            env = _setup_training_ready(
                client, owner, identifier="pg-cp", dataset_identifier="pg-cp-corpus"
            )

            inspector = inspect(engine)
            indexes = {item["name"] for item in inspector.get_indexes("checkpoints")}
            assert "uq_checkpoints_latest_full" in indexes
            assert "ix_checkpoints_job_created" in indexes
            unique_constraints = {
                item["name"] for item in inspector.get_unique_constraints("checkpoints")
            }
            assert "uq_checkpoints_job_step_type_trigger" in unique_constraints
            job_unique = {
                item["name"] for item in inspector.get_unique_constraints("training_jobs")
            }
            job_indexes = {item["name"] for item in inspector.get_indexes("training_jobs")}
            # PostgreSQL exposes the partial unique index as an index, not as a table constraint.
            assert "uq_training_jobs_active_config" in job_indexes or any(
                "active" in (name or "") for name in job_unique
            )

            payload = _payload(
                env,
                max_steps=2,
                checkpoint_interval_steps=1,
                eval_interval_steps=1000,
            )
            created = client.post(f"{API}/training/jobs", json=payload, headers=owner)
            assert created.status_code == 202, created.text
            job_id = created.json()["id"]
            assert (
                client.post(f"{API}/training/jobs/{job_id}/start", headers=owner).status_code
                == 202
            )
            assert (
                run_worker_once(session_factory=session_factory, worker_id="pg-worker-1", job_id=job_id)
                == job_id
            )
            detail = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
            assert detail["status"] == "completed" and detail["current_step"] == 2
            checkpoints = client.get(
                f"{API}/training/checkpoints", params={"training_job_id": job_id}, headers=owner
            ).json()
            assert checkpoints["total"] == 2
            by_step = {item["step"]: item for item in checkpoints["items"]}
            latest = by_step[2]
            assert latest["is_latest"] is True and latest["can_resume"] is False
            resume_cp = by_step[1]
            assert resume_cp["can_resume"] is True
            verified = client.post(
                f"{API}/training/checkpoints/{resume_cp['id']}/verify", headers=owner
            )
            assert verified.status_code == 200 and verified.json()["verification_status"] == "verified"

            # Concurrent worker claiming on PostgreSQL: exactly one worker wins.
            second = client.post(f"{API}/training/jobs", json=payload, headers=owner)
            assert second.status_code == 202, second.text
            second_id = second.json()["id"]
            assert (
                client.post(f"{API}/training/jobs/{second_id}/start", headers=owner).status_code
                == 202
            )

            def claim(worker_id):
                with session_factory() as db:
                    claimed = claim_job(db, second_id, worker_id=worker_id)
                    if claimed is None:
                        return None
                    outcome = process_claimed_job(db, claimed, worker_id=worker_id)
                    return worker_id, outcome

            with ThreadPoolExecutor(max_workers=2) as pool:
                claim_results = list(pool.map(claim, ["pg-a", "pg-b"]))
            winners = [item for item in claim_results if item is not None]
            assert len(winners) == 1, claim_results
            assert winners[0][1] == "completed"
            assert run_worker_once(session_factory=session_factory, worker_id="pg-c") is None

            resumed = client.post(
                f"{API}/training/checkpoints/{resume_cp['id']}/resume",
                json={"mode": "full"},
                headers=owner,
            )
            assert resumed.status_code == 202, resumed.text
            resumed_id = resumed.json()["id"]
            assert resumed.json()["current_step"] == 1
            assert (
                client.post(f"{API}/training/jobs/{resumed_id}/start", headers=owner).status_code
                == 202
            )
            assert (
                run_worker_once(session_factory=session_factory, worker_id="pg-resume", job_id=resumed_id)
                == resumed_id
            )
            resumed_detail = client.get(f"{API}/training/jobs/{resumed_id}", headers=owner).json()
            assert resumed_detail["status"] == "completed" and resumed_detail["current_step"] == 2
            metrics = client.get(f"{API}/training/jobs/{resumed_id}/metrics", headers=owner).json()
            assert [item["step"] for item in metrics["items"] if item["kind"] == "train"] == [1, 2]
            assert latest["is_latest"] is True
            pinned = client.post(
                f"{API}/training/checkpoints/{latest['id']}/pin",
                json={"pinned": True},
                headers=owner,
            )
            assert pinned.status_code == 200 and pinned.json()["pinned"] is True
            assert (
                client.delete(
                    f"{API}/training/checkpoints/{latest['id']}?confirm=true", headers=owner
                ).status_code
                == 409
            )
            assert (
                client.post(
                    f"{API}/training/checkpoints/{latest['id']}/pin",
                    json={"pinned": False},
                    headers=owner,
                ).status_code
                == 200
            )
            assert (
                client.delete(
                    f"{API}/training/checkpoints/{latest['id']}?confirm=true", headers=owner
                ).status_code
                == 204
            )
            storage = client.get(f"{API}/training/checkpoints/storage", headers=owner).json()
            assert storage["checkpoint_count"] >= 3
            assert CheckpointStorage(settings.artifact_root).staging_root.exists() is False or list(
                CheckpointStorage(settings.artifact_root).staging_root.iterdir()
            ) == []
    finally:
        if engine is not None:
            engine.dispose()
        get_settings.cache_clear()


def test_postgres_worker_orchestration_events_experiments_and_evaluations(monkeypatch):
    """M6 prepared PG test: orchestration schema, enrollment, concurrent scheduling/claim,
    reservations, events pagination, experiments, and evaluation execution."""

    import threading
    from concurrent.futures import ThreadPoolExecutor

    import pytest as _pytest
    from sqlalchemy import inspect, select

    from app.models.experiment import Experiment
    from app.models.training import TrainingJob
    from app.models.worker import ResourceReservation, Worker
    from app.services import event_service
    from app.worker.executor import WorkerExecutor
    from app.worker.scheduler import WorkerScheduler
    from app.worker.training_worker import claim_job, process_claimed_job
    from tests.test_worker_system import _cpu_caps, _enroll, _heartbeat, _register_worker

    _pytest.importorskip("torch")
    artifact_root = tempfile.mkdtemp(prefix="gcg-genesis-pg-m6-artifacts-")
    monkeypatch.setenv("GENESIS_DATABASE_URL", PG_URL or "")
    monkeypatch.setenv("GENESIS_ARTIFACT_ROOT", artifact_root)
    monkeypatch.setenv("GENESIS_AUTO_MIGRATE", "false")
    monkeypatch.setenv("GENESIS_TRAINING_INLINE_EXECUTION", "false")
    monkeypatch.setenv("GENESIS_EVALUATION_INLINE_EXECUTION", "false")
    get_settings.cache_clear()
    engine = None
    try:
        settings = get_settings()
        run_migrations(settings)
        engine = create_app_engine(PG_URL or "")
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(table.delete())
        session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

        def override_get_db():
            db = session_factory()
            try:
                yield db
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        application = create_app()
        application.dependency_overrides[get_db] = override_get_db
        with TestClient(application) as client:
            setup = client.post(f"{API}/auth/setup", json=OWNER_PAYLOAD)
            assert setup.status_code == 201, setup.text
            owner = {"X-CSRF-Token": setup.json()["csrf_token"]}

            # Schema: M6 tables, indexes, and foreign keys exist after migrations.
            inspector = inspect(engine)
            expected_tables = {
                "workers",
                "worker_tokens",
                "worker_events",
                "resource_reservations",
                "job_events",
                "experiments",
                "evaluation_runs",
            }
            assert expected_tables <= set(inspector.get_table_names())
            job_columns = {item["name"] for item in inspector.get_columns("training_jobs")}
            assert {
                "experiment_id",
                "priority",
                "assigned_worker_id",
                "schedule_reason",
                "lease_fence",
                "resource_requirements",
            } <= job_columns
            job_event_fks = {
                item["referred_table"] for item in inspector.get_foreign_keys("job_events")
            }
            assert {"users", "training_jobs"} <= job_event_fks
            worker_indexes = {item["name"] for item in inspector.get_indexes("worker_events")}
            assert any("owner" in name for name in worker_indexes)
            event_indexes = {item["name"] for item in inspector.get_indexes("job_events")}
            assert any("owner" in name and "id" in name for name in event_indexes)
            reservation_indexes = {
                item["name"] for item in inspector.get_indexes("resource_reservations")
            }
            assert any("worker" in name and "status" in name for name in reservation_indexes)

            env = _setup_training_ready(
                client, owner, identifier="pg-m6", dataset_identifier="pg-m6-corpus"
            )

            # Worker registration, one-time enrollment, and authenticated heartbeat.
            registration = _register_worker(client, owner, name="pg-worker")
            enrolled = _enroll(client, registration["enrollment_token"], _cpu_caps())
            assert enrolled.status_code == 200, enrolled.text
            worker_id = enrolled.json()["worker_id"]
            token = enrolled.json()["worker_token"]
            assert _enroll(client, registration["enrollment_token"]).status_code == 401
            assert _heartbeat(client, token).status_code == 200
            with session_factory() as db:
                worker_row = db.get(Worker, worker_id)
                assert worker_row.status == "online" and worker_row.cpu_count == 4
                owner_id = worker_row.owner_id

            # Experiment and training job; keep job queued for concurrent scheduler passes.
            experiment = client.post(
                f"{API}/experiments",
                json={"project_id": env["project"]["id"], "name": "PG M6 experiment"},
                headers=owner,
            )
            assert experiment.status_code == 201, experiment.text
            experiment_id = experiment.json()["id"]
            assert (
                client.post(f"{API}/workers/{worker_id}/disable", headers=owner).status_code
                == 200
            )
            job_response = client.post(
                f"{API}/training/jobs",
                json={
                    **_payload(env, max_steps=2, checkpoint_interval_steps=1),
                    "experiment_id": experiment_id,
                    "priority": "high",
                },
                headers=owner,
            )
            assert job_response.status_code == 202, job_response.text
            job_id = job_response.json()["id"]
            assert client.post(f"{API}/training/jobs/{job_id}/start", headers=owner).status_code == 202
            assert (
                client.post(f"{API}/workers/{worker_id}/enable", headers=owner).status_code
                == 200
            )

            # Concurrent scheduler passes must assign the job exactly once.
            barrier = threading.Barrier(2, timeout=15)

            def assign_pass():
                barrier.wait()
                with session_factory() as db:
                    return WorkerScheduler().assign_queued_jobs(db, owner_id=owner_id)

            with ThreadPoolExecutor(max_workers=2) as pool:
                assigned_counts = list(pool.map(lambda _: assign_pass(), range(2)))
            assert sum(assigned_counts) == 1, assigned_counts
            with session_factory() as db:
                job_row = db.get(TrainingJob, job_id)
                assert job_row.assigned_worker_id == worker_id
                active_reservations = list(
                    db.scalars(
                        select(ResourceReservation).where(
                            ResourceReservation.training_job_id == job_id,
                            ResourceReservation.status == "active",
                        )
                    )
                )
                assert len(active_reservations) == 2
                assigned_events = [
                    item
                    for item in event_service.list_events(
                        db, owner_id, training_job_id=job_id, limit=200
                    ).items
                    if item.event_type == "job.assigned"
                ]
                assert len(assigned_events) == 1

            # Concurrent atomic claim on PostgreSQL: exactly one session wins.
            claim_barrier = threading.Barrier(2, timeout=15)

            def claim_once(name):
                claim_barrier.wait()
                with session_factory() as db:
                    claimed = claim_job(
                        db, job_id, worker_id=worker_id, require_assignment=True
                    )
                    return name, claimed is not None

            with ThreadPoolExecutor(max_workers=2) as pool:
                claim_results = list(pool.map(claim_once, ["a", "b"]))
            assert sum(1 for _, won in claim_results if won) == 1, claim_results

            # Execute real CPU training on the assigned worker and finalize reservations.
            with session_factory() as db:
                row = db.get(TrainingJob, job_id)
                outcome = process_claimed_job(
                    db, row, worker_id=worker_id, fence=int(row.lease_fence)
                )
                assert outcome == "completed"
            done = client.get(f"{API}/training/jobs/{job_id}", headers=owner).json()
            assert done["status"] == "completed" and done["current_step"] == 2
            with session_factory() as db:
                active = list(
                    db.scalars(
                        select(ResourceReservation).where(
                            ResourceReservation.training_job_id == job_id,
                            ResourceReservation.status == "active",
                        )
                    )
                )
                assert active == []

            # Event pagination is stable, owner-scoped, and cursor based.
            first_page = client.get(
                f"{API}/training/jobs/{job_id}/events",
                params={"after_id": 0, "limit": 2},
                headers=owner,
            ).json()
            assert len(first_page["items"]) == 2 and first_page["has_more"] is True
            second_page = client.get(
                f"{API}/training/jobs/{job_id}/events",
                params={"after_id": first_page["next_cursor"], "limit": 100},
                headers=owner,
            ).json()
            ids = [item["id"] for item in first_page["items"] + second_page["items"]]
            assert ids == sorted(ids) and len(ids) == len(set(ids))
            assert all(item["id"] > first_page["next_cursor"] for item in second_page["items"])

            # Experiment detail and evaluation execution through the worker executor.
            exp_detail = client.get(f"{API}/experiments/{experiment_id}", headers=owner).json()
            assert exp_detail["training_run_count"] == 1
            checkpoints = client.get(
                f"{API}/training/checkpoints",
                params={"training_job_id": job_id},
                headers=owner,
            ).json()
            full_cp = max(
                (item for item in checkpoints["items"] if item["checkpoint_type"] == "full"),
                key=lambda item: item["step"],
            )
            evaluation = client.post(
                f"{API}/evaluations",
                json={
                    "project_id": env["project"]["id"],
                    "experiment_id": experiment_id,
                    "name": "PG eval",
                    "model_id": env["model"]["id"],
                    "model_version_id": env["model_version"]["id"],
                    "checkpoint_id": full_cp["id"],
                    "dataset_version_id": env["version"]["id"],
                    "pipeline_run_id": env["pipeline_run"]["id"],
                    "split": "validation",
                    "config": {"micro_batch_size": 2, "max_sequences": 4},
                },
                headers=owner,
            )
            assert evaluation.status_code == 202, evaluation.text
            eval_id = evaluation.json()["id"]
            executor = WorkerExecutor(
                worker_id=worker_id,
                owner_id=owner_id,
                session_factory=session_factory,
                supervised=False,
            )
            assert executor.run_once() is not None
            eval_done = client.get(f"{API}/evaluations/{eval_id}", headers=owner).json()
            assert eval_done["status"] == "completed", eval_done
            assert eval_done["metrics"]["loss"] > 0
            with session_factory() as db:
                assert db.get(Experiment, experiment_id) is not None
    finally:
        if engine is not None:
            engine.dispose()
        get_settings.cache_clear()
