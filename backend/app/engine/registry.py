"""Extensible architecture registry for Genesis model families.

The registry is pure Python: it never imports PyTorch or any model builder at import
time. API processes can inspect supported architectures and families safely. The
actual nn.Module builder is imported only when a worker asks to build a model.

U-, D-, and N-Series are model families (how a model relates to existing assets),
not architecture implementations. Several architecture implementations can be
registered for each family, and future families can be added without editing the
initialization or training interfaces.
"""

from __future__ import annotations

import importlib
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from app.schemas.model import ModelConfig

_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_BUILDER_RE = re.compile(r"^[a-zA-Z_][\w.]*:[a-zA-Z_][\w]*$")

MODEL_FAMILIES: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "U": MappingProxyType(
            {
                "name": "U-Series",
                "description": "Original models developed from scratch inside GCG.",
            }
        ),
        "D": MappingProxyType(
            {
                "name": "D-Series",
                "description": "Adapted or derived models built from existing weights or architectures.",
            }
        ),
        "N": MappingProxyType(
            {
                "name": "N-Series",
                "description": "Models that combine or orchestrate multiple existing models.",
            }
        ),
        "custom": MappingProxyType(
            {
                "name": "Custom",
                "description": "Experimental models outside the U/D/N catalog.",
            }
        ),
    }
)


class ArchitectureError(ValueError):
    """Base error for registry and architecture contract failures."""


class UnsupportedArchitectureError(ArchitectureError):
    def __init__(self, key: str) -> None:
        self.key = key
        self.available = tuple(default_registry.keys())
        super().__init__(
            f"Architecture '{key}' is not registered. Available architectures: "
            f"{', '.join(self.available) or 'none'}."
        )


class ArchitectureContractError(ArchitectureError):
    """The configuration is valid JSON but violates the builder contract."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass(frozen=True)
class ArchitectureSpec:
    """Registration record. `builder` is a lazy "module.path:Callable" reference."""

    key: str
    display_name: str
    description: str
    builder: str
    families: tuple[str, ...]
    family_notes: Mapping[str, str] = field(default_factory=dict)
    contract_version: str = "1"
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def supports_family(self, family: str) -> bool:
        return family in self.families


class ArchitectureRegistry:
    """In-process registry of model architecture builders.

    Builders receive a validated ``ModelConfig`` and must return a torch ``nn.Module``
    (or any object exposing ``parameters()``) together with parameter counts that
    match ``app.services.model_params.estimate_parameters``.
    """

    def __init__(self) -> None:
        self._specs: dict[str, ArchitectureSpec] = {}

    def register(self, spec: ArchitectureSpec) -> ArchitectureSpec:
        if not _KEY_RE.fullmatch(spec.key):
            raise ArchitectureError(
                "Architecture keys must be lowercase identifiers of 3 to 64 characters."
            )
        if not _BUILDER_RE.fullmatch(spec.builder):
            raise ArchitectureError("Architecture builder must use the 'module:attribute' form.")
        unknown_families = [family for family in spec.families if family not in MODEL_FAMILIES]
        if unknown_families:
            raise ArchitectureError(f"Unknown model families: {', '.join(unknown_families)}.")
        if not spec.families:
            raise ArchitectureError("An architecture must declare at least one model family.")
        if spec.key in self._specs:
            raise ArchitectureError(f"Architecture '{spec.key}' is already registered.")
        self._specs[spec.key] = spec
        return spec

    def keys(self) -> list[str]:
        return sorted(self._specs)

    def get(self, key: str) -> ArchitectureSpec:
        spec = self._specs.get(key)
        if spec is None:
            raise UnsupportedArchitectureError(key)
        return spec

    def list_specs(self) -> list[ArchitectureSpec]:
        return [self._specs[key] for key in self.keys()]

    def family_catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "key": key,
                "name": meta["name"],
                "description": meta["description"],
                "architectures": [spec.key for spec in self.list_specs() if key in spec.families],
            }
            for key, meta in MODEL_FAMILIES.items()
        ]

    def resolve_builder(self, key: str) -> Any:
        spec = self.get(key)
        module_name, attribute = spec.builder.split(":", 1)
        module = importlib.import_module(module_name)
        builder = getattr(module, attribute, None)
        if builder is None or not callable(builder):
            raise ArchitectureError(
                f"Builder '{spec.builder}' for architecture '{key}' is not callable."
            )
        return builder

    def validate_contract(self, config: ModelConfig) -> list[str]:
        """Return builder-specific contract violations that the shared schema allows."""

        errors: list[str] = []
        if config.architecture not in self._specs:
            errors.append(f"Architecture '{config.architecture}' is not registered.")
            return errors
        if config.hidden_size % config.attention_heads != 0:
            errors.append("attention_heads must divide hidden_size evenly.")
        head_dim = config.hidden_size // config.attention_heads
        if config.positional_encoding == "rope" and head_dim % 2 != 0:
            errors.append(
                "RoPE requires an even attention head dimension "
                f"(hidden_size / attention_heads; got {head_dim})."
            )
        return errors

    def build(self, config: ModelConfig) -> Any:
        self.get(config.architecture)
        errors = self.validate_contract(config)
        if errors:
            raise ArchitectureContractError(errors)
        builder = self.resolve_builder(config.architecture)
        return builder(config)


_DEFAULT_REGISTRY: ArchitectureRegistry | None = None


def _register_builtin_architectures(registry: ArchitectureRegistry) -> None:
    registry.register(
        ArchitectureSpec(
            key="decoder_only_transformer",
            display_name="Decoder-only Transformer",
            description=(
                "Causal decoder-only Transformer with RoPE or learned positions, "
                "RMSNorm or LayerNorm, SwiGLU or GELU, MHA or GQA, and optional weight tying."
            ),
            builder="app.engine.architectures.decoder_transformer:DecoderTransformer",
            families=("U", "D", "N", "custom"),
            family_notes={
                "U": "Native architecture for from-scratch models, including uNexus-style designs.",
                "D": "Derived models can reuse this builder and later load adapted checkpoint weights.",
                "N": "Orchestration models can use this builder as one component; the shared ModelConfig contract remains single-architecture for now.",
                "custom": "Available for experimental decoder models with the shared configuration schema.",
            },
            contract_version="1",
            metadata={
                "supports_gradient_checkpointing": False,
                "trainable": True,
                "supported_strategies": ("causal_lm", "sft"),
            },
        )
    )


def get_architecture_registry() -> ArchitectureRegistry:
    """Return the process-wide registry with built-in architectures registered once."""

    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        registry = ArchitectureRegistry()
        _register_builtin_architectures(registry)
        _DEFAULT_REGISTRY = registry
    return _DEFAULT_REGISTRY


# Backwards-friendly alias for callers that import the default registry directly.
# It is created lazily by module-level code, which only builds Python objects and
# never imports torch.
default_registry = get_architecture_registry()


def create_registry(*, include_builtins: bool = True) -> ArchitectureRegistry:
    """Create an isolated registry, useful for extensions and tests."""

    registry = ArchitectureRegistry()
    if include_builtins:
        _register_builtin_architectures(registry)
    return registry
