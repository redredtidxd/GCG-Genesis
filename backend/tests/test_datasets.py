import hashlib
import json

from fastapi.testclient import TestClient

from app.core.storage import ArtifactStore
from app.core.utils import new_id, utcnow
from app.models.artifact import Artifact
from app.models.dataset import Dataset, DatasetVersion
from app.models.project import Project
from app.models.user import User
from tests.helpers import (
    API,
    create_dataset,
    create_project,
    upload_version,
)


def _storage_key(sha256: str) -> str:
    return f"sha256/{sha256[:2]}/{sha256}"


def _records(client, headers, dataset_id, version_id, query=""):
    response = client.get(
        f"{API}/datasets/{dataset_id}/versions/{version_id}/records{query}", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_txt_import_creates_version_with_real_statistics(client, owner):
    project = create_project(client, owner)
    dataset = create_dataset(client, owner, project["id"], name="Tiny corpus", identifier="tiny-corpus")
    assert dataset["version_count"] == 0
    assert dataset["latest_version"] is None

    content = "hello world\n\nhello   world\nSecond line\n"
    raw = content.encode("utf-8")
    response = upload_version(
        client,
        owner,
        dataset["id"],
        filename="corpus.txt",
        content=raw,
        version="v0.1",
        notes="First import.",
    )
    assert response.status_code == 201, response.text
    version = response.json()
    assert version["format"] == "txt"
    assert version["version"] == "v0.1"
    assert version["source_filename"] == "corpus.txt"
    assert version["text_field"] is None
    assert version["notes"] == "First import."
    assert version["byte_size"] == len(raw)
    assert version["sha256"] == hashlib.sha256(raw).hexdigest()
    assert version["encoding"] == "utf-8"
    assert version["record_count"] == 3
    assert version["unique_count"] == 2
    assert version["duplicate_count"] == 1
    assert version["empty_count"] == 1
    assert version["malformed_count"] == 0
    assert version["char_count"] == 35
    assert version["token_count"] is None
    assert version["issues"] == []
    assert version["split"] is None
    assert version["train_count"] == version["validation_count"] == version["test_count"] == 0

    store = ArtifactStore()
    key = _storage_key(version["sha256"])
    assert store.exists(key)
    assert store.read(key) == raw

    detail = client.get(f"{API}/datasets/{dataset['id']}").json()
    assert detail["version_count"] == 1
    assert detail["latest_version"]["id"] == version["id"]
    assert detail["latest_version"]["has_split"] is False
    assert detail["versions"][0]["id"] == version["id"]

    records = _records(client, owner, dataset["id"], version["id"])
    assert records["total"] == 3
    assert [item["record_index"] for item in records["items"]] == [0, 1, 2]
    assert [item["line_no"] for item in records["items"]] == [1, 3, 4]
    assert [item["text"] for item in records["items"]] == ["hello world", "hello   world", "Second line"]
    assert [item["is_duplicate"] for item in records["items"]] == [False, True, False]
    assert all(item["split"] is None for item in records["items"])

    only_duplicates = _records(client, owner, dataset["id"], version["id"], "?duplicate=only")
    assert only_duplicates["total"] == 1
    assert only_duplicates["items"][0]["record_index"] == 1

    unique = _records(client, owner, dataset["id"], version["id"], "?duplicate=exclude")
    assert unique["total"] == 2

    search = _records(client, owner, dataset["id"], version["id"], "?search=SECOND")
    assert search["total"] == 1
    assert search["items"][0]["text"] == "Second line"

    page = _records(client, owner, dataset["id"], version["id"], "?limit=1&offset=1")
    assert page["total"] == 3
    assert [item["record_index"] for item in page["items"]] == [1]

    literal = _records(client, owner, dataset["id"], version["id"], "?search=%25")
    assert literal["total"] == 0

    assert client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/records?duplicate=maybe"
    ).status_code == 422
    assert client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/records?split=bogus"
    ).status_code == 422


def test_jsonl_csv_and_json_formats_report_defects(client, owner):
    project = create_project(client, owner)
    dataset = create_dataset(client, owner, project["id"], identifier="formats", name="Format samples")

    jsonl = (
        '{"text": "alpha"}\n'
        "\n"
        '{"text": "beta"}\n'
        '{"text": 5}\n'
        '{"other": "x"}\n'
        "not json\n"
        '{"text": "alpha"}\n'
    )
    response = upload_version(client, owner, dataset["id"], filename="sample.jsonl", content=jsonl, version="v0.1")
    assert response.status_code == 201, response.text
    version = response.json()
    assert version["format"] == "jsonl"
    assert version["text_field"] == "text"
    assert version["record_count"] == 3
    assert version["unique_count"] == 2
    assert version["duplicate_count"] == 1
    assert version["empty_count"] == 1
    assert version["malformed_count"] == 3
    assert [issue["line"] for issue in version["issues"]] == [4, 5, 6]

    custom = upload_version(
        client,
        owner,
        dataset["id"],
        filename="custom.jsonl",
        content='{"content": "gamma"}\n',
        version="v0.2",
        text_field="content",
    )
    assert custom.status_code == 201
    assert custom.json()["text_field"] == "content"
    assert custom.json()["record_count"] == 1

    missing_field = upload_version(
        client,
        owner,
        dataset["id"],
        filename="custom.jsonl",
        content='{"content": "gamma"}\n',
        version="v0.3",
    )
    assert missing_field.status_code == 422
    assert missing_field.json()["error"]["fields"][0]["field"] == "file"

    csv_content = (
        "id,text,note\n"
        "1,Alpha,ok\n"
        "2,,empty\n"
        "3,Beta\n"
        "4,Gamma,extra,too\n"
        "5,Delta,ok\n"
    )
    csv_response = upload_version(
        client, owner, dataset["id"], filename="sample.csv", content=csv_content, version="v0.4"
    )
    assert csv_response.status_code == 201, csv_response.text
    csv_version = csv_response.json()
    assert csv_version["format"] == "csv"
    assert csv_version["text_field"] == "text"
    assert csv_version["record_count"] == 2
    assert csv_version["duplicate_count"] == 0
    assert csv_version["empty_count"] == 1
    assert csv_version["malformed_count"] == 2
    assert [issue["line"] for issue in csv_version["issues"]] == [4, 5]
    csv_records = _records(client, owner, dataset["id"], csv_version["id"])
    assert [item["text"] for item in csv_records["items"]] == ["Alpha", "Delta"]

    bad_column = upload_version(
        client,
        owner,
        dataset["id"],
        filename="sample.csv",
        content=csv_content,
        version="v0.5",
        text_field="body",
    )
    assert bad_column.status_code == 422
    field = bad_column.json()["error"]["fields"][0]
    assert field["field"] == "text_field"
    assert "Available columns" in field["message"]

    json_items = ["one", {"text": "two"}, {"text": ""}, {"text": 3}, {"other": "x"}, "one", 7]
    json_response = upload_version(
        client,
        owner,
        dataset["id"],
        filename="sample.json",
        content=json.dumps(json_items),
        version="v0.6",
    )
    assert json_response.status_code == 201, json_response.text
    json_version = json_response.json()
    assert json_version["format"] == "json"
    assert json_version["record_count"] == 3
    assert json_version["unique_count"] == 2
    assert json_version["duplicate_count"] == 1
    assert json_version["empty_count"] == 1
    assert json_version["malformed_count"] == 3
    assert [issue["line"] for issue in json_version["issues"]] == [4, 5, 7]

    listed = client.get(f"{API}/datasets/{dataset['id']}").json()
    assert listed["version_count"] == 4
    assert {item["version"] for item in listed["versions"]} == {"v0.1", "v0.2", "v0.4", "v0.6"}
    assert listed["latest_version"]["version"] == "v0.6"


def test_import_rejects_bad_files_and_records_failed_job(client, owner):
    project = create_project(client, owner)
    dataset = create_dataset(client, owner, project["id"], identifier="bad-files", name="Bad files")

    no_records = upload_version(
        client,
        owner,
        dataset["id"],
        filename="empty-valid.jsonl",
        content='{"other": "x"}\nnot json\n',
        version="v0.1",
    )
    assert no_records.status_code == 422
    error = no_records.json()["error"]
    assert error["code"] == "validation_error"
    assert error["fields"][0]["field"] == "file"
    assert "No valid text records" in error["message"]

    failed_jobs = client.get(f"{API}/jobs?state=failed").json()
    assert failed_jobs["total"] == 1
    job = failed_jobs["items"][0]
    assert job["kind"] == "dataset.import"
    assert job["error_code"] == "validation_error"
    assert "No valid text records" in job["error_message"]
    assert job["started_at"] is not None and job["finished_at"] is not None

    cases = [
        ("data.parquet", b"parquet"),
        ("data.txt", b"\xff\xfe\x00bad"),
        ("empty.txt", b""),
        ("broken.json", b"{not json"),
        ("object.json", b'{"text": "x"}'),
    ]
    for filename, content in cases:
        response = upload_version(
            client, owner, dataset["id"], filename=filename, content=content, version="v0.9"
        )
        assert response.status_code == 422, filename
        assert response.json()["error"]["code"] == "validation_error"
        assert response.json()["error"]["fields"][0]["field"] in {"file", "version"}

    detail = client.get(f"{API}/datasets/{dataset['id']}").json()
    assert detail["version_count"] == 0


def test_split_is_reproducible_and_excludes_duplicates(client, owner):
    project = create_project(client, owner)
    dataset = create_dataset(client, owner, project["id"], identifier="split-corpus", name="Split corpus")
    lines = [f"record {index} with some training text" for index in range(20)]
    content = "\n".join(lines + [lines[0]]) + "\n"

    first = upload_version(
        client, owner, dataset["id"], filename="split.txt", content=content, version="v0.1"
    ).json()
    assert first["record_count"] == 21
    assert first["duplicate_count"] == 1

    split_request = {"seed": 42, "train_percent": 80, "validation_percent": 10, "test_percent": 10}
    split = client.post(
        f"{API}/datasets/{dataset['id']}/versions/{first['id']}/split",
        json=split_request,
        headers=owner,
    )
    assert split.status_code == 200, split.text
    split_version = split.json()
    manifest = split_version["split"]
    assert manifest["algorithm"] == "sha256-bucket-v1"
    assert manifest["seed"] == 42
    assert manifest["ratios"] == {"train": 80, "validation": 10, "test": 10}
    assert manifest["duplicates_excluded"] is True
    assert manifest["source_sha256"] == first["sha256"]
    counts = {
        "train": split_version["train_count"],
        "validation": split_version["validation_count"],
        "test": split_version["test_count"],
    }
    assert manifest["counts"] == counts
    assert sum(counts.values()) == 20
    assert counts["train"] > 0
    assert split_version["split_created_at"] is not None

    first_records = _records(client, owner, dataset["id"], first["id"], "?limit=100")
    assert first_records["total"] == 21
    duplicate = [item for item in first_records["items"] if item["is_duplicate"]]
    assert len(duplicate) == 1
    assert duplicate[0]["split"] is None
    assert all(item["split"] is not None for item in first_records["items"] if not item["is_duplicate"])
    mapping = {item["record_index"]: item["split"] for item in first_records["items"]}

    train_records = _records(client, owner, dataset["id"], first["id"], "?split=train&limit=100")
    assert train_records["total"] == counts["train"]
    assert all(item["split"] == "train" for item in train_records["items"])
    assert _records(
        client, owner, dataset["id"], first["id"], "?duplicate=only"
    )["items"][0]["split"] is None

    second = upload_version(
        client, owner, dataset["id"], filename="split.txt", content=content, version="v0.2"
    ).json()
    second_split = client.post(
        f"{API}/datasets/{dataset['id']}/versions/{second['id']}/split",
        json=split_request,
        headers=owner,
    )
    assert second_split.status_code == 200
    second_records = _records(client, owner, dataset["id"], second["id"], "?limit=100")
    second_mapping = {item["record_index"]: item["split"] for item in second_records["items"]}
    assert second_mapping == mapping
    assert second_split.json()["split"]["counts"] == manifest["counts"]

    resplit = client.post(
        f"{API}/datasets/{dataset['id']}/versions/{first['id']}/split",
        json={"seed": 7, "train_percent": 60, "validation_percent": 20, "test_percent": 20},
        headers=owner,
    )
    assert resplit.status_code == 200
    resplit_body = resplit.json()
    assert resplit_body["split"]["seed"] == 7
    assert resplit_body["train_count"] + resplit_body["validation_count"] + resplit_body["test_count"] == 20

    detail = client.get(f"{API}/datasets/{dataset['id']}").json()
    assert detail["latest_version"]["has_split"] is True


def test_split_validation_and_archived_dataset(client, owner):
    project = create_project(client, owner)
    dataset = create_dataset(client, owner, project["id"], identifier="split-errors", name="Split errors")
    version = upload_version(client, owner, dataset["id"], version="v0.1").json()
    url = f"{API}/datasets/{dataset['id']}/versions/{version['id']}/split"

    bad_sum = client.post(
        url,
        json={"seed": 1, "train_percent": 50, "validation_percent": 20, "test_percent": 20},
        headers=owner,
    )
    assert bad_sum.status_code == 422
    assert "add up to 100" in bad_sum.json()["error"]["fields"][0]["message"]

    no_train = client.post(
        url,
        json={"seed": 1, "train_percent": 0, "validation_percent": 60, "test_percent": 40},
        headers=owner,
    )
    assert no_train.status_code == 422
    assert no_train.json()["error"]["fields"][0]["field"] == "train_percent"

    negative = client.post(
        url,
        json={"seed": -1, "train_percent": 90, "validation_percent": 5, "test_percent": 5},
        headers=owner,
    )
    assert negative.status_code == 422
    assert negative.json()["error"]["fields"][0]["field"] == "seed"

    assert (
        client.patch(f"{API}/datasets/{dataset['id']}", json={"status": "archived"}, headers=owner).status_code
        == 200
    )
    blocked_split = client.post(
        url,
        json={"seed": 1, "train_percent": 90, "validation_percent": 5, "test_percent": 5},
        headers=owner,
    )
    assert blocked_split.status_code == 409
    assert blocked_split.json()["error"]["code"] == "dataset_archived"

    blocked_import = upload_version(client, owner, dataset["id"], version="v0.2")
    assert blocked_import.status_code == 409
    assert blocked_import.json()["error"]["code"] == "dataset_archived"

    assert (
        client.patch(f"{API}/datasets/{dataset['id']}", json={"status": "active"}, headers=owner).status_code
        == 200
    )


def test_dataset_upload_requires_auth_csrf_and_rejects_bad_form_fields(client, owner):
    project = create_project(client, owner)
    dataset = create_dataset(client, owner, project["id"], identifier="auth-upload", name="Auth upload")
    version = upload_version(client, owner, dataset["id"], version="v0.1").json()

    with TestClient(client.app) as anonymous:
        assert anonymous.get(f"{API}/datasets").status_code == 401
        assert anonymous.get(f"{API}/datasets/{dataset['id']}").status_code == 401
        assert (
            anonymous.get(
                f"{API}/datasets/{dataset['id']}/versions/{version['id']}/records"
            ).status_code
            == 401
        )

    create_payload = {
        "project_id": project["id"],
        "name": "No CSRF",
        "identifier": "no-csrf",
        "description": "",
    }
    assert client.post(f"{API}/datasets", json=create_payload).status_code == 403
    no_csrf_upload = client.post(
        f"{API}/datasets/{dataset['id']}/versions/import",
        files={"file": ("data.txt", "alpha\n", "text/plain")},
        data={"version": "v0.2"},
    )
    assert no_csrf_upload.status_code == 403
    assert (
        client.delete(f"{API}/datasets/{dataset['id']}").status_code == 403
    )

    duplicate = upload_version(client, owner, dataset["id"], version="v0.1")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "dataset_version_taken"
    assert duplicate.json()["error"]["fields"][0]["field"] == "version"

    bad_version = upload_version(client, owner, dataset["id"], version="bad version!")
    assert bad_version.status_code == 422
    assert bad_version.json()["error"]["fields"][0]["field"] == "version"

    long_notes = upload_version(client, owner, dataset["id"], version="v0.3", notes="x" * 2001)
    assert long_notes.status_code == 422
    assert long_notes.json()["error"]["fields"][0]["field"] == "notes"

    long_field = upload_version(client, owner, dataset["id"], version="v0.3", text_field="x" * 81)
    assert long_field.status_code == 422
    assert long_field.json()["error"]["fields"][0]["field"] == "text_field"

    missing = upload_version(client, owner, "does-not-exist", version="v0.1")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "dataset_not_found"


def test_artifact_store_deduplicates_and_cleans_up(client, owner):
    project = create_project(client, owner)
    content = b"shared text\n"
    sha = hashlib.sha256(content).hexdigest()
    key = _storage_key(sha)
    store = ArtifactStore()

    first = create_dataset(client, owner, project["id"], name="Corpus A", identifier="corpus-a")
    second = create_dataset(client, owner, project["id"], name="Corpus B", identifier="corpus-b")
    upload_version(client, owner, first["id"], filename="shared.txt", content=content, version="v0.1")
    upload_version(client, owner, second["id"], filename="copy.txt", content=content, version="v0.1")

    resources = client.get(f"{API}/resources").json()
    assert resources["storage"]["used_bytes"] == len(content)
    assert resources["storage"]["artifacts"] == 1
    assert resources["storage"]["kinds"] == {"dataset_source": len(content)}
    assert resources["counts"]["datasets"] == 2
    assert resources["counts"]["dataset_versions"] == 2
    assert resources["counts"]["dataset_records"] == 2
    assert resources["counts"]["jobs_total"] == 2
    assert resources["counts"]["jobs_active"] == 0
    assert resources["limits"]["max_upload_bytes"] > 0
    assert store.exists(key)

    assert client.delete(f"{API}/datasets/{first['id']}", headers=owner).status_code == 204
    resources = client.get(f"{API}/resources").json()
    assert resources["storage"]["artifacts"] == 1
    assert resources["storage"]["used_bytes"] == len(content)
    assert store.exists(key)
    second_version = client.get(f"{API}/datasets/{second['id']}").json()["versions"][0]
    assert _records(client, owner, second["id"], second_version["id"])["total"] == 1

    assert client.delete(f"{API}/datasets/{second['id']}", headers=owner).status_code == 204
    resources = client.get(f"{API}/resources").json()
    assert resources["storage"]["artifacts"] == 0
    assert resources["storage"]["used_bytes"] == 0
    assert resources["counts"]["dataset_versions"] == 0
    assert resources["counts"]["dataset_records"] == 0
    assert not store.exists(key)

    # Deleting a project also removes source files for its datasets.
    other_project = create_project(client, owner, name="Disposable", identifier="disposable-project")
    dataset = create_dataset(client, owner, other_project["id"], identifier="disposable-data", name="Disposable data")
    other_content = b"project deletion content\n"
    other_sha = hashlib.sha256(other_content).hexdigest()
    upload_version(client, owner, dataset["id"], filename="delete.txt", content=other_content, version="v0.1")
    assert store.exists(_storage_key(other_sha))
    assert client.delete(f"{API}/projects/{other_project['id']}", headers=owner).status_code == 204
    assert not store.exists(_storage_key(other_sha))
    assert client.get(f"{API}/datasets/{dataset['id']}").status_code == 404
    resources = client.get(f"{API}/resources").json()
    assert resources["storage"]["artifacts"] == 0
    assert resources["counts"]["datasets"] == 0

    audit = client.get(f"{API}/audit?limit=100").json()
    actions = [item["action"] for item in audit["items"]]
    assert actions.count("dataset.deleted") == 2
    assert actions.count("dataset.version_imported") == 3


def test_datasets_list_filters_search_pagination_and_owner_scope(client, owner, session_factory):
    first_project = create_project(client, owner, name="Alpha Project", identifier="alpha-project")
    second_project = create_project(client, owner, name="Beta Project", identifier="beta-project")
    first = create_dataset(client, owner, first_project["id"], name="uNexus Corpus", identifier="unexus-corpus")
    second = create_dataset(client, owner, first_project["id"], name="Instruction Set", identifier="instruction-set")
    third = create_dataset(client, owner, second_project["id"], name="Nyx Data", identifier="nyx-data")
    version = upload_version(client, owner, first["id"], version="v0.1").json()
    upload_version(client, owner, first["id"], version="v0.2").json()
    client.patch(f"{API}/datasets/{second['id']}", json={"status": "archived"}, headers=owner)

    assert client.get(f"{API}/datasets").json()["total"] == 3
    by_project = client.get(f"{API}/datasets?project_id={first_project['id']}").json()
    assert by_project["total"] == 2
    assert {item["identifier"] for item in by_project["items"]} == {"unexus-corpus", "instruction-set"}

    archived = client.get(f"{API}/datasets?status=archived").json()
    assert archived["total"] == 1
    assert archived["items"][0]["id"] == second["id"]

    search = client.get(f"{API}/datasets?search=NYX").json()
    assert search["total"] == 1
    assert search["items"][0]["id"] == third["id"]

    literal = client.get(f"{API}/datasets?search=%25").json()
    assert literal["total"] == 0

    page = client.get(f"{API}/datasets?limit=1&offset=1").json()
    assert page["total"] == 3
    assert len(page["items"]) == 1

    detail = client.get(f"{API}/datasets/{first['id']}").json()
    assert detail["version_count"] == 2
    assert detail["latest_version"]["version"] == "v0.2"

    assert client.get(f"{API}/datasets?status=deleted").status_code == 422
    assert client.get(f"{API}/datasets?limit=0").status_code == 422
    assert client.patch(f"{API}/datasets/{first['id']}", json={}, headers=owner).status_code == 422
    assert client.patch(
        f"{API}/datasets/{first['id']}", json={"name": "X"}, headers=owner
    ).status_code == 422

    # Foreign owner data is invisible and unreachable.
    other_id = new_id()
    foreign_project_id = new_id()
    foreign_dataset_id = new_id()
    foreign_version_id = new_id()
    foreign_artifact_id = new_id()
    with session_factory() as db:
        db.add(
            User(
                id=other_id,
                email="other-datasets@gcg.example",
                name="Other Owner",
                password_hash="not-used-in-this-test",
                role="owner",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            Project(
                id=foreign_project_id,
                owner_id=other_id,
                name="Foreign Project",
                identifier="foreign-data-project",
                description="",
                objective="experimental",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            Artifact(
                id=foreign_artifact_id,
                owner_id=other_id,
                sha256="0" * 64,
                size_bytes=6,
                media_type="text/plain",
                filename="foreign.txt",
                kind="dataset_source",
                storage_key="sha256/00/" + "0" * 64,
                created_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            Dataset(
                id=foreign_dataset_id,
                owner_id=other_id,
                project_id=foreign_project_id,
                name="Foreign Dataset",
                identifier="foreign-dataset",
                description="",
                status="active",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        db.flush()
        db.add(
            DatasetVersion(
                id=foreign_version_id,
                dataset_id=foreign_dataset_id,
                version="v0.1",
                format="txt",
                source_artifact_id=foreign_artifact_id,
                source_filename="foreign.txt",
                text_field=None,
                notes="",
                byte_size=6,
                sha256="0" * 64,
                encoding="utf-8",
                record_count=1,
                duplicate_count=0,
                malformed_count=0,
                empty_count=0,
                char_count=6,
                issues=[],
                created_at=utcnow(),
            )
        )
        db.commit()

    listing = client.get(f"{API}/datasets").json()
    assert foreign_dataset_id not in {item["id"] for item in listing["items"]}
    assert client.get(f"{API}/datasets/{foreign_dataset_id}").status_code == 404
    assert (
        client.patch(f"{API}/datasets/{foreign_dataset_id}", json={"name": "Stolen"}, headers=owner).status_code
        == 404
    )
    assert client.delete(f"{API}/datasets/{foreign_dataset_id}", headers=owner).status_code == 404
    assert upload_version(client, owner, foreign_dataset_id, version="v0.2").status_code == 404
    assert (
        client.get(
            f"{API}/datasets/{foreign_dataset_id}/versions/{foreign_version_id}/records"
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{API}/datasets/{foreign_dataset_id}/versions/{foreign_version_id}/split",
            json={"seed": 1, "train_percent": 90, "validation_percent": 5, "test_percent": 5},
            headers=owner,
        ).status_code
        == 404
    )
    foreign_create = client.post(
        f"{API}/datasets",
        json={
            "project_id": foreign_project_id,
            "name": "Injected",
            "identifier": "injected",
            "description": "",
        },
        headers=owner,
    )
    assert foreign_create.status_code == 404
    assert foreign_create.json()["error"]["code"] == "project_not_found"
    assert (
        client.post(
            f"{API}/datasets/{foreign_dataset_id}/versions/import",
            files={"file": ("data.txt", "alpha\n", "text/plain")},
            data={"version": "v0.2"},
            headers=owner,
        ).status_code
        == 404
    )
    assert version["id"]  # keep the created version referenced
