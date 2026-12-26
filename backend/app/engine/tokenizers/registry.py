"""Registry of tokenizer algorithm adapters."""

from __future__ import annotations

from app.engine.tokenizers.base import (
    SUPPORTED_ALGORITHMS,
    TokenizerAdapter,
    TokenizerConfigError,
)
from app.engine.tokenizers.huggingface import ADAPTERS


def get_adapter(algorithm: str) -> TokenizerAdapter:
    key = str(algorithm or "").strip().lower()
    adapter_cls = ADAPTERS.get(key)
    if adapter_cls is None:
        raise TokenizerConfigError(
            f"Unsupported tokenizer algorithm '{algorithm}'. Supported algorithms: {', '.join(SUPPORTED_ALGORITHMS)}."
        )
    return adapter_cls()


def available_algorithms() -> list[dict[str, object]]:
    """Describe registered adapters without importing the optional runtime."""

    result: list[dict[str, object]] = []
    for key in SUPPORTED_ALGORITHMS:
        adapter = ADAPTERS[key]()
        version = adapter.engine_version()
        result.append(
            {
                "algorithm": key,
                "engine": adapter.engine_name,
                "engine_installed": version is not None,
                "engine_version": version,
            }
        )
    return result
