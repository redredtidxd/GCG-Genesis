"""Tokenizer engine adapters.

The package is import-safe without the optional ``tokenizers`` runtime installed;
the Hugging Face implementation is imported lazily when a tokenizer is trained,
validated, or executed.
"""

from app.engine.tokenizers.base import (
    SUPPORTED_ALGORITHMS,
    ImportedTokenizer,
    InspectionResult,
    TokenizerAdapterError,
    TokenizerBatchEncoder,
    TokenizerConfigError,
    TokenizerFormatError,
    TrainedTokenizer,
)
from app.engine.tokenizers.registry import get_adapter, available_algorithms

__all__ = [
    "SUPPORTED_ALGORITHMS",
    "ImportedTokenizer",
    "InspectionResult",
    "TokenizerAdapterError",
    "TokenizerBatchEncoder",
    "TokenizerConfigError",
    "TokenizerFormatError",
    "TrainedTokenizer",
    "available_algorithms",
    "get_adapter",
]
