"""Documented reference profile and importer identity.

The uNexus v0.1 values below are a documented reference profile only. Source
configuration always wins; discrepancies are reported and never hidden.
"""

from __future__ import annotations

IMPORTER_VERSION = "0.7.0"

UNEXUS_PROVIDER = "unexus"
UNEXUS_PROJECT_IDENTIFIER = "ON-U-001"

UNEXUS_PROFILE = {
    "model_identifier": "ON-U-001",
    "architecture_family": "U-Series",
    "architecture": "decoder_only_transformer",
    "num_layers": 8,
    "hidden_size": 512,
    "attention_heads": 8,
    "feed_forward_size": 1408,
    "activation": "swiglu",
    "positional_encoding": "rope",
    "norm": "rmsnorm",
    "context_length": 2048,
    "vocab_size": 16000,
    "tie_embeddings": True,
    "bias": False,
    "parameter_count": 33_890_816,
    "tokenizer_algorithm": "bpe",
    "tokenizer_vocab_size": 16000,
}

ARCHITECTURE_FIELD_ALIASES = {
    "num_layers": ("num_layers", "n_layers", "layers", "num_hidden_layers"),
    "hidden_size": ("hidden_size", "d_model", "n_embd", "hidden_dim"),
    "attention_heads": ("attention_heads", "num_attention_heads", "n_heads", "heads"),
    "num_kv_heads": ("num_kv_heads", "n_kv_heads", "num_key_value_heads"),
    "feed_forward_size": ("feed_forward_size", "intermediate_size", "ffn_dim", "d_ff"),
    "context_length": ("context_length", "max_position_embeddings", "max_seq_len", "seq_len"),
    "vocab_size": ("vocab_size", "vocabulary_size"),
    "positional_encoding": ("positional_encoding", "pos_emb", "position_embedding"),
    "norm": ("norm", "normalization", "norm_type"),
    "activation": ("activation", "hidden_act"),
    "tie_embeddings": ("tie_embeddings", "tie_word_embeddings", "tied_embeddings"),
    "bias": ("bias", "use_bias", "attention_bias"),
    "dropout": ("dropout", "hidden_dropout"),
    "architecture": ("architecture", "arch", "model_type"),
}

VALUE_ALIASES = {
    "positional_encoding": {"rope": "rope", "rotary": "rope", "learned": "learned", "absolute": "learned"},
    "norm": {"rmsnorm": "rmsnorm", "rms_norm": "rmsnorm", "rms": "rmsnorm", "layernorm": "layernorm", "layer_norm": "layernorm"},
    "activation": {"swiglu": "swiglu", "swi_glu": "swiglu", "gelu": "gelu"},
    "architecture": {
        "decoder_only_transformer": "decoder_only_transformer",
        "decoder": "decoder_only_transformer",
        "gpt": "decoder_only_transformer",
        "transformer": "decoder_only_transformer",
    },
}

TOKENIZER_FILENAMES = ("tokenizer.json",)
DATASET_EXTENSIONS = (".jsonl", ".json", ".txt", ".csv", ".parquet")
TRAINING_CONFIG_KEYS = (
    "learning_rate",
    "lr",
    "max_steps",
    "micro_batch_size",
    "batch_size",
    "gradient_accumulation_steps",
    "sequence_length",
)
MODEL_CONFIG_KEYS = (
    "hidden_size",
    "d_model",
    "n_embd",
    "num_layers",
    "n_layers",
    "num_hidden_layers",
    "attention_heads",
    "num_attention_heads",
    "vocab_size",
    "feed_forward_size",
    "intermediate_size",
)

MAX_PICKLE_GLOBALS = {
    "collections.OrderedDict",
    "torch._utils._rebuild_tensor_v2",
    "torch._utils._rebuild_parameter",
    "torch._utils._rebuild_parameter_with_state",
    "torch._utils._rebuild_device_tensor_from_numpy",
    "torch._utils._rebuild_meta_tensor_no_storage",
    "torch._utils._rebuild_tensor",
    "torch.FloatStorage",
    "torch.DoubleStorage",
    "torch.HalfStorage",
    "torch.BFloat16Storage",
    "torch.LongStorage",
    "torch.IntStorage",
    "torch.ShortStorage",
    "torch.CharStorage",
    "torch.ByteStorage",
    "torch.BoolStorage",
    "torch.storage._load_from_bytes",
    "torch.storage.TypedStorage",
    "torch.storage.UntypedStorage",
    "torch.Size",
}
