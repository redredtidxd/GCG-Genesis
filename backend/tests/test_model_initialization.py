"""M1 Model Initialization tests: registry, real torch models, counts, provenance."""

from __future__ import annotations

import sys

import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.engine.presets import (
    UNEXUS_V01_EQUIVALENT_ASSUMPTIONS,
    unexus_v01_equivalent_config,
)
from app.engine.registry import (
    ArchitectureError,
    ArchitectureRegistry,
    ArchitectureSpec,
    UnsupportedArchitectureError,
    create_registry,
    default_registry,
)
from app.models.model_initialization import ModelInitialization
from app.schemas.model import ModelConfig
from app.services.initialization_service import initialize_version
from app.services.model_params import estimate_parameters


def tiny_config(**overrides) -> dict:
    payload = {
        "architecture": "decoder_only_transformer",
        "hidden_size": 32,
        "num_layers": 2,
        "attention_heads": 4,
        "num_kv_heads": None,
        "feed_forward_size": 48,
        "context_length": 64,
        "vocab_size": 128,
        "positional_encoding": "rope",
        "norm": "rmsnorm",
        "activation": "swiglu",
        "tie_embeddings": True,
        "bias": False,
        "dropout": 0.0,
        "tokenizer": {"kind": "bpe", "vocab_size": 128},
    }
    payload.update(overrides)
    return payload


def test_registry_exposes_core_architecture_and_families_without_torch():
    keys = default_registry.keys()
    assert "decoder_only_transformer" in keys
    spec = default_registry.get("decoder_only_transformer")
    assert set(spec.families) == {"U", "D", "N", "custom"}
    assert spec.builder == "app.engine.architectures.decoder_transformer:DecoderTransformer"
    catalog = {family["key"]: family for family in default_registry.family_catalog()}
    assert {"U", "D", "N", "custom"} <= set(catalog)
    assert "decoder_only_transformer" in catalog["U"]["architectures"]
    assert "decoder_only_transformer" in catalog["D"]["architectures"]
    assert "decoder_only_transformer" in catalog["N"]["architectures"]

    # API isolation: importing API and runnable modules must not load torch or CUDA.
    import subprocess

    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import app.main, app.api.routes.models, app.api.routes.compute, "
            "app.engine.registry; "
            "print('torch' in sys.modules or any(m == 'torch' or m.startswith('torch.') for m in sys.modules))",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "False", probe.stderr


def test_registry_supports_registering_another_family_architecture_without_duplicates():
    registry = create_registry(include_builtins=False)
    spec = ArchitectureSpec(
        key="future_hybrid_encoder",
        display_name="Future hybrid",
        description="Test extension.",
        builder="some.module:Builder",
        families=("N",),
        family_notes={"N": "Orchestration model."},
    )
    registry.register(spec)
    assert registry.keys() == ["future_hybrid_encoder"]
    assert registry.get("future_hybrid_encoder").supports_family("N")
    assert not registry.get("future_hybrid_encoder").supports_family("U")
    with pytest.raises(ArchitectureError):
        registry.register(spec)
    with pytest.raises(ArchitectureError):
        ArchitectureRegistry().register(
            ArchitectureSpec(
                key="bad_family",
                display_name="x",
                description="x",
                builder="a:b",
                families=("Z",),
            )
        )
    with pytest.raises(UnsupportedArchitectureError):
        registry.get("not_registered")


def test_registry_rejects_unknown_architecture_and_contract_violations():
    config = ModelConfig.model_validate(tiny_config(architecture="decoder_only_transformer"))
    errors = default_registry.validate_contract(config)
    assert errors == []

    bad_contract = create_registry(include_builtins=False)
    bad_contract.register(
        ArchitectureSpec(
            key="decoder_only_transformer",
            display_name="replacement",
            description="replacement",
            builder="app.engine.architectures.decoder_transformer:DecoderTransformer",
            families=("U",),
        )
    )  # sanity: a fresh registry can be customized
    assert bad_contract.get("decoder_only_transformer").supports_family("U")

    with pytest.raises(UnsupportedArchitectureError):
        default_registry.get("encoder_only_transformer")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"hidden_size": 30, "attention_heads": 4}, "attention_heads must divide hidden_size"),
        ({"hidden_size": 32, "attention_heads": 8, "num_kv_heads": 3}, "num_kv_heads must divide"),
        ({"num_kv_heads": 8}, "must divide attention_heads evenly and cannot exceed"),
        ({"vocab_size": 64, "tokenizer": {"kind": "bpe", "vocab_size": 128}}, "cannot exceed"),
        ({"num_layers": 0}, "greater than or equal to 1"),
        ({"context_length": 0}, "greater than or equal to 1"),
        ({"feed_forward_size": 4}, "greater than or equal to 8"),
        ({"architecture": "encoder_only_transformer"}, "Input should be"),
    ],
)
def test_schema_rejects_invalid_configurations(overrides, message):
    from pydantic import ValidationError

    with pytest.raises(ValidationError) as exc_info:
        ModelConfig.model_validate(tiny_config(**overrides))
    assert message in str(exc_info.value)


def test_contract_rejects_odd_rope_head_dimension():
    config = ModelConfig.model_validate(
        tiny_config(hidden_size=12, attention_heads=4, num_kv_heads=None)
    )
    errors = default_registry.validate_contract(config)
    assert any("even attention head dimension" in error for error in errors)

    learned = ModelConfig.model_validate(
        tiny_config(
            hidden_size=12,
            attention_heads=4,
            num_kv_heads=None,
            positional_encoding="learned",
        )
    )
    assert default_registry.validate_contract(learned) == []


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"tie_embeddings": False},
        {"positional_encoding": "learned"},
        {"norm": "layernorm"},
        {"activation": "gelu"},
        {"bias": True},
        {"num_kv_heads": 2, "bias": True, "norm": "layernorm"},
        {"tie_embeddings": False, "activation": "gelu", "bias": True},
    ],
)
def test_actual_parameter_counts_match_estimates_across_architecture_variants(overrides):
    from app.engine.initialization import initialize_model

    config = ModelConfig.model_validate(tiny_config(**overrides))
    estimate = estimate_parameters(config)
    result = initialize_model(config, seed=7)
    assert result.estimated_param_count == estimate.total
    assert result.actual_param_count == estimate.total
    assert result.param_breakdown == estimate.model_dump()
    assert sum(p.numel() for p in result.model.parameters()) == estimate.total


def test_unexus_v01_equivalent_config_counts_and_preset_notes():
    config = unexus_v01_equivalent_config()
    assert config.hidden_size == 512
    assert config.num_layers == 8
    assert config.attention_heads == 8
    assert config.num_kv_heads is None
    assert config.vocab_size == 16000
    assert config.context_length == 2048
    assert config.positional_encoding == "rope"
    assert config.norm == "rmsnorm"
    assert config.activation == "swiglu"
    estimate = estimate_parameters(config)
    assert estimate.total == 33_890_816
    assert round(estimate.total / 1_000_000, 2) == 33.89
    breakdown = estimate.model_dump()
    assert breakdown == {
        "embedding": 8_192_000,
        "attention": 8_388_608,
        "feed_forward": 17_301_504,
        "norm": 8_704,
        "output_head": 0,
        "total": 33_890_816,
    }
    assert any("not present" in note for note in UNEXUS_V01_EQUIVALENT_ASSUMPTIONS)


def test_unexus_v01_equivalent_real_model_actual_matches_estimate():
    from app.engine.initialization import initialize_model

    config = unexus_v01_equivalent_config()
    estimate = estimate_parameters(config)
    result = initialize_model(config, seed=42, device="cpu", dtype="float32")
    assert result.actual_param_count == estimate.total == 33_890_816
    assert result.param_breakdown == estimate.model_dump()
    assert result.architecture_metadata["model_config"]["feed_forward_size"] == 1408
    assert result.provenance["seed"] == 42
    assert result.provenance["weights_persisted"] is False
    assert "assumptions" in result.provenance
    # The model is real: a tiny forward pass returns logits of the configured vocab.
    import torch

    result.model.eval()
    with torch.no_grad():
        logits = result.model(torch.tensor([[1, 2, 3]]))
    assert tuple(logits.shape) == (1, 3, 16000)


def test_initialization_is_reproducible_with_seed_and_does_not_leak_rng_state():
    import torch

    from app.engine.initialization import initialize_model

    config = ModelConfig.model_validate(tiny_config())
    baseline = initialize_model(config, seed=123)
    repeated = initialize_model(config, seed=123)
    different = initialize_model(config, seed=124)
    for (name, first), (_, second) in zip(
        baseline.model.named_parameters(), repeated.model.named_parameters()
    ):
        assert name
        assert torch.equal(first, second)
    assert any(
        not torch.equal(a, b)
        for a, b in zip(
            baseline.model.parameters(), different.model.parameters()
        )
    )

    # forked RNG scope does not advance the caller's torch RNG sequence
    torch.manual_seed(999)
    expected_next = torch.rand(1).item()
    torch.manual_seed(999)
    initialize_model(config, seed=5)
    assert torch.rand(1).item() == expected_next


def test_initialization_rejects_invalid_seed_device_dtype_and_unknown_architecture():
    from app.engine.initialization import InitializationError, initialize_model

    config = ModelConfig.model_validate(tiny_config())
    with pytest.raises(InitializationError, match="Invalid model configuration"):
        initialize_model(tiny_config(architecture="encoder_only_transformer"), seed=1)
    with pytest.raises(InitializationError, match="seed"):
        initialize_model(config, seed=-1)
    with pytest.raises(InitializationError, match="Unsupported dtype"):
        initialize_model(config, seed=1, dtype="int8")
    with pytest.raises(InitializationError, match="Unsupported device"):
        initialize_model(config, seed=1, device="mps")
    with pytest.raises(InitializationError, match="CUDA"):
        initialize_model(config, seed=1, device="cuda")


def test_forward_validates_sequence_length_and_shape():
    import torch

    from app.engine.initialization import initialize_model

    config = ModelConfig.model_validate(tiny_config(context_length=16))
    model = initialize_model(config, seed=1).model.eval()
    with torch.no_grad():
        with pytest.raises(ValueError, match="context_length"):
            model(torch.ones((1, 17), dtype=torch.long))
        with pytest.raises(ValueError, match="shape"):
            model(torch.ones((3,), dtype=torch.long))
        with pytest.raises(ValueError, match="integer"):
            model(torch.ones((1, 3), dtype=torch.float32))
        output = model(torch.tensor([[1, 2, 3, 4]], dtype=torch.long))
        assert output.shape == (1, 4, config.vocab_size)
        assert torch.isfinite(output).all()


def test_learned_position_forward_and_gqa_forward():
    import torch

    from app.engine.initialization import initialize_model

    for overrides in (
        {"positional_encoding": "learned"},
        {"num_kv_heads": 2},
        {"activation": "gelu", "norm": "layernorm", "bias": True},
    ):
        config = ModelConfig.model_validate(tiny_config(**overrides))
        model = initialize_model(config, seed=3).model.eval()
        with torch.no_grad():
            output = model(torch.tensor([[0, 1, 2, 3, 4]]))
        assert output.shape == (1, 5, config.vocab_size)


def test_initialization_service_persists_provenance_and_isolates_owners(
    client, owner, project_payload, session_factory
):
    project = client.post("/api/v1/projects", json=project_payload(), headers=owner).json()
    from tests.helpers import make_model_config
    model = client.post(
        "/api/v1/models",
        json={
            "project_id": project["id"],
            "name": "Tiny Test Model",
            "identifier": "tiny-test-model",
            "series": "U",
            "description": "Initialization provenance test.",
        },
        headers=owner,
    )
    assert model.status_code == 201, model.text
    model_id = model.json()["id"]
    version = client.post(
        f"/api/v1/models/{model_id}/versions",
        json={"version": "v0.1", "config": make_model_config()},
        headers=owner,
    )
    assert version.status_code == 201, version.text
    version_id = version.json()["id"]

    empty = client.get(
        f"/api/v1/models/{model_id}/versions/{version_id}/initializations"
    )
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0}

    with session_factory() as db:
        from app.models.model import RegisteredModel
        from app.models.project import Project

        model_row = db.scalar(select(RegisteredModel).where(RegisteredModel.id == model_id))
        assert model_row is not None
        result = initialize_version(
            db,
            model_row.owner_id,
            version_id,
            seed=11,
            device="cpu",
            dtype="float32",
        )
    assert result.actual_param_count == result.estimated_param_count
    assert result.weights_persisted is False
    assert result.registry_key == "decoder_only_transformer"
    assert result.provenance["seed"] == 11
    assert result.architecture_metadata["config_hash"] == result.config_hash

    listed = client.get(
        f"/api/v1/models/{model_id}/versions/{version_id}/initializations",
        headers=owner,
    )
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert payload["total"] == 1
    item = payload["items"][0]
    assert item["id"] == result.id
    assert item["actual_param_count"] == item["estimated_param_count"]
    assert item["weights_persisted"] is False

    with session_factory() as db:
        from app.models.audit import AuditEvent

        row = db.scalar(select(ModelInitialization))
        assert row is not None
        assert row.actual_param_count == row.estimated_param_count
        audit_actions = db.scalars(select(AuditEvent.action)).all()
        assert "model.initialized" in audit_actions


def test_initialization_service_requires_owner_and_existing_version(session_factory):
    with session_factory() as db:
        with pytest.raises(AppError) as exc_info:
            initialize_version(db, "someone-else", "missing-version", seed=1)
        assert exc_info.value.status_code == 404
        assert exc_info.value.code == "model_version_not_found"


def test_initialization_cli_preset_report_shows_assumptions(capsys):
    from app.engine.init_cli import main

    code = main(["--preset", "unexus_v01_equivalent"])
    assert code == 0
    output = capsys.readouterr().out
    assert "33890816" in output
    assert "feed_forward_size" in output
    assert "not present for inspection" in output


def test_initialization_metadata_lists_architectures_and_families():
    from app.services.initialization_service import initialization_metadata

    metadata = initialization_metadata()
    assert metadata["architectures"][0]["key"] == "decoder_only_transformer"
    assert {family["key"] for family in metadata["families"]} == {"U", "D", "N", "custom"}
