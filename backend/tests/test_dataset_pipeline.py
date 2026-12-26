"""M3 Dataset Pipeline tests: streaming, splits, sequences, artifacts, leases, security."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.storage import ArtifactStore
from app.core.utils import new_id, utcnow
from app.engine.data import pipeline as core
from app.engine.tokenizers import get_adapter
from app.models.artifact import Artifact
from app.models.dataset import DatasetRecord, DatasetVersion
from app.models.dataset_pipeline import DatasetPipelineRun
from app.models.job import Job
from app.models.tokenizer import Tokenizer
from app.models.user import User
from app.services import dataset_pipeline_service
from app.worker.pipeline_worker import claim_run, process_claimed_run, run_worker_once
from tests.conftest import OTHER_PASSWORD
from tests.helpers import API, create_dataset, create_project, upload_version


def _lines(count=10):
    return [
        f"genesis dataset pipeline document number {index} with words alpha beta gamma"
        for index in range(count)
    ]


def _setup(client, owner, *, content=None, identifier="pipe-project", dataset_identifier="pipe-corpus"):
    project = create_project(
        client, owner, name="Pipeline Project", identifier=identifier
    )
    dataset = create_dataset(
        client, owner, project["id"], name="Pipeline Corpus", identifier=dataset_identifier
    )
    text = content if content is not None else "\n".join(_lines()) + "\n"
    response = upload_version(
        client, owner, dataset["id"], filename="corpus.txt", content=text, version="v0.1"
    )
    assert response.status_code == 201, response.text
    return project, dataset, response.json()


def _train_tokenizer(client, owner, project, version, *, identifier="pipe-bpe"):
    response = client.post(
        f"{API}/tokenizers",
        json={
            "project_id": project["id"],
            "name": "Pipeline BPE",
            "identifier": identifier,
            "version": "v0.1",
            "algorithm": "bpe",
            "vocab_size": 320,
            "special_tokens": ["<unk>", "<pad>", "<bos>", "<eos>"],
            "normalizer": "none",
            "pre_tokenizer": "byte_level",
            "decoder": "byte_level",
            "corpus": {"dataset_version_id": version["id"]},
        },
        headers=owner,
    )
    assert response.status_code == 202, response.text
    detail = client.get(f"{API}/tokenizers/{response.json()['id']}", headers=owner)
    assert detail.status_code == 200, detail.text
    tokenizer = detail.json()
    assert tokenizer["status"] == "ready"
    return tokenizer


def _queue(client, owner, dataset_id, version_id, tokenizer_id, config=None):
    payload = {"tokenizer_id": tokenizer_id}
    if config is not None:
        payload["config"] = config
    return client.post(
        f"{API}/datasets/{dataset_id}/versions/{version_id}/pipeline-runs",
        json=payload,
        headers=owner,
    )


def _base_config(**overrides):
    config = {
        "batch_size": 3,
        "seed": 42,
        "train_percent": 70,
        "validation_percent": 20,
        "test_percent": 10,
        "duplicate_policy": "exclude",
        "shuffle": True,
        "shuffle_seed": 42,
        "sequence_length": 64,
        "truncation": "truncate_end",
        "padding": "none",
        "packing": False,
        "document_separator": "none",
    }
    config.update(overrides)
    return config


def _all_sequences(client, owner, dataset_id, version_id, run_id):
    collected = []
    offset = 0
    total = None
    while True:
        response = client.get(
            f"{API}/datasets/{dataset_id}/versions/{version_id}/pipeline-runs/{run_id}/sequences",
            params={"limit": 50, "offset": offset},
            headers=owner,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["checksum_valid"] is True
        if total is None:
            total = payload["total"]
        collected.extend(payload["items"])
        offset += payload["limit"]
        if offset >= (total or 0):
            break
    return collected, total or 0


def _make_second_user(session_factory, email="other-pipeline@gcg.example"):
    with session_factory() as db:
        user = User(
            id=new_id(),
            email=email,
            name="Other Pipeline Owner",
            password_hash=hash_password(OTHER_PASSWORD),
            role="owner",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(user)
        db.commit()
        return user.id


def _login_second_user(client, email="other-pipeline@gcg.example"):
    other = TestClient(client.app)
    response = other.post(
        f"{API}/auth/login", json={"email": email, "password": OTHER_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return other, {"X-CSRF-Token": response.json()["csrf_token"]}


# ---------------------------------------------------------------------------
# Pure engine tests
# ---------------------------------------------------------------------------


def test_normalization_splits_and_shuffle_are_deterministic():
    assert core.normalize_document("  Cafe\u0301   WORLD \n") == "Cafe\u0301 WORLD"
    assert (
        core.normalize_document(
            "  Cafe\u0301   WORLD \n", normalization="nfc", lowercase=True
        )
        == "caf\u00e9 world"
    )
    assert core.is_invalid_document("bad\x00text")
    assert not core.is_invalid_document("clean text")

    assignments = [
        core.assign_split(42, index, 70, 20) for index in range(20)
    ]
    assert assignments == [core.assign_split(42, index, 70, 20) for index in range(20)]
    assert set(assignments) <= {"train", "validation", "test"}
    assert core.assign_split(42, 0, 100, 0) == "train"

    for total in (1, 2, 7, 25):
        a, b = core.shuffle_params(99, total)
        assert (a * 0 + b) % total in range(total)
        mapping = [core.shuffle_ordinal(pos, seed=99, total=total, enabled=True) for pos in range(total)]
        assert sorted(mapping) == list(range(total))
        assert mapping == [
            core.shuffle_ordinal(pos, seed=99, total=total, enabled=True) for pos in range(total)
        ]
    assert core.shuffle_ordinal(3, seed=1, total=10, enabled=False) == 3


def test_sequence_assembler_truncation_padding_specials_and_packing():
    config = {
        "sequence_length": 6,
        "packing": False,
        "truncation": "truncate_end",
        "padding": "max_length",
        "add_bos": True,
        "add_eos": True,
        "document_separator": "none",
    }
    special = {"bos": 1, "eos": 2, "pad": 0, "sep": None}
    assembler = core.SequenceAssembler(config, special)
    assert assembler.add_document(0, "train", [10, 11, 12, 13, 14, 15, 16, 17]) is True
    assert len(assembler.emitted) == 1
    sequence = assembler.emitted[0]
    assert sequence["input_ids"] == [1, 10, 11, 12, 13, 2]
    assert sequence["attention_mask"] == [1, 1, 1, 1, 1, 1]
    assert sequence["token_count"] == 6 and sequence["padded_tokens"] == 0
    assert sequence["truncated"] is True and sequence["document_ids"] == [0]

    assembler2 = core.SequenceAssembler(
        {**config, "truncation": "truncate_start", "padding": "none", "sequence_length": 8}, special
    )
    assembler2.add_document(1, "test", [20, 21, 22, 23, 24, 25, 26, 27, 28, 29])
    seq = assembler2.emitted[0]
    assert seq["input_ids"] == [1, 24, 25, 26, 27, 28, 29, 2]

    skip_assembler = core.SequenceAssembler(
        {**config, "truncation": "skip", "add_bos": False, "add_eos": False}, special
    )
    assert skip_assembler.add_document(2, "train", [1, 2, 3, 4, 5, 6, 7]) is False
    assert skip_assembler.emitted == [] and skip_assembler.last_skip_reason == "overlong"

    fail_assembler = core.SequenceAssembler(
        {**config, "truncation": "fail", "add_bos": False, "add_eos": False}, special
    )
    with pytest.raises(core.PipelineDocumentError) as excinfo:
        fail_assembler.add_document(3, "train", [1, 2, 3, 4, 5, 6, 7])
    assert excinfo.value.code == "pipeline_document_too_long"

    small = core.SequenceAssembler(
        {
            **config,
            "packing": True,
            "sequence_length": 5,
            "add_bos": False,
            "add_eos": False,
            "padding": "none",
        },
        special,
    )
    small.add_document(4, "train", [10, 11])
    assert small.emitted == [] and small.pending is not None
    assert small.add_document(5, "train", [20, 21, 22]) is True
    small.add_document(6, "train", [30])
    assert len(small.emitted) == 1
    assert small.emitted[0]["input_ids"] == [10, 11, 20, 21, 22]
    assert small.emitted[0]["document_ids"] == [4, 5]
    assert small.pending["doc_ids"] == [6]
    small.flush_pending()
    assert len(small.emitted) == 2
    assert small.emitted[1]["input_ids"] == [30]

    packed = core.SequenceAssembler(
        {
            "sequence_length": 8,
            "packing": True,
            "truncation": "truncate_end",
            "padding": "max_length",
            "add_bos": True,
            "add_eos": True,
            "document_separator": "eos",
        },
        {"bos": 1, "eos": 2, "pad": 0, "sep": 2},
    )
    packed.add_document(10, "train", [10, 11])
    packed.add_document(11, "train", [12, 13])
    assert packed.pending is not None
    packed.add_document(12, "validation", [14, 15])
    assert len(packed.emitted) == 1
    assert packed.emitted[0]["split"] == "train"
    assert packed.emitted[0]["input_ids"] == [1, 10, 11, 2, 12, 13, 2, 0]
    assert packed.emitted[0]["attention_mask"] == [1, 1, 1, 1, 1, 1, 1, 0]
    assert packed.emitted[0]["document_ids"] == [10, 11]
    packed.flush_pending()
    assert packed.emitted[1]["split"] == "validation"
    assert packed.emitted[1]["input_ids"] == [1, 14, 15, 2, 0, 0, 0, 0]
    assert packed.emitted[1]["attention_mask"] == [1, 1, 1, 1, 0, 0, 0, 0]


# ---------------------------------------------------------------------------
# API + worker integration
# ---------------------------------------------------------------------------


def test_pipeline_completes_streaming_with_real_tokens_and_reproducible_artifact(client, owner):
    project, dataset, version = _setup(client, owner)
    tokenizer = _train_tokenizer(client, owner, project, version)
    config = _base_config()

    response = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert response.status_code == 202, response.text
    queued = response.json()
    assert queued["status"] == "queued"

    detail = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{queued['id']}",
        headers=owner,
    )
    assert detail.status_code == 200, detail.text
    run = detail.json()
    assert run["status"] == "completed"
    assert run["progress_percent"] == 100.0
    assert run["selected_documents"] == 10
    assert run["processed_documents"] == 10
    assert run["failed_documents"] == 0
    assert run["remaining_documents"] == 0
    assert run["cursor"] == 10
    assert run["processed_batches"] == 4
    assert run["total_batches"] == 4
    assert run["sequence_count"] == 10
    assert run["total_tokens"] and run["total_tokens"] > 0
    assert run["total_padded_tokens"] == 0
    assert sum(run["split_stats"][s]["documents"] for s in ("train", "validation", "test")) == 10
    split_doc_counts = {s: run["split_stats"][s]["documents"] for s in run["split_stats"]}
    expected_split_counts = {"train": 0, "validation": 0, "test": 0}
    for index in range(10):
        expected_split_counts[core.assign_split(42, index, 70, 20)] += 1
    assert split_doc_counts == expected_split_counts
    assert run["processing_config"]["config"]["batch_size"] == 3
    assert run["processing_config"]["dataset"]["source_sha256"] == version["sha256"]
    assert run["processing_config"]["tokenizer"]["artifact_sha256"] == tokenizer["artifact_sha256"]
    assert run["result_metadata"]["format"] == "genesis.dataset.v1.jsonl"
    artifact = run["artifact"]
    assert artifact["format"] == "genesis.dataset.v1.jsonl"
    assert artifact["filename"] == "pipe-corpus-v0.1-pipeline-001.jsonl"
    assert len(artifact["sha256"]) == 64
    assert artifact["size_bytes"] > 0

    sequences, total = _all_sequences(client, owner, dataset["id"], version["id"], queued["id"])
    assert total == 10 and len(sequences) == 10
    assert [seq["sequence_index"] for seq in sequences] == list(range(10))
    assert sorted(doc_id for seq in sequences for doc_id in seq["document_ids"]) == list(range(10))
    assert sum(seq["token_count"] for seq in sequences) == run["total_tokens"]
    for seq in sequences:
        assert seq["token_count"] == len(seq["input_ids"]) == sum(seq["attention_mask"])
        assert seq["padded_tokens"] == 0
        assert all(0 <= token_id < (tokenizer["actual_vocab_size"] or tokenizer["vocab_size"]) for token_id in seq["input_ids"])
        assert seq["split"] == core.assign_split(42, seq["document_ids"][0], 70, 20)

    # Check real token IDs against the actual tokenizer artifact, not estimates.
    detail_tok = client.get(f"{API}/tokenizers/{tokenizer['id']}", headers=owner).json()
    exported = client.get(f"{API}/tokenizers/{tokenizer['id']}/export", headers=owner)
    encoder = get_adapter("bpe").open_batch_encoder(exported.content)
    assert detail_tok["artifact_sha256"] == tokenizer["artifact_sha256"]
    expected_ids = encoder.encode_batch_ids([_lines()[0]])[0]
    first_doc_seq = next(seq for seq in sequences if seq["document_ids"] == [0])
    assert first_doc_seq["input_ids"] == expected_ids

    # Original dataset version is not modified.
    dataset_after = client.get(f"{API}/datasets/{dataset['id']}", headers=owner).json()
    version_after = dataset_after["versions"][0]
    assert version_after["sha256"] == version["sha256"]
    assert version_after["record_count"] == version["record_count"]
    assert version_after["split"] is None
    records = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/records",
        params={"limit": 100},
        headers=owner,
    ).json()
    assert records["total"] == 10
    assert all(item["split"] is None for item in records["items"])

    jobs = client.get(f"{API}/jobs?kind=dataset.pipeline", headers=owner).json()
    assert jobs["total"] == 1
    assert jobs["items"][0]["state"] == "completed"
    assert jobs["items"][0]["result"]["artifact_sha256"] == artifact["sha256"]
    audit = client.get(f"{API}/audit?resource_type=dataset_version", headers=owner).json()
    actions = [item["action"] for item in audit["items"]]
    assert "dataset.pipeline_queued" in actions and "dataset.pipeline_completed" in actions

    # Same dataset version + tokenizer + config produces the same artifact bytes.
    second = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert second.status_code == 202, second.text
    second_run = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{second.json()['id']}",
        headers=owner,
    ).json()
    assert second_run["status"] == "completed"
    assert second_run["run_number"] == 2
    assert second_run["artifact"]["sha256"] == artifact["sha256"]
    assert second_run["artifact"]["id"] == artifact["id"]
    store = ArtifactStore(get_settings().artifact_root)
    artifact_path = store.path_for(
        store.storage_key(artifact["sha256"])
    )
    on_disk = artifact_path.read_bytes()
    assert hashlib.sha256(on_disk).hexdigest() == artifact["sha256"]
    assert len(on_disk) == artifact["size_bytes"]
    assert [json.loads(line) for line in on_disk.decode().splitlines()] == sequences


def test_duplicate_policies_and_original_records_stay_unchanged(client, owner):
    content = "\n".join(_lines(4) + [_lines(4)[1], _lines(4)[1]]) + "\n"
    project, dataset, version = _setup(client, owner, content=content)
    assert version["record_count"] == 6
    assert version["duplicate_count"] == 2
    tokenizer = _train_tokenizer(client, owner, project, version)

    # fail policy is rejected at queue time before any work starts.
    failed = _queue(
        client,
        owner,
        dataset["id"],
        version["id"],
        tokenizer["id"],
        _base_config(duplicate_policy="fail", sequence_length=128),
    )
    assert failed.status_code == 422
    assert failed.json()["error"]["code"] == "validation_error"

    excluded = _queue(
        client,
        owner,
        dataset["id"],
        version["id"],
        tokenizer["id"],
        _base_config(duplicate_policy="exclude", sequence_length=128),
    )
    assert excluded.status_code == 202, excluded.text
    excluded_run = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{excluded.json()['id']}",
        headers=owner,
    ).json()
    assert excluded_run["status"] == "completed"
    assert excluded_run["selected_documents"] == 4
    assert excluded_run["skipped_duplicate_documents"] == 2
    assert excluded_run["processed_documents"] == 4
    seqs, _ = _all_sequences(client, owner, dataset["id"], version["id"], excluded_run["id"])
    assert sorted(seq["document_ids"][0] for seq in seqs) == [0, 1, 2, 3]

    included = _queue(
        client,
        owner,
        dataset["id"],
        version["id"],
        tokenizer["id"],
        _base_config(duplicate_policy="include", sequence_length=128),
    )
    assert included.status_code == 202, included.text
    included_run = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{included.json()['id']}",
        headers=owner,
    ).json()
    assert included_run["status"] == "completed"
    assert included_run["selected_documents"] == 6
    assert included_run["processed_documents"] == 6
    assert included_run["skipped_duplicate_documents"] == 2
    seqs2, _ = _all_sequences(client, owner, dataset["id"], version["id"], included_run["id"])
    assert sorted(seq["document_ids"][0] for seq in seqs2) == [0, 1, 2, 3, 4, 5]

    records = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/records",
        params={"limit": 100},
        headers=owner,
    ).json()
    assert records["total"] == 6
    assert [item["is_duplicate"] for item in records["items"]] == [False, False, False, False, True, True]
    assert all(item["split"] is None for item in records["items"])


def test_packing_padding_special_tokens_and_split_boundaries(client, owner):
    project, dataset, version = _setup(client, owner)
    tokenizer = _train_tokenizer(client, owner, project, version)
    config = _base_config(
        batch_size=2,
        sequence_length=16,
        packing=True,
        document_separator="eos",
        truncation="truncate_end",
        padding="max_length",
        add_bos=True,
        add_eos=True,
        bos_token="<bos>",
        eos_token="<eos>",
        pad_token="<pad>",
        shuffle=False,
    )
    response = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert response.status_code == 202, response.text
    run = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{response.json()['id']}",
        headers=owner,
    ).json()
    assert run["status"] == "completed", run
    assert run["total_tokens"] > 0
    assert run["total_padded_tokens"] > 0
    sequences, total = _all_sequences(client, owner, dataset["id"], version["id"], run["id"])
    assert total == run["sequence_count"] == len(sequences)
    covered_documents = sorted(
        doc_id for seq in sequences for doc_id in seq["document_ids"]
    )
    assert covered_documents == list(range(10))

    exported = client.get(f"{API}/tokenizers/{tokenizer['id']}/export", headers=owner)
    encoder = get_adapter("bpe").open_batch_encoder(exported.content)
    ids = {
        name: encoder.token_to_id(name)
        for name in ("<unk>", "<pad>", "<bos>", "<eos>")
    }
    assert all(value is not None for value in ids.values())
    for sequence in sequences:
        assert len(sequence["input_ids"]) == 16
        assert len(sequence["attention_mask"]) == 16
        assert sum(sequence["attention_mask"]) == sequence["token_count"]
        assert sequence["padded_tokens"] == 16 - sequence["token_count"]
        assert sequence["input_ids"][0] == ids["<bos>"]
        assert sequence["input_ids"][sequence["token_count"] - 1] == ids["<eos>"]
        if sequence["padded_tokens"] > 0:
            assert sequence["input_ids"][-1] == ids["<pad>"]
        else:
            assert sequence["input_ids"][-1] == ids["<eos>"]
        for token_id, mask in zip(sequence["input_ids"], sequence["attention_mask"]):
            if mask == 0:
                assert token_id == ids["<pad>"]
        if len(sequence["document_ids"]) > 1:
            assert all(
                core.assign_split(42, doc_id, 70, 20) == sequence["split"]
                for doc_id in sequence["document_ids"]
            )
        # Document count never decreases while packing; every doc appears once.
        assert all(doc_id in range(10) for doc_id in sequence["document_ids"])


def test_empty_invalid_policy_and_truncation_skip_handling(client, owner, session_factory):
    project, dataset, version = _setup(client, owner)
    tokenizer = _train_tokenizer(client, owner, project, version)
    with session_factory() as db:
        db.add(
            DatasetRecord(
                version_id=version["id"],
                record_index=100,
                line_no=101,
                text="   ",
                char_count=3,
                content_hash="a" * 64,
                is_duplicate=False,
            )
        )
        db.add(
            DatasetRecord(
                version_id=version["id"],
                record_index=101,
                line_no=102,
                text="bad\x00text",
                char_count=8,
                content_hash="b" * 64,
                is_duplicate=False,
            )
        )
        db.commit()

    response = _queue(
        client,
        owner,
        dataset["id"],
        version["id"],
        tokenizer["id"],
        _base_config(
            sequence_length=8,
            truncation="skip",
            empty_policy="skip",
            invalid_policy="skip",
            batch_size=4,
        ),
    )
    assert response.status_code == 202, response.text
    run = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{response.json()['id']}",
        headers=owner,
    ).json()
    assert run["status"] == "completed", run
    assert run["selected_documents"] == 12
    assert run["failed_documents"] == 12  # empty + invalid + 10 overlong skipped
    outcomes = run["result_metadata"]["outcomes"]
    assert outcomes["empty_documents"] == 1
    assert outcomes["invalid_documents"] == 1
    assert outcomes["overlong_skipped"] == 10
    assert run["result_metadata"]["counts"]["remaining_documents"] == 0
    # With every document skipped, the completed artifact is empty but valid.
    assert run["sequence_count"] == 0
    assert run["artifact"]["size_bytes"] == 0
    sequences, total = _all_sequences(client, owner, dataset["id"], version["id"], run["id"])
    assert total == 0 and sequences == []

    fail_empty = _queue(
        client,
        owner,
        dataset["id"],
        version["id"],
        tokenizer["id"],
        _base_config(
            sequence_length=128,
            batch_size=4,
            empty_policy="fail",
            duplicate_policy="exclude",
        ),
    )
    assert fail_empty.status_code == 202, fail_empty.text
    failed_run = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{fail_empty.json()['id']}",
        headers=owner,
    ).json()
    assert failed_run["status"] == "failed"
    assert failed_run["error_code"] == "pipeline_empty_document"
    assert failed_run["artifact"] is None


def test_cancel_lease_recovery_resume_without_duplicates_and_single_claim(
    client, owner, session_factory, monkeypatch
):
    project, dataset, version = _setup(client, owner)
    tokenizer = _train_tokenizer(client, owner, project, version)
    config = _base_config(batch_size=2, sequence_length=64)

    # Reference run completes normally.
    ref_response = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert ref_response.status_code == 202
    ref_run = client.get(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs/{ref_response.json()['id']}",
        headers=owner,
    ).json()
    assert ref_run["status"] == "completed"
    expected_sha = ref_run["artifact"]["sha256"]

    settings = get_settings()
    monkeypatch.setattr(settings, "pipeline_inline_execution", False)
    queued_response = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert queued_response.status_code == 202, queued_response.text
    run_id = queued_response.json()["id"]
    path = f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs"

    # Duplicate active configuration is rejected while queued.
    duplicate = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "dataset_pipeline_exists"

    # Two workers cannot claim the same run.
    with session_factory() as db1, session_factory() as db2:
        first_claim = claim_run(db1, run_id, worker_id="worker-a")
        assert first_claim is not None and first_claim.lease_owner == "worker-a"
        second_claim = claim_run(db2, run_id, worker_id="worker-b")
        assert second_claim is None

    # Worker A processes one batch and leaves the run running with its lease.
    with session_factory() as db:
        run_row = db.get(DatasetPipelineRun, run_id)
        outcome = process_claimed_run(db, run_row, worker_id="worker-a", max_batches=1)
        assert outcome == "paused"
        db.refresh(run_row)
        assert run_row.status == "running"
        assert run_row.cursor_position == 2
        assert run_row.processed_batches == 1
        assert run_row.lease_owner == "worker-a"
        run_row.lease_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()

    # Listing reconciles the expired lease to interrupted.
    listed = client.get(path, headers=owner)
    assert listed.status_code == 200, listed.text
    interrupted = next(item for item in listed.json()["items"] if item["id"] == run_id)
    assert interrupted["status"] == "interrupted"
    assert interrupted["can_resume"] is True
    assert interrupted["error_code"] == "pipeline_lease_expired"
    with session_factory() as db:
        job = db.get(Job, interrupted["job_id"])
        assert job.state == "interrupted"

    # The durable worker recovers the interrupted run from its saved cursor.
    assert run_worker_once(session_factory=session_factory, worker_id="worker-c") == run_id
    final = client.get(f"{path}/{run_id}", headers=owner).json()
    assert final["status"] == "completed"
    assert final["processed_documents"] == 10
    assert final["failed_documents"] == 0
    assert final["sequence_count"] == 10
    assert final["artifact"]["sha256"] == expected_sha
    sequences, _ = _all_sequences(client, owner, dataset["id"], version["id"], run_id)
    assert sorted(seq["document_ids"][0] for seq in sequences) == list(range(10))
    assert sorted(seq["sequence_index"] for seq in sequences) == list(range(10))
    assert final["resumed_count"] >= 1 and final["attempt_count"] >= 2


def test_pipeline_validation_ownership_archived_and_artifact_integrity(
    client, owner, session_factory
):
    project, dataset, version = _setup(client, owner)
    tokenizer = _train_tokenizer(client, owner, project, version)
    path = f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs"

    invalid_configs = [
        {"train_percent": 80, "validation_percent": 20, "test_percent": 10},
        {"add_bos": True},
        {"padding": "max_length"},
        {"unexpected": 1},
        {"add_bos": True, "add_eos": True, "bos_token": "<bos>", "eos_token": "<eos>", "sequence_length": 2},
    ]
    for bad in invalid_configs:
        response = client.post(
            path, json={"tokenizer_id": tokenizer["id"], "config": {**_base_config(), **bad}}, headers=owner
        )
        assert response.status_code == 422, (bad, response.text)
        assert response.json()["error"]["code"] == "validation_error"

    missing_token = client.post(
        path,
        json={
            "tokenizer_id": tokenizer["id"],
            "config": {**_base_config(), "add_bos": True, "bos_token": "<not-in-vocab>"},
        },
        headers=owner,
    )
    assert missing_token.status_code == 422
    assert missing_token.json()["error"]["code"] == "pipeline_token_not_found"

    # A tokenizer from another project cannot process this dataset.
    other_project, other_dataset, other_version = _setup(
        client, owner, identifier="pipe-project-two", dataset_identifier="pipe-corpus-two"
    )
    other_tokenizer = _train_tokenizer(
        client, owner, other_project, other_version, identifier="pipe-bpe-two"
    )
    mismatch = _queue(
        client, owner, dataset["id"], version["id"], other_tokenizer["id"], _base_config()
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "tokenizer_project_mismatch"

    # Archived datasets reject new runs and resume attempts.
    queued = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], _base_config())
    assert queued.status_code == 202, queued.text
    run_id = queued.json()["id"]
    archived = client.patch(
        f"{API}/datasets/{dataset['id']}", json={"status": "archived"}, headers=owner
    )
    assert archived.status_code == 200, archived.text
    blocked = _queue(
        client,
        owner,
        dataset["id"],
        version["id"],
        tokenizer["id"],
        _base_config(sequence_length=96),
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "dataset_archived"
    restored = client.patch(
        f"{API}/datasets/{dataset['id']}", json={"status": "active"}, headers=owner
    )
    assert restored.status_code == 200

    run = client.get(f"{path}/{run_id}", headers=owner).json()
    assert run["status"] == "completed"
    artifact = run["artifact"]
    store = ArtifactStore(get_settings().artifact_root)
    assert not store.staging_dir(run_id).exists()
    artifact_key = store.storage_key(artifact["sha256"])
    artifact_path = store.path_for(artifact_key)
    original = artifact_path.read_bytes()

    # Path traversal values are rejected before any filesystem access.
    with pytest.raises(ValueError):
        store.staging_dir("../escape")
    with pytest.raises(ValueError):
        store.staging_dir("..\\..\\escape")
    with pytest.raises(ValueError):
        store.path_for("sha256/zz/../../etc/passwd")

    # Corrupted artifact bytes are detected before any sequence is returned.
    artifact_path.write_bytes(original + b"tampered\n")
    corrupt = client.get(f"{path}/{run_id}/sequences", headers=owner)
    assert corrupt.status_code == 409
    assert corrupt.json()["error"]["code"] == "dataset_pipeline_artifact_corrupted"
    artifact_path.unlink()
    missing = client.get(f"{path}/{run_id}/sequences", headers=owner)
    assert missing.status_code == 409
    assert missing.json()["error"]["code"] == "dataset_pipeline_artifact_corrupted"
    artifact_path.write_bytes(original)
    valid = client.get(f"{path}/{run_id}/sequences", headers=owner)
    assert valid.status_code == 200, valid.text

    # Tokenizer in use by a pipeline run cannot be deleted.
    blocked_delete = client.delete(
        f"{API}/tokenizers/{tokenizer['id']}?confirm=true", headers=owner
    )
    assert blocked_delete.status_code == 409
    assert blocked_delete.json()["error"]["code"] == "tokenizer_in_use"

    # Anonymous requests and missing CSRF tokens are rejected.
    anonymous = TestClient(client.app)
    assert anonymous.get(path).status_code == 401
    no_csrf = client.post(f"{path}/{run_id}/cancel")
    assert no_csrf.status_code == 403

    # Another workspace owner cannot read or mutate this dataset's pipeline.
    _make_second_user(session_factory)
    other_client, other_headers = _login_second_user(client)
    assert other_client.get(path, headers=other_headers).status_code == 404
    assert other_client.get(f"{path}/{run_id}", headers=other_headers).status_code == 404
    assert (
        other_client.post(
            f"{path}/{run_id}/cancel", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        other_client.post(
            f"{path}/{run_id}/resume", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        other_client.get(
            f"{path}/{run_id}/sequences", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        other_client.post(
            path,
            json={"tokenizer_id": other_tokenizer["id"], "config": _base_config()},
            headers=other_headers,
        ).status_code
        == 404
    )

    # Deleting the dataset removes its pipeline run, artifact row, file, and staging.
    deleted = client.delete(f"{API}/datasets/{dataset['id']}", headers=owner)
    assert deleted.status_code == 204, deleted.text
    assert not artifact_path.exists()
    with session_factory() as db:
        assert db.get(Artifact, artifact["id"]) is None
        assert db.get(DatasetPipelineRun, run_id) is None
    # The unrelated dataset and tokenizer remain intact.
    assert client.get(f"{API}/datasets/{other_dataset['id']}", headers=owner).status_code == 200
    assert client.get(f"{API}/tokenizers/{other_tokenizer['id']}", headers=owner).status_code == 200


def test_queued_cancel_then_resume_completes(
    client, owner, session_factory, monkeypatch
):
    project, dataset, version = _setup(client, owner)
    tokenizer = _train_tokenizer(client, owner, project, version)
    monkeypatch.setattr(get_settings(), "pipeline_inline_execution", False)
    path = f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs"
    queued = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], _base_config())
    assert queued.status_code == 202
    run_id = queued.json()["id"]

    cancelled = client.post(f"{path}/{run_id}/cancel", headers=owner)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["can_resume"] is True
    not_cancellable = client.post(f"{path}/{run_id}/cancel", headers=owner)
    assert not_cancellable.status_code == 409
    not_complete = client.get(f"{path}/{run_id}/sequences", headers=owner)
    assert not_complete.status_code == 409
    assert not_complete.json()["error"]["code"] == "dataset_pipeline_not_complete"
    not_resumable = client.post(
        f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs",
        json={"tokenizer_id": tokenizer["id"], "config": _base_config()},
        headers=owner,
    )
    # A cancelled run does not block the same configuration.
    assert not_resumable.status_code == 202, not_resumable.text
    other_id = not_resumable.json()["id"]
    assert client.post(f"{path}/{other_id}/cancel", headers=owner).status_code == 200

    resumed = client.post(f"{path}/{run_id}/resume", headers=owner)
    assert resumed.status_code == 202, resumed.text
    assert resumed.json()["status"] == "queued"
    assert run_worker_once(session_factory=session_factory, worker_id="cancel-test") == run_id
    final = client.get(f"{path}/{run_id}", headers=owner).json()
    assert final["status"] == "completed"
    assert final["artifact"] is not None
    sequences, total = _all_sequences(client, owner, dataset["id"], version["id"], run_id)
    assert total == 10 and len(sequences) == 10


def test_packing_pending_state_survives_cancel_and_resume(
    client, owner, session_factory, monkeypatch
):
    project, dataset, version = _setup(client, owner)
    tokenizer = _train_tokenizer(client, owner, project, version)
    config = _base_config(
        batch_size=2,
        sequence_length=64,
        packing=True,
        document_separator="eos",
        add_bos=True,
        add_eos=True,
        bos_token="<bos>",
        eos_token="<eos>",
        pad_token="<pad>",
    )
    path = f"{API}/datasets/{dataset['id']}/versions/{version['id']}/pipeline-runs"

    reference = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert reference.status_code == 202, reference.text
    ref_run = client.get(f"{path}/{reference.json()['id']}", headers=owner).json()
    assert ref_run["status"] == "completed"
    ref_sequences, _ = _all_sequences(
        client, owner, dataset["id"], version["id"], ref_run["id"]
    )
    assert any(len(seq["document_ids"]) > 1 for seq in ref_sequences)

    monkeypatch.setattr(get_settings(), "pipeline_inline_execution", False)
    queued = _queue(client, owner, dataset["id"], version["id"], tokenizer["id"], config)
    assert queued.status_code == 202, queued.text
    run_id = queued.json()["id"]

    with session_factory() as db:
        claimed = claim_run(db, run_id, worker_id="packing-worker")
        assert claimed is not None
        assert process_claimed_run(db, claimed, worker_id="packing-worker", max_batches=1) == "paused"
        db.refresh(claimed)
        assert claimed.cursor_state and claimed.cursor_state.get("pending") is not None
        assert claimed.cursor_position == 2

    cancel = client.post(f"{path}/{run_id}/cancel", headers=owner)
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["status"] == "cancelling"

    # The running worker observes the request at the batch boundary and cancels safely.
    with session_factory() as db:
        run_row = db.get(DatasetPipelineRun, run_id)
        assert process_claimed_run(db, run_row, worker_id="packing-worker") == "cancelled"
    cancelled = client.get(f"{path}/{run_id}", headers=owner).json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["cursor"] == 2
    assert ArtifactStore(get_settings().artifact_root).staging_dir(run_id).is_dir()
    with session_factory() as db:
        assert db.get(Job, cancelled["job_id"]).state == "cancelled"

    resumed = client.post(f"{path}/{run_id}/resume", headers=owner)
    assert resumed.status_code == 202, resumed.text
    assert resumed.json()["status"] == "queued"
    assert run_worker_once(session_factory=session_factory, worker_id="packing-worker") == run_id
    final = client.get(f"{path}/{run_id}", headers=owner).json()
    assert final["status"] == "completed"
    assert final["artifact"]["sha256"] == ref_run["artifact"]["sha256"]
    sequences, _ = _all_sequences(client, owner, dataset["id"], version["id"], run_id)
    assert sequences == ref_sequences
    assert not ArtifactStore(get_settings().artifact_root).staging_dir(run_id).exists()
