"""Named architecture presets. Pure configuration: never imports torch.

uNexus v0.1 original files are not present in this repository. The equivalent
configuration below reconstructs the published attributes (33.89M parameters, 8
layers, hidden 512, 8 heads, SwiGLU, RoPE, RMSNorm, BPE vocabulary 16,000, context
2048) with tied embeddings, no bias, and feed_forward_size=1408. That intermediate
size makes the estimator's total 33,890,816 parameters, which rounds to 33.89M.
It is a synthetic equivalent, not a claim about the original checkpoint files.
"""

from __future__ import annotations

from app.schemas.model import ModelConfig, TokenizerConfig

UNEXUS_V01_EQUIVALENT_KEY = "unexus_v01_equivalent"
UNEXUS_V01_EQUIVALENT_ASSUMPTIONS = (
    "uNexus v0.1 original source and checkpoint files were not present for inspection.",
    "feed_forward_size=1408 is selected to match the published 33.89M parameter count (33,890,816) with tied embeddings, bias=false, RMSNorm, and SwiGLU.",
    "num_kv_heads is null, which means standard multi-head attention with 8 heads.",
    "context_length=2048 and BPE vocabulary=16000 come from the project brief.",
)


def unexus_v01_equivalent_config() -> ModelConfig:
    return ModelConfig(
        architecture="decoder_only_transformer",
        hidden_size=512,
        num_layers=8,
        attention_heads=8,
        num_kv_heads=None,
        feed_forward_size=1408,
        context_length=2048,
        vocab_size=16000,
        positional_encoding="rope",
        norm="rmsnorm",
        activation="swiglu",
        tie_embeddings=True,
        bias=False,
        dropout=0.0,
        tokenizer=TokenizerConfig(kind="bpe", vocab_size=16000),
    )
