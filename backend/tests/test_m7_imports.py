import hashlib
import io
import json
import os
import pickle
import stat
import zipfile
from pathlib import Path

import pytest
import torch
from fastapi.testclient import TestClient
from safetensors.torch import save_file
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.utils import new_id, utcnow
from app.models.artifact import Artifact
from app.models.checkpoint import Checkpoint
from app.models.dataset import Dataset, DatasetRecord, DatasetVersion
from app.models.model import ModelVersion, RegisteredModel
from app.models.tokenizer import Tokenizer
from app.models.user import User
from tests._m7_fixture import (
    build_fixture,
    build_full_safe_state,
    build_real_tokenizer,
    documented_config,
    make_weights,
    small_config,
    snapshot_tree,
    write_training_history,
)
from tests.conftest import OTHER_PASSWORD
from tests.helpers import API, create_model, create_project

IMPORT_SELECTION_KEYS = (
    "import_architecture",
    "import_tokenizer",
    "import_datasets",
    "import_weights",
    "import_checkpoints",
    "import_training_history",
)


def _selection(**enabled):
    selection = {key: False for key in IMPORT_SELECTION_KEYS}
    selection.update(enabled)
    return selection


def _scan(client, owner, project_id, source_path, **extra):
    payload = {
        "project_id": project_id,
        "source_path": str(source_path) if source_path is not None else None,
        "provider": "unexus",
        **extra,
    }
    return client.post(f"{API}/imports/scan", json=payload, headers=owner)


def _import(client, owner, import_id, selection=None):
    payload = {"confirm": True}
    if selection is not None:
        payload["selection"] = selection
    return client.post(f"{API}/imports/{import_id}/import", json=payload, headers=owner)


def _make_second_user(session_factory, email="other-imports@gcg.example"):
    with session_factory() as db:
        user = User(
            id=new_id(),
            email=email,
            name="Other Import Owner",
            password_hash=hash_password(OTHER_PASSWORD),
            role="owner",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(user)
        db.commit()
        return user.id


def _login_second_user(client, email="other-imports@gcg.example"):
    other = TestClient(client.app)
    response = other.post(f"{API}/auth/login", json={"email": email, "password": OTHER_PASSWORD})
    assert response.status_code == 200, response.text
    return other, {"X-CSRF-Token": response.json()["csrf_token"]}


def _setup(client, owner, tmp_path, identifier="unexus-fixture", **fixture_flags):
    root = tmp_path / "source"
    fixture = build_fixture(root, **fixture_flags)
    project = create_project(client, owner, name="Fixture uNexus", identifier=identifier)
    return root, fixture, project


# 1, 2, 3: discovery, missing source, inventory fields
def test_source_discovery_missing_directory_and_status(tmp_path, client, owner, monkeypatch):
    root = tmp_path / "src"
    build_fixture(root)
    project = create_project(client, owner, name="Discovery", identifier="discovery-proj")
    settings = get_settings()
    monkeypatch.setattr(settings, "unexus_source_dir", "")
    status = client.get(f"{API}/imports/source", headers=owner)
    assert status.status_code == 200
    assert status.json()["source_configured"] is False
    missing = _scan(client, owner, project["id"], None)
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "source_directory_unavailable"
    absent = _scan(client, owner, project["id"], tmp_path / "does-not-exist")
    assert absent.status_code == 422
    assert absent.json()["error"]["code"] == "source_directory_unavailable"
    monkeypatch.setattr(settings, "unexus_source_dir", str(root))
    status = client.get(f"{API}/imports/source", headers=owner)
    assert status.json()["source_configured"] is True
    assert status.json()["source_available"] is True
    scanned = _scan(client, owner, project["id"], None)
    assert scanned.status_code == 201, scanned.text
    assert scanned.json()["source_label"] == "src"
    assert scanned.json()["importer_version"] == "0.7.0"


def test_inventory_records_checksums_metadata_and_source_change_rejected(tmp_path, client, owner):
    root, fixture, project = _setup(client, owner, tmp_path)
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    data = scanned.json()
    inventory = {item["relative_path"]: item for item in data["inventory"]}
    for rel in ("config.json", "tokenizer/tokenizer.json", "data/train.jsonl", "weights/model.safetensors"):
        assert rel in inventory
        item = inventory[rel]
        for key in ("relative_path", "file_type", "size_bytes", "sha256", "modified_at", "compatibility", "verification_status"):
            assert key in item
        raw = (root / rel).read_bytes()
        assert item["size_bytes"] == len(raw)
        assert item["sha256"] == hashlib.sha256(raw).hexdigest()
    # Changing a source file after scanning blocks execution until a new scan.
    (root / "data" / "train.jsonl").write_text('{"text":"changed"}\n', encoding="utf-8")
    blocked = _import(client, owner, data["id"], _selection(import_architecture=True))
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "source_changed"
    record = client.get(f"{API}/imports/{data['id']}", headers=owner).json()
    assert record["status"] == "scanned"


# 5, 6, 7: path traversal, symlinks, unsafe archives
def test_path_traversal_symlink_and_unsafe_archive_rejection(tmp_path, client, owner, monkeypatch):
    project = create_project(client, owner, name="Security", identifier="security-proj")
    traversal = tmp_path / "traversal.zip"
    with zipfile.ZipFile(traversal, "w") as zf:
        zf.writestr("../escape.txt", "escape")
    response = _scan(client, owner, project["id"], traversal)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unsafe_archive"
    absolute = tmp_path / "absolute.zip"
    with zipfile.ZipFile(absolute, "w") as zf:
        zf.writestr("/absolute.txt", "x")
    response = _scan(client, owner, project["id"], absolute)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unsafe_archive"
    symlink_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(symlink_zip, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    response = _scan(client, owner, project["id"], symlink_zip)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unsafe_archive"
    # High compression ratio archive rejected under a strict test ratio.
    monkeypatch.setattr(get_settings(), "source_import_max_compression_ratio", 10)
    bomb = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", b"\x00" * 200_000)
    response = _scan(client, owner, project["id"], bomb)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unsafe_archive"

    # Directory symlink escape is never followed; zip symlink above also covers
    # platforms where creating directory symlinks needs elevated privileges.
    root = tmp_path / "link-source"
    root.mkdir()
    config = small_config(260)
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("secret-outside", encoding="utf-8")
    linked = False
    try:
        os.symlink(outside, root / "leak.txt")
        linked = True
    except (OSError, NotImplementedError):
        pass
    if linked:
        scanned = _scan(client, owner, project["id"], root)
        assert scanned.status_code == 201, scanned.text
        link_item = next(item for item in scanned.json()["inventory"] if item["relative_path"] == "leak.txt")
        assert link_item["file_type"] == "symlink"
        assert link_item["verification_status"] == "rejected"
        assert link_item["issues"]
        assert "leak.txt" not in {res["source_relative_path"] for res in scanned.json()["report"].get("resources", [])}
    # Checkpoint descriptor path traversal is rejected as a metadata issue, not read.
    ckpt_dir = root / "checkpoints"
    ckpt_dir.mkdir(exist_ok=True)
    (ckpt_dir / "bad.json").write_text(
        json.dumps({"checkpoint_type": "weights_only", "step": 1, "weights": "../../outside-secret.txt"}),
        encoding="utf-8",
    )
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    plans = scanned.json()["preview"]["checkpoints"]["plans"]
    assert plans and all(plan["status"] == "incompatible" for plan in plans)


def test_archive_source_scan_and_import_tokenizer_only(tmp_path, client, owner):
    root, fixture, project = _setup(client, owner, tmp_path)
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(root).as_posix())
    archive_before = archive.read_bytes()
    scanned = _scan(client, owner, project["id"], archive)
    assert scanned.status_code == 201, scanned.text
    data = scanned.json()
    assert data["source_kind"] == "archive"
    assert data["preview"]["tokenizer"]["compatibility"] in ("Compatible", "Compatible with warnings")
    executed = _import(client, owner, data["id"], _selection(import_tokenizer=True))
    assert executed.status_code == 200, executed.text
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    tokenizer_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "tokenizer")
    tokenizer = client.get(f"{API}/tokenizers/{tokenizer_res['resource_id']}", headers=owner)
    assert tokenizer.status_code == 200, tokenizer.text
    assert tokenizer.json()["artifact_sha256"] == hashlib.sha256(fixture["tokenizer_bytes"]).hexdigest()
    assert archive.read_bytes() == archive_before


# 8, 9, 10: architecture import, mismatch, parameter count
def test_architecture_documented_profile_parameter_count_and_model_studio(tmp_path, client, owner):
    root = tmp_path / "profile-source"
    root.mkdir()
    config = documented_config()
    (root / "config.json").write_text(json.dumps(config), encoding="utf-8")
    project = create_project(client, owner, name="Profile", identifier="profile-proj")
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    arch = scanned.json()["preview"]["architecture"]
    assert arch["status"] == "verified", arch
    assert arch["parameter_count"] == 33_890_816
    assert arch["compatibility"] == "Compatible", arch
    assert arch["field_sources"]["hidden_size"] == "source_verified"
    assert arch["missing_fields"] == []
    executed = _import(
        client,
        owner,
        scanned.json()["id"],
        _selection(import_architecture=True, model_identifier="on-u-001-import"),
    )
    assert executed.status_code == 200, executed.text
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    model_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "model")
    detail = client.get(f"{API}/models/{model_res['resource_id']}", headers=owner)
    assert detail.status_code == 200
    model = detail.json()
    assert model["series"] == "U"
    assert model["versions"][0]["param_count"] == 33_890_816
    assert model["versions"][0]["config"]["hidden_size"] == 512
    artifact_res = next(
        res
        for res in result["report"]["resources"]
        if res["resource_type"] == "artifact" and res["details"].get("artifact_kind") == "model_config"
    )
    assert artifact_res["source_sha256"] == hashlib.sha256((root / "config.json").read_bytes()).hexdigest()


def test_architecture_mismatch_missing_fields_and_incompatible(tmp_path, client, owner):
    root, fixture, project = _setup(client, owner, tmp_path)
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201
    arch = scanned.json()["preview"]["architecture"]
    assert arch["status"] == "verified_with_discrepancies"
    fields = {item["field"] for item in arch["discrepancies"]}
    assert {"hidden_size", "num_layers", "feed_forward_size", "vocab_size", "context_length"} <= fields
    assert arch["normalized_config"]["hidden_size"] == 32
    assert arch["parameter_count"] != 33_890_816
    assert any("parameter count" in warning.lower() for warning in arch["warnings"])
    # Missing required source field: detected, documented value never silently substituted.
    missing_root = tmp_path / "missing-field"
    missing_root.mkdir()
    bad = documented_config()
    bad.pop("hidden_size")
    (missing_root / "config.json").write_text(json.dumps(bad), encoding="utf-8")
    project2 = create_project(client, owner, name="Missing", identifier="missing-proj")
    scan2 = _scan(client, owner, project2["id"], missing_root)
    assert scan2.status_code == 201
    arch2 = scan2.json()["preview"]["architecture"]
    assert arch2["status"] == "incomplete"
    assert arch2["compatibility"] == "Incompatible"
    assert "hidden_size" in arch2["missing_fields"]
    assert arch2["normalized_config"] is None
    failed = _import(client, owner, scan2.json()["id"], _selection(import_architecture=True))
    assert failed.json()["status"] == "failed"
    assert failed.json()["report"]["failed_items"][0]["code"] == "architecture_incompatible"
    # Structurally incompatible architecture.
    incompatible_root = tmp_path / "incompatible"
    incompatible_root.mkdir()
    bad2 = documented_config()
    bad2["architecture"] = "convolutional_network"
    (incompatible_root / "config.json").write_text(json.dumps(bad2), encoding="utf-8")
    project3 = create_project(client, owner, name="Incompatible", identifier="incompatible-proj")
    scan3 = _scan(client, owner, project3["id"], incompatible_root)
    assert scan3.json()["preview"]["architecture"]["compatibility"] == "Incompatible"
    assert scan3.json()["preview"]["architecture"]["normalized_config"] is None


# 11, 12, 13: tokenizer import, encode/decode, missing/malformed
def test_tokenizer_import_encode_decode_and_malformed_rejection(tmp_path, client, owner):
    root, fixture, project = _setup(client, owner, tmp_path)
    scanned = _scan(client, owner, project["id"], root)
    tok = scanned.json()["preview"]["tokenizer"]
    assert tok["algorithm"] == "bpe"
    assert tok["vocab_size"] == fixture["vocab"]
    assert tok["encode_decode"]["verified"] is True
    assert tok["encode_decode"]["token_ids"]
    assert tok["encode_decode"]["decoded"]
    assert tok["encode_decode"]["roundtrip_ok_ignoring_whitespace_case"] is True
    assert "normalizer" in tok["raw_sections"]
    assert tok["raw_sections"]["pre_tokenizer"] is not None
    assert tok["raw_sections"]["decoder"] is not None
    assert tok["checksum_verified"] is True if "checksum_verified" in tok else True
    executed = _import(client, owner, scanned.json()["id"], _selection(import_tokenizer=True))
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    tok_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "tokenizer")
    detail = client.get(f"{API}/tokenizers/{tok_res['resource_id']}", headers=owner)
    assert detail.status_code == 200
    row = detail.json()
    assert row["status"] == "ready"
    assert row["source"] == "imported"
    assert row["actual_vocab_size"] == fixture["vocab"]
    assert row["source_provenance"]["source_relative_path"] == "tokenizer/tokenizer.json"
    assert row["source_provenance"]["preserved_unchanged"] is True
    # Source tokenizer bytes preserved in the Artifact Store.
    artifact = client.get(f"{API}/tokenizers/{tok_res['resource_id']}/export", headers=owner)
    assert artifact.status_code == 200
    assert artifact.content == fixture["tokenizer_bytes"]

    bad_root = tmp_path / "bad-tokenizer"
    bad_root.mkdir()
    (bad_root / "config.json").write_text(json.dumps(documented_config()), encoding="utf-8")
    tok_dir = bad_root / "tokenizer"
    tok_dir.mkdir()
    (tok_dir / "tokenizer.json").write_text("{not valid tokenizer", encoding="utf-8")
    project2 = create_project(client, owner, name="Bad tokenizer", identifier="bad-tokenizer-proj")
    scan2 = _scan(client, owner, project2["id"], bad_root)
    preview = scan2.json()["preview"]
    assert preview["tokenizer"]["available"] is False
    assert preview["tokenizer"]["status"] in ("incompatible", "unverified")
    assert preview["tokenizer"]["issues"]
    failed = _import(client, owner, scan2.json()["id"], _selection(import_tokenizer=True))
    assert failed.json()["status"] == "failed"
    assert failed.json()["report"]["failed_items"][0]["component"] == "tokenizer"


def test_missing_tokenizer_partial_import_continues(tmp_path, client, owner):
    root, fixture, project = _setup(client, owner, tmp_path, include_tokenizer=False)
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201
    preview = scanned.json()["preview"]
    assert preview["tokenizer"]["available"] is False
    assert preview["components"]["tokenizer"]["importable"] is False
    assert preview["datasets"]["groups"][0]["token_count"] is None
    assert preview["datasets"]["groups"][0]["compatibility"] == "Unverified"
    executed = _import(
        client,
        owner,
        scanned.json()["id"],
        _selection(import_architecture=True, import_tokenizer=True, model_identifier="partial-model"),
    )
    result = executed.json()
    assert result["status"] == "partial"
    failed = result["report"]["failed_items"]
    assert any(item["component"] == "tokenizer" and item["code"] == "tokenizer_unavailable" for item in failed)
    model_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "model")
    model = client.get(f"{API}/models/{model_res['resource_id']}", headers=owner).json()
    assert model["versions"][0]["tokenizer_id"] is None
    assert not any(res["resource_type"] == "tokenizer" for res in result["report"]["resources"])


# 14, 16, 17, 18: dataset import, checksum, duplicates, compatibility
def test_dataset_import_checksum_duplicates_splits_and_records(tmp_path, client, owner, session_factory):
    root, fixture, project = _setup(client, owner, tmp_path)
    train = root / "data" / "train.jsonl"
    lines = [
        json.dumps({"text": "hola mundo genesis", "split": "train"}),
        json.dumps({"text": "hola mundo genesis", "split": "train"}),  # duplicate kept
        "{malformed json line",
        "",
        json.dumps({"text": "hello world genesis", "split": "train"}),
    ]
    train.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Metadata currently lists splits; use the train split records for duplicate counting.
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    group = scanned.json()["preview"]["datasets"]["groups"][0]
    # 3 valid records in the rewritten train split plus the untouched validation/test records.
    assert group["record_count"] == 7
    assert group["duplicate_count"] >= 1
    assert group["malformed_count"] == 1
    assert group["empty_count"] == 1
    assert group["token_count"] and group["token_count"] > 0
    assert group["token_count_method"] == "verified_tokenizer_encode"
    assert group["compatibility"] == "Compatible with warnings"
    assert any("Invalid JSON" in issue or "malformed" in issue for issue in group["issues"])
    executed = _import(client, owner, scanned.json()["id"], _selection(import_datasets=True))
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    version_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "dataset_version" and res["source_relative_path"] == "data/train.jsonl")
    version_id = version_res["resource_id"]
    assert version_res["source_sha256"] == hashlib.sha256(train.read_bytes()).hexdigest()
    dataset_id = version_res["details"]["dataset_id"]
    detail = client.get(f"{API}/datasets/{dataset_id}", headers=owner)
    assert detail.status_code == 200, detail.text
    versions = {item["version"]: item for item in detail.json()["versions"]}
    train_version = next(item for item in versions.values() if item["id"] == version_id)
    assert train_version["sha256"] == hashlib.sha256(train.read_bytes()).hexdigest()
    assert train_version["record_count"] == 3
    assert train_version["duplicate_count"] == 1
    assert train_version["malformed_count"] == 1
    assert train_version["empty_count"] == 1
    assert train_version["split"]["counts"]["train"] == 3
    assert train_version["split"]["duplicates_excluded"] is False
    with session_factory() as db:
        rows = list(db.scalars(select(DatasetRecord).where(DatasetRecord.version_id == version_id).order_by(DatasetRecord.record_index)))
        assert len(rows) == 3
        assert sum(1 for row in rows if row.is_duplicate) == 1
        assert {row.split for row in rows} == {"train"}
        # All three split files were imported as versions of one dataset, preserving splits.
        assert len(versions) == 3
        assert {name for name in versions} >= {"v1-train-1", "v1-validation-2", "v1-test-3"}


def test_dataset_compatibility_unverified_and_incompatible(tmp_path, client, owner):
    # Without a verified tokenizer/model the dataset is Unverified, not falsely Compatible.
    root = tmp_path / "no-arch"
    root.mkdir()
    build_fixture(root, include_config=False, include_weights=False, include_checkpoints=False, include_history=False, include_tokenizer=False)
    project = create_project(client, owner, name="No arch", identifier="no-arch-proj")
    scanned = _scan(client, owner, project["id"], root)
    group = scanned.json()["preview"]["datasets"]["groups"][0]
    assert group["compatibility"] == "Unverified"
    assert group["token_count"] is None
    executed = _import(client, owner, scanned.json()["id"], _selection(import_datasets=True))
    assert executed.json()["status"] == "completed", executed.json()["report"]["failed_items"]
    dataset_item = next(item for item in executed.json()["report"]["items"] if item["component"] == "dataset")
    assert dataset_item["warnings"]
    # Training sequence length longer than model context is incompatible.
    root2 = tmp_path / "incompatible-dataset"
    build_fixture(
        root2,
        include_history=False,
        include_checkpoints=False,
        include_weights=False,
    )
    cfg = small_config(build_real_tokenizer()[1], context_length=8)
    (root2 / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    project2 = create_project(client, owner, name="Incompatible dataset", identifier="incompatible-dataset-proj")
    scanned2 = _scan(client, owner, project2["id"], root2)
    group2 = scanned2.json()["preview"]["datasets"]["groups"][0]
    assert group2["compatibility"] == "Incompatible"
    assert any("sequence_length" in issue for issue in group2["issues"])
    failed = _import(client, owner, scanned2.json()["id"], _selection(import_datasets=True))
    assert failed.json()["status"] == "failed"
    assert any(item["code"] == "dataset_incompatible" for item in failed.json()["report"]["failed_items"])


# 15: large streaming dataset
def test_large_streaming_dataset_import(tmp_path, client, owner):
    root, fixture, project = _setup(
        client,
        owner,
        tmp_path,
        include_history=False,
        include_checkpoints=False,
        include_weights=False,
    )
    data_dir = root / "data"
    for path in data_dir.glob("*.jsonl"):
        path.unlink()
    (root / "dataset_metadata.json").write_text(
        json.dumps({"datasets": [{"identifier": "large-corpus", "version": "v1", "files": ["data/large.jsonl"]}]}),
        encoding="utf-8",
    )
    count = 3000
    with open(data_dir / "large.jsonl", "w", encoding="utf-8") as handle:
        for index in range(count):
            handle.write(json.dumps({"text": f"line {index} hola mundo genesis language model", "split": "train"}) + "\n")
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    group = scanned.json()["preview"]["datasets"]["groups"][0]
    assert group["record_count"] == count
    assert group["token_count"] > count
    executed = _import(client, owner, scanned.json()["id"], _selection(import_datasets=True))
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    version_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "dataset_version")
    assert version_res["details"]["record_count"] == count
    detail = client.get(f"{API}/datasets/{version_res['details']['dataset_id']}", headers=owner)
    assert detail.status_code == 200
    version = next(item for item in detail.json()["versions"] if item["id"] == version_res["resource_id"])
    assert version["record_count"] == count
    assert version["sha256"] == hashlib.sha256((data_dir / "large.jsonl").read_bytes()).hexdigest()


# 19, 20, 21: safetensors import, tensor validation, missing weights
def test_safetensors_import_tensor_validation_and_missing_weights(tmp_path, client, owner, session_factory):
    root, fixture, project = _setup(client, owner, tmp_path, include_history=False, include_checkpoints=False)
    scanned = _scan(client, owner, project["id"], root)
    preview = scanned.json()["preview"]
    weights = preview["weights"]["weights"]
    assert len(weights) == 1
    assert weights[0]["loadable"] is True
    assert weights[0]["compatibility"] in ("Compatible", "Compatible with warnings")
    assert weights[0]["tensor_count"] > 0
    executed = _import(client, owner, scanned.json()["id"], _selection(import_weights=True))
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    artifact_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "artifact")
    assert artifact_res["details"]["artifact_kind"] == "weights"
    assert artifact_res["details"]["loadable"] is True
    assert artifact_res["source_sha256"] == hashlib.sha256(fixture["weights_path"].read_bytes()).hexdigest()
    with session_factory() as db:
        artifact = db.get(Artifact, artifact_res["resource_id"])
        assert artifact is not None and artifact.sha256 == artifact_res["source_sha256"]

    # Wrong shape + unexpected tensor must fail validation and not register as loadable.
    bad_root, bad_fixture, bad_project = _setup(
        client,
        owner,
        tmp_path / "bad",
        identifier="bad-weights-proj",
        include_history=False,
        include_checkpoints=False,
    )
    config = bad_fixture["config"]
    shapes = {name: list(tensor.shape) for name, tensor in bad_fixture["weights"].items()}
    bad_tensors = {name: tensor.clone() for name, tensor in bad_fixture["weights"].items() if name != "lm_head.weight"}
    first_key = next(iter(bad_tensors))
    bad_tensors[first_key] = torch.zeros(7, 7)
    bad_tensors["unexpected.extra.weight"] = torch.zeros(2, 2)
    save_file(bad_tensors, str(bad_fixture["weights_path"]))
    bad_scan = _scan(client, owner, bad_project["id"], bad_root)
    bad_preview = bad_scan.json()["preview"]
    entry = bad_preview["weights"]["weights"][0]
    assert entry["loadable"] is False
    assert entry["validation"]["shape_mismatches"]
    assert entry["validation"]["unexpected_tensors"] == ["unexpected.extra.weight"]
    assert entry["compatibility"] == "Incompatible"
    failed = _import(client, owner, bad_scan.json()["id"], _selection(import_weights=True))
    assert failed.json()["status"] == "failed"
    assert any(item["code"] == "weights_incompatible" for item in failed.json()["report"]["failed_items"])
    assert not any(res["resource_type"] == "artifact" for res in failed.json()["report"]["resources"])

    # Missing weights.
    missing_root, missing_fixture, missing_project = _setup(
        client,
        owner,
        tmp_path / "missing",
        identifier="missing-weights-proj",
        include_weights=False,
        include_checkpoints=False,
        include_history=False,
    )
    missing_scan = _scan(client, owner, missing_project["id"], missing_root)
    assert missing_scan.json()["preview"]["weights"]["weights"] == []
    missing_import = _import(client, owner, missing_scan.json()["id"], _selection(import_weights=True))
    assert missing_import.json()["status"] == "failed"
    assert any(item["code"] == "weights_unavailable" for item in missing_import.json()["report"]["failed_items"])


# 22, 23: unsafe PyTorch rejection and safe inspection
def test_unsafe_pytorch_checkpoint_rejection_and_safe_structural_inspection(tmp_path, client, owner, session_factory):
    root = tmp_path / "unsafe-source"
    root.mkdir()
    (root / "config.json").write_text(json.dumps(documented_config()), encoding="utf-8")
    ckpt_dir = root / "checkpoints"
    ckpt_dir.mkdir()
    sentinel = tmp_path / "pwned.txt"
    command = f"touch {sentinel.as_posix()}"
    raw_pickle = f"cos\nsystem\n(S'{command}'\ntR.".encode("latin1")
    (ckpt_dir / "evil.pt").write_bytes(raw_pickle)
    zip_payload = io.BytesIO()
    with zipfile.ZipFile(zip_payload, "w") as zf:
        # PyTorch-style archive layout with an unsafe global in data.pkl.
        zf.writestr("archive/data.pkl", f"cos\nsystem\n(S'{command}'\ntR.".encode("latin1"))
        zf.writestr("archive/data/0", b"\x00" * 16)
    (ckpt_dir / "evil_zip.pt").write_bytes(zip_payload.getvalue())
    (ckpt_dir / "evil.pkl").write_bytes(raw_pickle)
    project = create_project(client, owner, name="Unsafe ckpt", identifier="unsafe-ckpt-proj")
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    preview = scanned.json()["preview"]
    serial = {item["relative_path"]: item for item in preview["checkpoints"]["serialization_files"]}
    assert serial["checkpoints/evil.pt"]["format"] == "legacy_pickle"
    assert serial["checkpoints/evil.pt"]["safe_structure"] is False
    assert serial["checkpoints/evil_zip.pt"]["safe_structure"] is False
    assert serial["checkpoints/evil.pkl"]["safe_structure"] is False
    executed = _import(client, owner, scanned.json()["id"], _selection(import_checkpoints=True))
    result = executed.json()
    assert result.get("status") == "failed", executed.text
    assert any(item["code"] == "unsafe_checkpoint_rejected" for item in result["report"]["failed_items"])
    assert not sentinel.exists(), "Untrusted pickle code was executed!"
    with session_factory() as db:
        assert (db.scalar(select(func.count(Checkpoint.id))) or 0) == 0

    # A genuine torch.save archive is structurally inspectable without executing pickle code.
    safe_root = tmp_path / "safe-source"
    safe_root.mkdir()
    (safe_root / "config.json").write_text(json.dumps(documented_config()), encoding="utf-8")
    safe_ckpt = safe_root / "checkpoints"
    safe_ckpt.mkdir()
    torch.save({"weights": {"w": torch.zeros(2, 2)}}, str(safe_ckpt / "safe.pt"))
    project2 = create_project(client, owner, name="Safe ckpt", identifier="safe-ckpt-proj")
    scanned2 = _scan(client, owner, project2["id"], safe_root)
    assert scanned2.status_code == 201, scanned2.text
    serial2 = scanned2.json()["preview"]["checkpoints"]["serialization_files"]
    safe_entry = next(item for item in serial2 if item["relative_path"] == "checkpoints/safe.pt")
    assert safe_entry["format"] == "torch_zip"
    assert safe_entry["safe_structure"] is True
    assert safe_entry["can_import_weights"] is False
    assert safe_entry["training_state_recoverable"] is False
    assert safe_entry["tensor_storage_count"] >= 1
    inspected = _import(client, owner, scanned2.json()["id"], _selection(import_checkpoints=True))
    data = inspected.json()
    assert data["status"] == "completed", data["report"]["failed_items"]
    assert any(item["status"] == "inspection_only" for item in data["report"]["items"])
    with session_factory() as db:
        assert (db.scalar(select(func.count(Checkpoint.id))) or 0) == 0


# 24, 25, 26: checkpoints and history with genuine full conversion fallback + weights-only
def test_checkpoint_full_fallback_weights_only_and_history_timestamps(tmp_path, client, owner):
    root, fixture, project = _setup(client, owner, tmp_path)
    # Remove state_tensors so the "full" descriptor degrades to verified weights-only.
    latest = json.loads((root / "checkpoints" / "latest.json").read_text())
    latest.pop("state_tensors", None)
    (root / "checkpoints" / "latest.json").write_text(json.dumps(latest), encoding="utf-8")
    # Missing metrics must not be fabricated; metadata-only history exposes no metric rows.
    history = json.loads((root / "training_history.json").read_text())
    history.pop("metrics")
    (root / "training_history.json").write_text(json.dumps(history), encoding="utf-8")
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    preview = scanned.json()["preview"]
    plans = {plan["descriptor_path"]: plan for plan in preview["checkpoints"]["plans"]}
    assert plans["checkpoints/latest.json"]["status"] == "weights_only_fallback"
    assert plans["checkpoints/latest.json"]["resumable"] is False
    assert plans["checkpoints/best.json"]["status"] == "weights_only"
    history_preview = preview["training_history"]
    assert history_preview["metrics"] == []
    assert history_preview["summary"]["tokens_seen"] == 512
    assert history_preview["summary"]["started_at"] == "2025-11-01T10:00:00+00:00"
    executed = _import(
        client,
        owner,
        scanned.json()["id"],
        {"import_architecture": True, "import_tokenizer": True, "import_datasets": True, "import_weights": True, "import_checkpoints": True, "import_training_history": True, "model_identifier": "fallback-model"},
    )
    result = executed.json()
    assert result["status"] == "completed", json.dumps(result["report"]["failed_items"], indent=2)
    checkpoints = [res for res in result["report"]["resources"] if res["resource_type"] == "checkpoint"]
    assert len(checkpoints) == 2
    for res in checkpoints:
        fetched = client.get(f"{API}/training/checkpoints/{res['resource_id']}", headers=owner).json()
        assert fetched["checkpoint_type"] == "weights_only"
        assert fetched["resumable"] is False
        assert fetched["can_resume"] is False
        assert res["details"]["resumable"] is False
        assert res["details"]["missing_state_components"]
    job_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "training_job")
    job = client.get(f"{API}/training/jobs/{job_res['resource_id']}", headers=owner).json()
    assert job["started_at"].startswith("2025-11-01T10:00:00")
    assert job["finished_at"].startswith("2025-11-01T11:00:00")
    assert job["result_metadata"]["metrics_origin"] == "source_reported"
    assert job["result_metadata"]["genesis_executed"] is False
    metrics = client.get(f"{API}/training/jobs/{job_res['resource_id']}/metrics", headers=owner).json()
    assert metrics["total"] == 0
    resumed = client.post(
        f"{API}/imports/{scanned.json()['id']}/resume",
        json={"checkpoint_id": checkpoints[0]["resource_id"], "mode": "full"},
        headers=owner,
    )
    assert resumed.status_code == 409


# 27, 28, 29: provenance, owner isolation, partial/failed provenance
def test_provenance_fields_and_owner_isolation(tmp_path, client, owner, session_factory):
    root, fixture, project = _setup(
        client,
        owner,
        tmp_path,
        include_history=False,
        include_checkpoints=False,
        include_weights=False,
    )
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201, scanned.text
    executed = _import(
        client,
        owner,
        scanned.json()["id"],
        _selection(import_architecture=True, import_tokenizer=True, model_identifier="prov-model"),
    )
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    resources = result["report"]["resources"]
    assert resources
    record = scanned.json()
    for res in resources:
        assert res["original_project_identifier"] == "ON-U-FIXTURE-001"
        assert res["source_directory_id"] == record["source_directory_id"]
        assert res["source_relative_path"]
        assert res["source_sha256"] and len(res["source_sha256"]) == 64
        assert res["importer_version"] == "0.7.0"
        assert res["resource_type"] and res["resource_id"]
        assert res["verification_status"] in ("verified", "checksum_verified", "unverified")
        assert "created_at" in res
    tokenizer_res = next(res for res in resources if res["resource_type"] == "tokenizer")
    provenance = client.get(
        f"{API}/imports/provenance?resource_type=tokenizer&resource_id={tokenizer_res['resource_id']}",
        headers=owner,
    )
    assert provenance.status_code == 200
    assert provenance.json()["total"] == 1
    # Traceability from Genesis tokenizer back to its original source file.
    tokenizer = client.get(f"{API}/tokenizers/{tokenizer_res['resource_id']}", headers=owner).json()
    assert tokenizer["source_provenance"]["source_relative_path"] == "tokenizer/tokenizer.json"
    assert tokenizer["source_provenance"]["source_sha256"] == tokenizer_res["source_sha256"]
    assert tokenizer["source_provenance"]["source_directory_id"] == record["source_directory_id"]

    _make_second_user(session_factory)
    other, other_headers = _login_second_user(client)
    assert other.get(f"{API}/imports/{record['id']}", headers=other_headers).status_code == 404
    assert other.get(f"{API}/imports/projects/{project['id']}", headers=other_headers).status_code == 404
    assert other.post(f"{API}/imports/{record['id']}/import", json={"confirm": True}, headers=other_headers).status_code == 404
    assert other.post(f"{API}/imports/{record['id']}/verify", headers=other_headers).status_code == 404
    assert other.get(f"{API}/imports/provenance?resource_type=tokenizer", headers=other_headers).json()["total"] == 0
    assert other.get(f"{API}/imports", headers=other_headers).json()["total"] == 0
    # Cross-owner project view with owner id also fails.
    assert other.get(
        f"{API}/imports/projects/{project['id']}?provider=unexus", headers=other_headers
    ).status_code == 404


# 30: failed import cleanup (record limit failure after artifact storage, conflict)
def test_failed_import_cleanup_after_record_limit_and_identifier_conflict(tmp_path, client, owner, session_factory, monkeypatch):
    root, fixture, project = _setup(
        client,
        owner,
        tmp_path,
        include_history=False,
        include_checkpoints=False,
        include_weights=False,
    )
    monkeypatch.setattr(get_settings(), "max_dataset_records", 2)
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201
    unique_text = f"unique cleanup sample {new_id()} hola mundo genesis"
    (root / "data" / "train.jsonl").write_text(
        "\n".join(json.dumps({"text": f"{unique_text} {index}", "split": "train"}) for index in range(6)) + "\n",
        encoding="utf-8",
    )
    scanned = _scan(client, owner, project["id"], root)
    assert scanned.status_code == 201
    train_sha = hashlib.sha256((root / "data" / "train.jsonl").read_bytes()).hexdigest()
    failed = _import(client, owner, scanned.json()["id"], _selection(import_datasets=True))
    result = failed.json()
    assert result["status"] == "failed"
    assert any(item["code"] == "dataset_record_limit_exceeded" for item in result["report"]["failed_items"])
    with session_factory() as db:
        assert (db.scalar(select(func.count(Dataset.id)).where(Dataset.project_id == project["id"])) or 0) == 0
        assert (db.scalar(select(func.count(DatasetVersion.id))) or 0) == 0
        assert (db.scalar(select(func.count(Artifact.id)).where(Artifact.sha256 == train_sha)) or 0) == 0
        artifact_rows = db.scalar(select(func.count(Artifact.id)).where(Artifact.sha256 == train_sha)) or 0
        assert artifact_rows == 0
    from app.core.storage import ArtifactStore

    store = __import__("app.services.artifact_service", fromlist=["get_store"]).get_store()
    assert not store.path_for(ArtifactStore.storage_key(train_sha)).exists()

    # Identifier conflict: existing model is never overwritten; failed component cleans up.
    monkeypatch.setattr(get_settings(), "max_dataset_records", 50_000)
    existing = create_model(client, owner, project["id"], name="Existing", identifier="fixture-conflict-model")
    scan2 = _scan(client, owner, project["id"], root)
    before_count = 0
    with session_factory() as db:
        before_count = db.scalar(select(func.count(ModelVersion.id))) or 0
    conflict = _import(
        client,
        owner,
        scan2.json()["id"],
        _selection(import_architecture=True, model_identifier="fixture-conflict-model"),
    )
    body = conflict.json()
    assert body["status"] == "failed"
    failed_items = body["report"]["failed_items"]
    assert any(item["code"] in ("model_identifier_taken", "architecture_incompatible") for item in failed_items) or any(
        item["code"] == "architecture_import_failed" for item in failed_items
    )
    # The architecture component rejects duplicates with a clear conflict when importable.
    with session_factory() as db:
        models = list(db.scalars(select(RegisteredModel).where(RegisteredModel.project_id == project["id"], RegisteredModel.identifier == "fixture-conflict-model")))
        assert len(models) == 1 and models[0].id == existing["id"]


# 31: artifact integrity verification and tamper detection
def test_artifact_integrity_verification_and_tamper_detection(tmp_path, client, owner):
    root, fixture, project = _setup(
        client,
        owner,
        tmp_path,
        include_history=False,
        include_checkpoints=False,
        include_weights=False,
    )
    scanned = _scan(client, owner, project["id"], root)
    executed = _import(client, owner, scanned.json()["id"], _selection(import_tokenizer=True))
    result = executed.json()
    assert result["status"] == "completed", result["report"]["failed_items"]
    artifact_res = next(
        res for res in result["report"]["resources"]
        if res["resource_type"] == "artifact" and res["details"].get("artifact_kind") == "tokenizer"
    )
    verified = client.post(f"{API}/imports/{scanned.json()['id']}/verify", headers=owner)
    assert verified.status_code == 200
    assert verified.json()["report"]["verification"]["ok"] is True
    assert verified.json()["report"]["verification"]["source_unchanged"] is True
    artifact = client.get(f"{API}/tokenizers/{next(res for res in result['report']['resources'] if res['resource_type'] == 'tokenizer')['resource_id']}", headers=owner).json()
    from app.core.storage import ArtifactStore

    store = __import__("app.services.artifact_service", fromlist=["get_store"]).get_store()
    key = ArtifactStore.storage_key(hashlib.sha256(fixture["tokenizer_bytes"]).hexdigest())
    path = store.path_for(key)
    original = path.read_bytes()
    try:
        path.write_bytes(b"tampered")
        tampered = client.post(f"{API}/imports/{scanned.json()['id']}/verify", headers=owner)
        assert tampered.status_code == 200
        verification = tampered.json()["report"]["verification"]
        assert verification["ok"] is False
        assert verification["failed"] >= 1
        failed_items = [item for item in verification["items"] if item["status"] == "failed"]
        assert any(item["resource_id"] == artifact_res["resource_id"] for item in failed_items)
    finally:
        path.write_bytes(original)
    restored = client.post(f"{API}/imports/{scanned.json()['id']}/verify", headers=owner)
    assert restored.json()["report"]["verification"]["ok"] is True


# Full E2E with real serialized fixture artifacts, Model Studio, resume, originals unchanged.
def test_e2e_fixture_import(tmp_path, client, owner):
    root = tmp_path / "unexus-source"
    fixture = build_fixture(root)
    before = snapshot_tree(root)
    project = create_project(client, owner, name="Fixture uNexus", identifier="unexus-fixture")

    scan = _scan(client, owner, project["id"], root)
    assert scan.status_code == 201, scan.text
    scanned = scan.json()
    assert scanned["status"] == "scanned"
    preview = scanned["preview"]
    assert preview["architecture"]["status"].startswith("verified")
    assert preview["architecture"]["parameter_count"] > 0
    assert preview["tokenizer"]["compatibility"] in ("Compatible", "Compatible with warnings")
    assert preview["datasets"]["groups"][0]["record_count"] == 10
    assert preview["weights"]["weights"][0]["loadable"] is True
    assert len(preview["checkpoints"]["plans"]) == 2
    plans = {plan["descriptor_path"]: plan for plan in preview["checkpoints"]["plans"]}
    assert plans["checkpoints/latest.json"]["status"] == "full_resumable"
    assert plans["checkpoints/best.json"]["status"] == "weights_only"

    confirm = client.post(
        f"{API}/imports/{scanned['id']}/import",
        json={"confirm": False},
        headers=owner,
    )
    assert confirm.status_code == 422
    assert confirm.json()["error"]["code"] == "import_confirmation_required"

    executed = client.post(
        f"{API}/imports/{scanned['id']}/import",
        json={"confirm": True, "selection": {"model_identifier": "unexus-fixture-model"}},
        headers=owner,
    )
    assert executed.status_code == 200, executed.text
    result = executed.json()
    assert result["status"] == "completed", json.dumps(result["report"]["failed_items"], indent=2)
    types = {res["resource_type"] for res in result["report"]["resources"]}
    assert {"model", "tokenizer", "dataset", "dataset_version", "training_job", "checkpoint", "artifact"} <= types

    model_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "model")
    model = client.get(f"{API}/models/{model_res['resource_id']}", headers=owner)
    assert model.status_code == 200, model.text
    model_detail = model.json()
    assert model_detail["identifier"] == "unexus-fixture-model"
    assert model_detail["versions"][0]["tokenizer_id"] is not None

    job_res = next(res for res in result["report"]["resources"] if res["resource_type"] == "training_job")
    job = client.get(f"{API}/training/jobs/{job_res['resource_id']}", headers=owner)
    assert job.status_code == 200, job.text
    job_detail = job.json()
    assert job_detail["status"] == "completed"
    assert job_detail["result_metadata"]["imported_historical"] is True
    assert job_detail["result_metadata"]["genesis_executed"] is False
    metrics = client.get(f"{API}/training/jobs/{job_res['resource_id']}/metrics", headers=owner)
    assert metrics.status_code == 200, metrics.text
    assert metrics.json()["total"] == 4

    checkpoints = [res for res in result["report"]["resources"] if res["resource_type"] == "checkpoint"]
    assert len(checkpoints) == 2
    for res in checkpoints:
        fetched = client.get(f"{API}/training/checkpoints/{res['resource_id']}", headers=owner)
        assert fetched.status_code == 200, fetched.text
    full_res = next(res for res in checkpoints if res["details"]["checkpoint_type"] == "full")
    full = client.get(f"{API}/training/checkpoints/{full_res['resource_id']}", headers=owner).json()
    assert full["resumable"] is True
    assert full["can_resume"] is True, full
    weights_only_res = next(res for res in checkpoints if res["details"]["checkpoint_type"] == "weights_only")
    weights_only = client.get(f"{API}/training/checkpoints/{weights_only_res['resource_id']}", headers=owner).json()
    assert weights_only["resumable"] is False
    assert weights_only["can_resume"] is False

    verified = client.post(f"{API}/imports/{scanned['id']}/verify", headers=owner)
    assert verified.status_code == 200, verified.text
    verification = verified.json()["report"]["verification"]
    assert verification["ok"] is True, verification
    assert verification["source_unchanged"] is True
    assert snapshot_tree(root) == before

    view = client.get(f"{API}/imports/projects/{project['id']}", headers=owner)
    assert view.status_code == 200, view.text
    view_data = view.json()
    assert view_data["models"] and view_data["tokenizers"] and view_data["datasets"]
    assert view_data["checkpoints"] and view_data["training_history"]

    resumed = client.post(
        f"{API}/imports/{scanned['id']}/resume",
        json={"checkpoint_id": full_res["resource_id"], "mode": "full"},
        headers=owner,
    )
    assert resumed.status_code == 202, resumed.text
    resumed_job = resumed.json()
    assert resumed_job["resumed_from_checkpoint_id"] == full_res["resource_id"]
    assert resumed_job["current_step"] == 2

    refused = client.post(
        f"{API}/imports/{scanned['id']}/resume",
        json={"checkpoint_id": weights_only_res["resource_id"], "mode": "full"},
        headers=owner,
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "checkpoint_not_resumable"
