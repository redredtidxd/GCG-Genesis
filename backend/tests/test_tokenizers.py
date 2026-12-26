"""M2 Tokenizer Manager tests: real training, import/export, counts, links, isolation."""

from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from tokenizers import Tokenizer as HfTokenizer
from tokenizers import models, pre_tokenizers

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.storage import ArtifactStore
from app.core.utils import new_id, utcnow
from app.models.artifact import Artifact
from app.models.user import User
from tests.conftest import OTHER_PASSWORD
from tests.helpers import (
    API,
    create_dataset,
    create_model,
    create_model_version,
    create_project,
    make_model_config,
    upload_version,
)

CORPUS_LINES = [
    f"hola mundo genesis tokenizer linea {index} con texto variado"
    for index in range(12)
] + [
    f"hello world genesis tokenizer line {index} with varied text"
    for index in range(12)
]


def _setup_corpus(client, owner, *, project_identifier="tok-project", content=None):
    project = create_project(
        client, owner, name="Tokenizer Project", identifier=project_identifier
    )
    dataset = create_dataset(
        client, owner, project["id"], name="Tokenizer Corpus", identifier="tok-corpus"
    )
    text = content if content is not None else "\n".join(CORPUS_LINES) + "\n"
    version = upload_version(
        client, owner, dataset["id"], filename="corpus.txt", content=text, version="v0.1"
    )
    assert version.status_code == 201, version.text
    return project, dataset, version.json()


def _train(
    client,
    owner,
    project,
    dataset_version,
    *,
    identifier="tiny-bpe",
    version_label="v0.1",
    algorithm="bpe",
    vocab_size=320,
    extra=None,
):
    payload = {
        "project_id": project["id"],
        "name": f"{identifier} {version_label}",
        "identifier": identifier,
        "version": version_label,
        "algorithm": algorithm,
        "vocab_size": vocab_size,
        "corpus": {"dataset_version_id": dataset_version["id"]},
    }
    if extra:
        payload.update(extra)
    response = client.post(f"{API}/tokenizers", json=payload, headers=owner)
    assert response.status_code == 202, response.text
    queued = response.json()
    assert queued["status"] == "queued"
    assert queued["artifact_sha256"] is None
    detail = client.get(f"{API}/tokenizers/{queued['id']}", headers=owner)
    assert detail.status_code == 200, detail.text
    return detail.json()


def _import(client, owner, project_id, data, *, identifier="imported-tok", version="v0.1", filename="tokenizer.json"):
    return client.post(
        f"{API}/tokenizers/import",
        files={"file": (filename, data, "application/json")},
        data={
            "project_id": project_id,
            "name": f"Imported {identifier}",
            "identifier": identifier,
            "version": version,
            "notes": "Unit test import.",
        },
        headers=owner,
    )


def _export(client, owner, tokenizer_id):
    response = client.get(f"{API}/tokenizers/{tokenizer_id}/export", headers=owner)
    assert response.status_code == 200, response.text
    return response


def _synthetic_bpe_16k() -> bytes:
    chars = [chr(index) for index in range(32, 127)]
    vocab = {char: index for index, char in enumerate(chars)}
    index = len(vocab)
    while index < 16000:
        vocab[f"<filler{index}>"] = index
        index += 1
    tokenizer = HfTokenizer(models.BPE(vocab=vocab, merges=[]))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    return tokenizer.to_str().encode("utf-8")


def _make_second_user(session_factory, email="other-tokenizer@gcg.example"):
    with session_factory() as db:
        user = User(
            id=new_id(),
            email=email,
            name="Other Tokenizer Owner",
            password_hash=hash_password(OTHER_PASSWORD),
            role="owner",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(user)
        db.commit()
        return user.id


def _login_second_user(client, email="other-tokenizer@gcg.example"):
    other = TestClient(client.app)
    response = other.post(
        f"{API}/auth/login", json={"email": email, "password": OTHER_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return other, {"X-CSRF-Token": response.json()["csrf_token"]}


def test_bpe_training_is_real_metadata_complete_and_audited(client, owner):
    project, dataset, version = _setup_corpus(client, owner)
    tokenizer = _train(
        client,
        owner,
        project,
        version,
        vocab_size=320,
        extra={
            "min_frequency": 2,
            "special_tokens": ["<unk>", "<pad>", "<bos>", "<eos>"],
            "normalizer": "nfkc_lowercase",
            "pre_tokenizer": "byte_level",
            "decoder": "byte_level",
            "language_metadata": ["es", "en"],
        },
    )
    assert tokenizer["status"] == "ready"
    assert tokenizer["source"] == "trained"
    assert tokenizer["algorithm"] == "bpe"
    assert tokenizer["vocab_size"] == 320  # requested value is never changed
    assert 257 <= tokenizer["actual_vocab_size"] <= 320
    assert tokenizer["special_tokens"] == ["<unk>", "<pad>", "<bos>", "<eos>"]
    assert tokenizer["normalization"] == {"type": "nfkc_lowercase"}
    assert tokenizer["pre_tokenization"] == {"type": "byte_level"}
    assert tokenizer["decoder"] == {"type": "byte_level"}
    assert tokenizer["training_config"]["vocab_size"] == 320
    assert tokenizer["training_config"]["min_frequency"] == 2
    assert tokenizer["training_config"]["language_metadata"] == ["es", "en"]
    assert tokenizer["training_config"]["corpus"]["dataset_version_id"] == version["id"]
    assert tokenizer["training_config"]["corpus"]["document_count"] == 24
    assert tokenizer["artifact_sha256"] and len(tokenizer["artifact_sha256"]) == 64
    assert tokenizer["artifact_size_bytes"] and tokenizer["artifact_size_bytes"] > 100
    assert tokenizer["artifact_checksum_valid"] is True
    assert tokenizer["error_code"] is None and tokenizer["error_message"] is None
    assert tokenizer["source_provenance"]["origin"] == "trained"
    assert tokenizer["source_provenance"]["engine_version"] == "0.23.3"
    assert tokenizer["source_provenance"]["training_result"]["actual_vocab_size"] == tokenizer["actual_vocab_size"]
    assert [item["version"] for item in tokenizer["version_history"]] == ["v0.1"]
    assert tokenizer["associated_models"] == []
    assert tokenizer["associated_datasets"] == []

    exported = _export(client, owner, tokenizer["id"])
    data = exported.content
    assert hashlib.sha256(data).hexdigest() == tokenizer["artifact_sha256"]
    assert exported.headers["X-Content-SHA256"] == tokenizer["artifact_sha256"]
    assert "attachment; filename=" in exported.headers["content-disposition"]
    assert exported.headers["content-disposition"].endswith('.tokenizer.json"')
    parsed = json.loads(data.decode("utf-8"))
    assert parsed["model"]["type"] == "BPE"
    assert len(parsed["model"]["vocab"]) == tokenizer["actual_vocab_size"]

    jobs = client.get(f"{API}/jobs?kind=tokenizer.train", headers=owner).json()
    assert jobs["total"] == 1
    job = jobs["items"][0]
    assert job["state"] == "completed"
    assert job["result"]["tokenizer_id"] == tokenizer["id"]
    assert job["result"]["actual_vocab_size"] == tokenizer["actual_vocab_size"]
    audit = client.get(f"{API}/audit?resource_type=tokenizer", headers=owner).json()
    actions = [item["action"] for item in audit["items"]]
    assert "tokenizer.training_queued" in actions and "tokenizer.trained" in actions

    caps = client.get(f"{API}/tokenizers/capabilities", headers=owner).json()
    assert caps["algorithms"][0]["engine_version"] == "0.23.3"
    assert set(caps["compatible_algorithms"]) == {"bpe", "wordpiece", "unigram"}
    assert caps["max_tokenizer_file_bytes"] == get_settings().max_tokenizer_file_bytes


def test_wordpiece_unigram_special_tokens_and_text_inspection(client, owner):
    project, dataset, version = _setup_corpus(client, owner)

    wordpiece = _train(
        client,
        owner,
        project,
        version,
        identifier="tiny-wordpiece",
        algorithm="wordpiece",
        vocab_size=80,
    )
    assert wordpiece["status"] == "ready"
    assert wordpiece["algorithm"] == "wordpiece"
    assert wordpiece["actual_vocab_size"] is not None and wordpiece["actual_vocab_size"] <= 80
    assert "[UNK]" in wordpiece["special_tokens"]
    assert wordpiece["normalization"]["type"] == "nfkc_lowercase"
    assert wordpiece["pre_tokenization"]["type"] == "bert"

    unigram = _train(
        client,
        owner,
        project,
        version,
        identifier="tiny-unigram",
        algorithm="unigram",
        vocab_size=64,
    )
    assert unigram["status"] == "ready"
    assert unigram["algorithm"] == "unigram"
    assert unigram["actual_vocab_size"] is not None and unigram["actual_vocab_size"] <= 64
    assert "<unk>" in unigram["special_tokens"]
    assert unigram["pre_tokenization"]["type"] == "metaspace"

    bpe = _train(
        client,
        owner,
        project,
        version,
        identifier="tiny-special",
        vocab_size=320,
        extra={"special_tokens": ["<unk>", "<pad>", "<bos>", "<eos>"]},
    )
    sample = "<bos> hola mundo <eos>"
    inspected = client.post(
        f"{API}/tokenizers/{bpe['id']}/inspect",
        json={"text": sample},
        headers=owner,
    )
    assert inspected.status_code == 200, inspected.text
    result = inspected.json()
    assert result["text"] == sample
    assert result["token_count"] == len(result["token_ids"]) == len(result["pieces"])
    assert "<bos>" in result["pieces"] and "<eos>" in result["pieces"]
    assert result["decoded"] == sample
    assert result["token_ids"] == [int(item) for item in result["token_ids"]]
    assert all(isinstance(item, int) for item in result["token_ids"])

    empty = client.post(
        f"{API}/tokenizers/{bpe['id']}/inspect", json={"text": ""}, headers=owner
    )
    assert empty.status_code == 200
    assert empty.json()["token_count"] == 0
    assert empty.json()["token_ids"] == []

    # Invalid configuration is rejected explicitly, never silently rewritten.
    bad_vocab = client.post(
        f"{API}/tokenizers",
        json={
            "project_id": project["id"],
            "name": "Too Small BPE",
            "identifier": "too-small",
            "version": "v0.1",
            "algorithm": "bpe",
            "vocab_size": 100,
            "corpus": {"dataset_version_id": version["id"]},
        },
        headers=owner,
    )
    assert bad_vocab.status_code == 422
    assert "Byte-level BPE needs a vocabulary size" in json.dumps(bad_vocab.json())

    unigram_freq = client.post(
        f"{API}/tokenizers",
        json={
            "project_id": project["id"],
            "name": "Unigram Frequency",
            "identifier": "uni-freq",
            "version": "v0.1",
            "algorithm": "unigram",
            "vocab_size": 64,
            "min_frequency": 2,
            "corpus": {"dataset_version_id": version["id"]},
        },
        headers=owner,
    )
    assert unigram_freq.status_code == 422
    assert "Unigram training does not support" in json.dumps(unigram_freq.json())

    missing_unk = client.post(
        f"{API}/tokenizers",
        json={
            "project_id": project["id"],
            "name": "WordPiece Missing UNK",
            "identifier": "wp-no-unk",
            "version": "v0.1",
            "algorithm": "wordpiece",
            "vocab_size": 80,
            "special_tokens": ["[PAD]", "[CLS]"],
            "corpus": {"dataset_version_id": version["id"]},
        },
        headers=owner,
    )
    assert missing_unk.status_code == 422
    assert "[UNK]" in json.dumps(missing_unk.json())

    bad_combo = client.post(
        f"{API}/tokenizers",
        json={
            "project_id": project["id"],
            "name": "Bad Combo",
            "identifier": "bad-combo",
            "version": "v0.1",
            "algorithm": "bpe",
            "vocab_size": 320,
            "pre_tokenizer": "byte_level",
            "decoder": "bpe",
            "corpus": {"dataset_version_id": version["id"]},
        },
        headers=owner,
    )
    assert bad_combo.status_code == 422
    assert "byte-level decoder" in json.dumps(bad_combo.json()).lower()


def test_import_export_checksum_invalid_and_corrupted_artifacts(client, owner, session_factory):
    project, dataset, version = _setup_corpus(client, owner, project_identifier="import-project")
    trained = _train(client, owner, project, version, identifier="export-source", vocab_size=320)
    original = _export(client, owner, trained["id"]).content
    original_sha = hashlib.sha256(original).hexdigest()

    with TestClient(client.app) as anonymous:
        assert anonymous.post(f"{API}/tokenizers", json={}).status_code == 401
        assert anonymous.get(f"{API}/tokenizers").status_code == 401
        assert anonymous.get(f"{API}/tokenizers/{trained['id']}").status_code == 401
        assert anonymous.get(f"{API}/tokenizers/{trained['id']}/export").status_code == 401
        assert anonymous.post(f"{API}/tokenizers/{trained['id']}/inspect", json={"text": "x"}).status_code == 401

    no_csrf = client.post(
        f"{API}/tokenizers/import",
        files={"file": ("tokenizer.json", original, "application/json")},
        data={"project_id": project["id"], "name": "No CSRF", "identifier": "no-csrf"},
    )
    assert no_csrf.status_code == 403

    imported = _import(
        client,
        owner,
        project["id"],
        original,
        identifier="imported-copy",
        filename="../../tokenizer.json",
    )
    assert imported.status_code == 201, imported.text
    token = imported.json()
    assert token["status"] == "ready"
    assert token["source"] == "imported"
    assert token["algorithm"] == "bpe"
    assert token["actual_vocab_size"] == trained["actual_vocab_size"]
    assert token["vocab_size"] == trained["actual_vocab_size"]
    assert token["artifact_sha256"] == original_sha
    assert client.get(f"{API}/tokenizers/{token['id']}", headers=owner).json()["artifact_checksum_valid"] is True
    assert token["source_provenance"]["original_filename"] == "tokenizer.json"
    assert token["source_provenance"]["source_sha256"] == original_sha
    assert token["source_provenance"]["preserved_unchanged"] is True
    assert token["artifact_size_bytes"] == len(original)

    exported = _export(client, owner, token["id"])
    assert exported.content == original  # imported bytes are preserved unchanged
    assert exported.headers["X-Content-SHA256"] == original_sha

    # Re-importing the same bytes under a new version deduplicates the artifact row.
    second_copy = _import(
        client, owner, project["id"], original, identifier="imported-copy", version="v0.2"
    )
    assert second_copy.status_code == 201, second_copy.text
    assert second_copy.json()["artifact_sha256"] == original_sha
    resources = client.get(f"{API}/resources", headers=owner).json()
    tokenizer_artifacts = [
        item
        for item in session_factory().scalars(select(Artifact)).all()
        if item.sha256 == original_sha
    ]
    assert len(tokenizer_artifacts) == 1
    assert resources["storage"]["kinds"].get("tokenizer", 0) >= len(original)

    duplicate = _import(
        client, owner, project["id"], original, identifier="imported-copy", version="v0.1"
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "tokenizer_version_taken"

    invalid_cases = [
        (b"not json", "tokenizer.json", "not valid JSON"),
        (b"[]", "tokenizer.json", "top-level JSON value must be an object"),
        (json.dumps({"model": {"type": "WordLevel", "vocab": {"a": 0}}}).encode(), "tokenizer.json", "Unsupported tokenizer model type 'WordLevel'"),
        (json.dumps({"model": {"type": "BPE", "vocab": {"a": 0}}}).encode(), "tokenizer.json", "missing the 'model.merges'"),
        (b"{}", "tokenizer.txt", "Unsupported tokenizer file type"),
    ]
    for data, filename, expected in invalid_cases:
        response = _import(
            client, owner, project["id"], data, identifier="invalid-tok", filename=filename
        )
        assert response.status_code == 422, (filename, response.text)
        error = response.json()["error"]
        assert error["code"] == "tokenizer_incompatible" or error["code"] == "validation_error"
        assert expected in error["message"]
        assert error["fields"][0]["field"] == "file"

    failed_jobs = client.get(f"{API}/jobs?kind=tokenizer.import&state=failed", headers=owner).json()
    assert failed_jobs["total"] >= 1

    # Corrupt the stored bytes of a dedicated tokenizer and verify detection.
    victim = _import(
        client, owner, project["id"], original, identifier="corrupt-victim", version="v0.1"
    ).json()
    store = ArtifactStore()
    storage_key = f"sha256/{original_sha[:2]}/{original_sha}"
    path = store.path_for(storage_key)
    path.write_bytes(b"corrupted tokenizer bytes")
    detail = client.get(f"{API}/tokenizers/{victim['id']}", headers=owner).json()
    assert detail["artifact_checksum_valid"] is False
    inspect = client.post(
        f"{API}/tokenizers/{victim['id']}/inspect", json={"text": "hola"}, headers=owner
    )
    assert inspect.status_code == 409
    assert inspect.json()["error"]["code"] == "tokenizer_artifact_corrupted"
    blocked_export = client.get(f"{API}/tokenizers/{victim['id']}/export", headers=owner)
    assert blocked_export.status_code == 409
    assert blocked_export.json()["error"]["code"] == "tokenizer_artifact_corrupted"
    path.write_bytes(original)

    audit = client.get(f"{API}/audit?resource_type=tokenizer", headers=owner).json()
    actions = [item["action"] for item in audit["items"]]
    assert "tokenizer.imported" in actions
    assert "tokenizer.exported" in actions
    assert all("storage_key" not in json.dumps(item) for item in audit["items"])


def test_unexus_compatibility_never_fabricates_and_imports_only_verified_source(
    client, owner, tmp_path, monkeypatch
):
    project, dataset, version = _setup_corpus(client, owner, project_identifier="unexus-project")
    settings = get_settings()
    monkeypatch.setattr(settings, "unexus_source_dir", "")

    unavailable = client.get(f"{API}/tokenizers/unexus/compatibility", headers=owner)
    assert unavailable.status_code == 200
    body = unavailable.json()
    assert body["status"] == "unavailable"
    assert body["source_configured"] is False
    assert body["compatibility_verified"] is False
    assert body["known_profile"]["algorithm"] == "bpe"
    assert body["known_profile"]["vocab_size"] == 16000
    assert body["known_profile"]["languages"] == ["es", "en"]
    assert body["inspected_files"] == []
    assert any("unverified" in item.lower() for item in body["unverified"])

    blocked = client.post(
        f"{API}/tokenizers/import/unexus",
        json={"project_id": project["id"]},
        headers=owner,
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "unexus_source_unavailable"
    assert client.get(f"{API}/tokenizers", headers=owner).json()["total"] == 0

    # A wrong-profile tokenizer is inspected but never accepted as uNexus v0.1.
    wrong_dir = tmp_path / "wrong"
    wrong_dir.mkdir()
    trained_like = _synthetic_bpe_16k()
    wrong_vocab_tokenizer = HfTokenizer.from_str(trained_like.decode("utf-8"))
    wrong_json = json.loads(trained_like.decode("utf-8"))
    wrong_json["model"]["vocab"] = {key: value for key, value in list(wrong_json["model"]["vocab"].items())[:500]}
    (wrong_dir / "tokenizer.json").write_bytes(json.dumps(wrong_json).encode("utf-8"))
    monkeypatch.setattr(settings, "unexus_source_dir", str(wrong_dir))
    wrong = client.get(f"{API}/tokenizers/unexus/compatibility", headers=owner).json()
    assert wrong["status"] == "incompatible"
    assert wrong["compatibility_verified"] is False
    assert wrong["inspected_files"][0]["exists"] is True
    assert wrong["inspected_files"][0]["compatible"] is False
    assert str(wrong_dir) not in json.dumps(wrong)
    wrong_import = client.post(
        f"{API}/tokenizers/import/unexus", json={"project_id": project["id"]}, headers=owner
    )
    assert wrong_import.status_code == 422
    assert wrong_import.json()["error"]["code"] == "unexus_tokenizer_incompatible"
    assert wrong_vocab_tokenizer.get_vocab_size() == 16000

    source_dir = tmp_path / "authorized"
    source_dir.mkdir()
    original = _synthetic_bpe_16k()
    source_file = source_dir / "tokenizer.json"
    source_file.write_bytes(original)
    original_sha = hashlib.sha256(original).hexdigest()
    monkeypatch.setattr(settings, "unexus_source_dir", str(source_dir))

    available = client.get(f"{API}/tokenizers/unexus/compatibility", headers=owner).json()
    assert available["status"] == "available"
    assert available["source_configured"] is True
    assert available["compatibility_verified"] is True
    assert available["never_modified_originals"] is True
    assert str(source_dir) not in json.dumps(available)
    inspected = available["inspected_files"][0]
    assert inspected["filename"] == "tokenizer.json"
    assert inspected["valid"] is True and inspected["compatible"] is True
    assert inspected["algorithm"] == "bpe" and inspected["vocab_size"] == 16000
    assert inspected["sha256"] == original_sha
    assert len(available["unverified"]) >= 2

    imported = client.post(
        f"{API}/tokenizers/import/unexus",
        json={"project_id": project["id"]},
        headers=owner,
    )
    assert imported.status_code == 201, imported.text
    token = imported.json()
    assert token["status"] == "ready"
    assert token["algorithm"] == "bpe"
    assert token["actual_vocab_size"] == 16000
    assert token["source"] == "imported"
    assert token["artifact_sha256"] == original_sha
    provenance = token["source_provenance"]
    assert provenance["profile"] == "unexus_v01"
    assert provenance["compatibility_verified"] is True
    assert provenance["source_label"] == "tokenizer.json"
    assert provenance["known_profile"]["vocab_size"] == 16000
    assert provenance["unverified"]
    assert source_file.read_bytes() == original  # originals are never modified
    assert _export(client, owner, token["id"]).content == original

    duplicate = client.post(
        f"{API}/tokenizers/import/unexus", json={"project_id": project["id"]}, headers=owner
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "tokenizer_version_taken"


def test_dataset_tokenization_actual_counts_multiple_tokenizers_and_duplicate_prevention(
    client, owner, session_factory
):
    content = "hola mundo genesis\nhola mundo genesis\nhello world\n"
    project, dataset, version = _setup_corpus(
        client, owner, project_identifier="count-project", content=content
    )
    assert version["record_count"] == 3
    assert version["duplicate_count"] == 1
    version_sha = version["sha256"]

    bpe = _train(client, owner, project, version, identifier="count-bpe", vocab_size=320)
    wordpiece = _train(
        client, owner, project, version, identifier="count-wp", algorithm="wordpiece", vocab_size=80
    )
    url = f"{API}/datasets/{dataset['id']}/versions/{version['id']}/tokenizations"

    with TestClient(client.app) as anonymous:
        assert anonymous.get(url).status_code == 401
        assert anonymous.post(url, json={"tokenizer_id": bpe["id"]}).status_code == 401

    missing_csrf = client.post(url, json={"tokenizer_id": bpe["id"]})
    assert missing_csrf.status_code == 403

    first = client.post(url, json={"tokenizer_id": bpe["id"]}, headers=owner)
    assert first.status_code == 202, first.text
    first_body = first.json()
    assert first_body["status"] == "queued"
    assert first_body["run_number"] == 1
    assert first_body["tokenizer_id"] == bpe["id"]
    assert first_body["processing_config"] == {
        "include_duplicates": False,
        "add_special_tokens": False,
    }

    listed = client.get(url, headers=owner).json()
    assert listed["total"] == 1
    completed = listed["items"][0]
    assert completed["status"] == "completed"
    assert completed["document_count"] == 2
    assert completed["failed_document_count"] == 0
    assert completed["started_at"] and completed["finished_at"]
    assert completed["token_count"] == sum(
        len(_hf_from_export(client, owner, bpe["id"]).encode(text, add_special_tokens=False).ids)
        for text in ["hola mundo genesis", "hello world"]
    )
    assert completed["token_count"] > 0
    assert completed["result_metadata"]["total_tokens"] == completed["token_count"]
    assert completed["result_metadata"]["duplicates_excluded"] is True
    assert completed["result_metadata"]["add_special_tokens"] is False
    assert completed["result_metadata"]["tokenizer_sha256"] == bpe["artifact_sha256"]

    # Original dataset version is never changed by tokenization.
    unchanged = client.get(f"{API}/datasets/{dataset['id']}", headers=owner).json()
    assert unchanged["versions"][0]["token_count"] is None
    assert unchanged["versions"][0]["sha256"] == version_sha
    assert unchanged["versions"][0]["record_count"] == 3
    assert unchanged["versions"][0]["duplicate_count"] == 1

    duplicate = client.post(url, json={"tokenizer_id": bpe["id"]}, headers=owner)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "dataset_tokenization_exists"
    assert client.get(url, headers=owner).json()["total"] == 1

    rerun = client.post(
        url,
        json={"tokenizer_id": bpe["id"], "force_rerun": True, "include_duplicates": True},
        headers=owner,
    )
    assert rerun.status_code == 202, rerun.text
    assert rerun.json()["run_number"] == 2
    listed = client.get(url, headers=owner).json()
    assert listed["total"] == 2
    latest_bpe = [item for item in listed["items"] if item["tokenizer_id"] == bpe["id"] and item["run_number"] == 2][0]
    assert latest_bpe["document_count"] == 3
    assert latest_bpe["processing_config"]["include_duplicates"] is True
    assert latest_bpe["token_count"] == sum(
        len(_hf_from_export(client, owner, bpe["id"]).encode(text, add_special_tokens=False).ids)
        for text in ["hola mundo genesis", "hola mundo genesis", "hello world"]
    )

    second_tokenizer = client.post(url, json={"tokenizer_id": wordpiece["id"]}, headers=owner)
    assert second_tokenizer.status_code == 202, second_tokenizer.text
    assert second_tokenizer.json()["run_number"] == 1
    listed = client.get(url, headers=owner).json()
    assert listed["total"] == 3
    wp_row = [item for item in listed["items"] if item["tokenizer_id"] == wordpiece["id"]][0]
    assert wp_row["status"] == "completed"
    assert wp_row["tokenizer_algorithm"] == "wordpiece"
    assert wp_row["token_count"] == sum(
        len(_hf_from_export(client, owner, wordpiece["id"]).encode(text, add_special_tokens=False).ids)
        for text in ["hola mundo genesis", "hello world"]
    )
    assert wp_row["token_count"] > 0
    assert len({item["tokenizer_id"] for item in listed["items"]}) == 2

    jobs = client.get(f"{API}/jobs?kind=dataset.tokenize", headers=owner).json()
    assert jobs["total"] == 3
    assert all(item["state"] == "completed" for item in jobs["items"])

    # A tokenizer version used by tokenization records cannot be deleted.
    in_use = client.delete(f"{API}/tokenizers/{bpe['id']}?confirm=true", headers=owner)
    assert in_use.status_code == 409
    assert in_use.json()["error"]["code"] == "tokenizer_in_use"

    # Cross-project tokenizer is rejected.
    other_project, _, other_version = _setup_corpus(
        client, owner, project_identifier="count-other-project"
    )
    other_dataset = create_dataset(
        client, owner, other_project["id"], identifier="count-other-data", name="Other data"
    )
    other_uploaded = upload_version(client, owner, other_dataset["id"], version="v0.1").json()
    cross_project = client.post(
        f"{API}/datasets/{other_dataset['id']}/versions/{other_uploaded['id']}/tokenizations",
        json={"tokenizer_id": bpe["id"]},
        headers=owner,
    )
    assert cross_project.status_code == 422
    assert cross_project.json()["error"]["code"] == "tokenizer_project_mismatch"

    # Archived dataset blocks tokenization.
    client.patch(f"{API}/datasets/{dataset['id']}", json={"status": "archived"}, headers=owner)
    archived = client.post(
        url,
        json={"tokenizer_id": wordpiece["id"], "force_rerun": True},
        headers=owner,
    )
    assert archived.status_code == 409
    assert archived.json()["error"]["code"] == "dataset_archived"


def _hf_from_export(client, owner, tokenizer_id):
    return HfTokenizer.from_str(_export(client, owner, tokenizer_id).content.decode("utf-8"))


def test_model_tokenizer_link_compatibility_confirmation_and_associations(client, owner):
    project, dataset, version = _setup_corpus(client, owner, project_identifier="model-link-project")
    bpe = _train(client, owner, project, version, identifier="link-bpe", vocab_size=320)
    actual = bpe["actual_vocab_size"]
    assert actual >= 257

    model = create_model(client, owner, project["id"], identifier="linked-model")
    matching_config = make_model_config(
        vocab_size=actual, tokenizer={"kind": "bpe", "vocab_size": actual}
    )
    version_response = client.post(
        f"{API}/models/{model['id']}/versions",
        json={"version": "v0.1", "config": matching_config, "tokenizer_id": bpe["id"]},
        headers=owner,
    )
    assert version_response.status_code == 201, version_response.text
    model_version = version_response.json()
    assert model_version["tokenizer_id"] == bpe["id"]
    assert model_version["tokenizer"]["identifier"] == "link-bpe"
    assert model_version["tokenizer"]["actual_vocab_size"] == actual
    assert model_version["tokenizer"]["artifact_sha256"] == bpe["artifact_sha256"]

    detail = client.get(f"{API}/models/{model['id']}", headers=owner).json()
    assert detail["versions"][0]["tokenizer"]["id"] == bpe["id"]
    tokenizer_detail = client.get(f"{API}/tokenizers/{bpe['id']}", headers=owner).json()
    assert tokenizer_detail["associated_models"] == [
        {
            "model_id": model["id"],
            "model_name": model["name"],
            "model_identifier": model["identifier"],
            "version_id": model_version["id"],
            "version": "v0.1",
        }
    ]

    # Incompatible tokenizer passed at version creation is rejected.
    bad_vocab_config = make_model_config(
        vocab_size=actual + 5, tokenizer={"kind": "bpe", "vocab_size": actual + 5}
    )
    rejected = client.post(
        f"{API}/models/{model['id']}/versions",
        json={"version": "v0.2", "config": bad_vocab_config, "tokenizer_id": bpe["id"]},
        headers=owner,
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "tokenizer_incompatible"
    assert "actual vocabulary size" in rejected.json()["error"]["message"]
    assert client.get(f"{API}/models/{model['id']}", headers=owner).json()["version_count"] == 1

    # v0.2 starts without a tokenizer, then links the compatible one.
    v2 = create_model_version(client, owner, model["id"], version="v0.2", config=matching_config)
    assert v2["tokenizer"] is None
    linked = client.post(
        f"{API}/models/{model['id']}/versions/{v2['id']}/tokenizer",
        json={"tokenizer_id": bpe["id"]},
        headers=owner,
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["tokenizer_id"] == bpe["id"]
    assert linked.json()["tokenizer"]["id"] == bpe["id"]

    # Algorithm and vocab mismatches are reported precisely.
    wrong_algorithm_config = make_model_config(
        vocab_size=actual, tokenizer={"kind": "wordpiece", "vocab_size": actual}
    )
    v3 = create_model_version(client, owner, model["id"], version="v0.3", config=wrong_algorithm_config)
    wrong_algorithm = client.post(
        f"{API}/models/{model['id']}/versions/{v3['id']}/tokenizer",
        json={"tokenizer_id": bpe["id"]},
        headers=owner,
    )
    assert wrong_algorithm.status_code == 422
    assert "Tokenizer algorithm is bpe" in wrong_algorithm.json()["error"]["message"]

    # A different tokenizer version needs explicit confirmation before replacement.
    second_bpe = _train(client, owner, project, version, identifier="link-bpe", version_label="v0.2", vocab_size=320)
    assert second_bpe["actual_vocab_size"] == actual
    unconfirmed = client.post(
        f"{API}/models/{model['id']}/versions/{v2['id']}/tokenizer",
        json={"tokenizer_id": second_bpe["id"]},
        headers=owner,
    )
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["error"]["code"] == "tokenizer_replace_confirmation_required"
    assert "incompatible" in unconfirmed.json()["error"]["message"].lower()
    unchanged = client.get(f"{API}/models/{model['id']}", headers=owner).json()
    assert [v for v in unchanged["versions"] if v["id"] == v2["id"]][0]["tokenizer_id"] == bpe["id"]

    confirmed = client.post(
        f"{API}/models/{model['id']}/versions/{v2['id']}/tokenizer",
        json={"tokenizer_id": second_bpe["id"], "confirm_replace": True},
        headers=owner,
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["tokenizer_id"] == second_bpe["id"]
    audit = client.get(f"{API}/audit?resource_type=model_version", headers=owner).json()
    replaced = [item for item in audit["items"] if item["action"] == "model.tokenizer_replaced"]
    assert replaced and replaced[0]["details"]["weights_compatibility_warning"] is True
    assert replaced[0]["details"]["previous_tokenizer_id"] == bpe["id"]

    unlink_unconfirmed = client.post(
        f"{API}/models/{model['id']}/versions/{v2['id']}/tokenizer",
        json={"tokenizer_id": None},
        headers=owner,
    )
    assert unlink_unconfirmed.status_code == 409
    unlinked = client.post(
        f"{API}/models/{model['id']}/versions/{v2['id']}/tokenizer",
        json={"tokenizer_id": None, "confirm_replace": True},
        headers=owner,
    )
    assert unlinked.status_code == 200
    assert unlinked.json()["tokenizer_id"] is None

    # Version history shares identifier and project.
    history = client.get(f"{API}/tokenizers/{second_bpe['id']}", headers=owner).json()["version_history"]
    assert {item["version"] for item in history} == {"v0.1", "v0.2"}

    # Imported model can also carry the tokenizer reference.
    imported_model = client.post(
        f"{API}/models/import",
        json={
            "project_id": project["id"],
            "name": "Imported Linked",
            "identifier": "imported-linked",
            "series": "U",
            "description": "",
            "version": "v0.1",
            "config": matching_config,
            "tokenizer_id": bpe["id"],
        },
        headers=owner,
    )
    assert imported_model.status_code == 201, imported_model.text
    assert imported_model.json()["versions"][0]["tokenizer"]["id"] == bpe["id"]

    # A tokenizer referenced by a model version cannot be deleted.
    in_use = client.delete(f"{API}/tokenizers/{bpe['id']}?confirm=true", headers=owner)
    assert in_use.status_code == 409
    assert in_use.json()["error"]["code"] == "tokenizer_in_use"


def test_delete_requires_confirmation_cleans_artifacts_and_audits(client, owner):
    project, dataset, version = _setup_corpus(client, owner, project_identifier="delete-project")
    disposable = _train(client, owner, project, version, identifier="disposable", vocab_size=350)
    assert disposable["status"] == "ready"
    sha = disposable["artifact_sha256"]
    store = ArtifactStore()
    key = f"sha256/{sha[:2]}/{sha}"
    assert store.exists(key)

    unconfirmed = client.delete(f"{API}/tokenizers/{disposable['id']}", headers=owner)
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["error"]["code"] == "tokenizer_delete_confirmation_required"
    assert client.get(f"{API}/tokenizers/{disposable['id']}", headers=owner).status_code == 200

    deleted = client.delete(f"{API}/tokenizers/{disposable['id']}?confirm=true", headers=owner)
    assert deleted.status_code == 204
    assert client.get(f"{API}/tokenizers/{disposable['id']}", headers=owner).status_code == 404
    assert not store.exists(key)
    audit = client.get(f"{API}/audit?resource_type=tokenizer", headers=owner).json()
    deleted_event = [item for item in audit["items"] if item["action"] == "tokenizer.deleted"]
    assert deleted_event and deleted_event[0]["details"]["sha256"] == sha
    assert all("storage_key" not in json.dumps(item) for item in audit["items"])

    # Project deletion also removes tokenizer artifacts that become unreferenced.
    disposable_project, _, disposable_version = _setup_corpus(
        client, owner, project_identifier="delete-project-two"
    )
    second = _train(
        client, owner, disposable_project, disposable_version, identifier="disposable-two", vocab_size=355
    )
    second_sha = second["artifact_sha256"]
    second_key = f"sha256/{second_sha[:2]}/{second_sha}"
    assert store.exists(second_key)
    response = client.delete(f"{API}/projects/{disposable_project['id']}", headers=owner)
    assert response.status_code == 204
    assert not store.exists(second_key)
    assert client.get(f"{API}/tokenizers/{second['id']}", headers=owner).status_code == 404


def test_tokenizer_ownership_isolation(client, owner, session_factory):
    owner_project, owner_dataset, owner_version = _setup_corpus(
        client, owner, project_identifier="isolated-owner"
    )
    owner_tokenizer = _train(client, owner, owner_project, owner_version, identifier="owner-tok", vocab_size=320)
    owner_model = create_model(client, owner, owner_project["id"], identifier="owner-model")
    owner_version_model = create_model_version(
        client,
        owner,
        owner_model["id"],
        config=make_model_config(vocab_size=owner_tokenizer["actual_vocab_size"], tokenizer={"kind": "bpe", "vocab_size": owner_tokenizer["actual_vocab_size"]}),
    )
    _make_second_user(session_factory)
    other, other_headers = _login_second_user(client)
    try:
        own_project = create_project(
            other, other_headers, name="Other Project", identifier="other-isolated-project"
        )
        own_dataset = create_dataset(
            other, other_headers, own_project["id"], identifier="other-data", name="Other Data"
        )
        own_version = upload_version(other, other_headers, own_dataset["id"], version="v0.1").json()
        own_model = create_model(other, other_headers, own_project["id"], identifier="other-model")

        assert other.get(f"{API}/tokenizers", headers=other_headers).json()["total"] == 0
        assert other.get(f"{API}/tokenizers/{owner_tokenizer['id']}", headers=other_headers).status_code == 404
        assert other.post(f"{API}/tokenizers/{owner_tokenizer['id']}/inspect", json={"text": "x"}, headers=other_headers).status_code == 404
        assert other.get(f"{API}/tokenizers/{owner_tokenizer['id']}/export", headers=other_headers).status_code == 404
        assert other.delete(f"{API}/tokenizers/{owner_tokenizer['id']}?confirm=true", headers=other_headers).status_code == 404
        assert other.get(
            f"{API}/datasets/{owner_dataset['id']}/versions/{owner_version['id']}/tokenizations",
            headers=other_headers,
        ).status_code == 404

        # Training cannot select another owner's corpus.
        cross_corpus = other.post(
            f"{API}/tokenizers",
            json={
                "project_id": own_project["id"],
                "name": "Stolen Corpus",
                "identifier": "stolen-corpus",
                "version": "v0.1",
                "algorithm": "bpe",
                "vocab_size": 320,
                "corpus": {"dataset_version_id": owner_version["id"]},
            },
            headers=other_headers,
        )
        assert cross_corpus.status_code == 404
        assert cross_corpus.json()["error"]["code"] == "dataset_version_not_found"

        # Tokenizing own data with the owner's tokenizer is invisible.
        cross_tokenize = other.post(
            f"{API}/datasets/{own_dataset['id']}/versions/{own_version['id']}/tokenizations",
            json={"tokenizer_id": owner_tokenizer["id"]},
            headers=other_headers,
        )
        assert cross_tokenize.status_code == 404
        assert cross_tokenize.json()["error"]["code"] == "tokenizer_not_found"

        # Linking owner's tokenizer to other owner's model version is invisible.
        own_model_version = create_model_version(other, other_headers, own_model["id"])
        cross_link = other.post(
            f"{API}/models/{own_model['id']}/versions/{own_model_version['id']}/tokenizer",
            json={"tokenizer_id": owner_tokenizer["id"]},
            headers=other_headers,
        )
        assert cross_link.status_code == 404
        assert cross_link.json()["error"]["code"] == "tokenizer_not_found"

        # Cross-project linking inside the same owner is a precise validation error.
        owner_other_project = create_project(
            client, owner, name="Owner Other", identifier="owner-other-project"
        )
        owner_other_dataset = create_dataset(
            client, owner, owner_other_project["id"], identifier="owner-other-data", name="Owner Other Data"
        )
        owner_other_version = upload_version(client, owner, owner_other_dataset["id"], version="v0.1").json()
        cross_project_link = client.post(
            f"{API}/models/{owner_model['id']}/versions/{owner_version_model['id']}/tokenizer",
            json={"tokenizer_id": _train(client, owner, owner_other_project, owner_other_version, identifier="other-project-tok", vocab_size=320)["id"]},
            headers=owner,
        )
        assert cross_project_link.status_code == 422
        assert cross_project_link.json()["error"]["code"] == "tokenizer_project_mismatch"

        # Foreign data remains unreachable.
        assert other.get(f"{API}/datasets/{owner_dataset['id']}", headers=other_headers).status_code == 404
        assert client.get(f"{API}/tokenizers/{owner_tokenizer['id']}", headers=owner).status_code == 200
    finally:
        other.close()
