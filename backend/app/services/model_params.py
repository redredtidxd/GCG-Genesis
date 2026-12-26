from app.schemas.model import ModelConfig, ParamBreakdown


def estimate_parameters(config: ModelConfig) -> ParamBreakdown:
    """Direct parameter count for the configured decoder-only Transformer.

    Counted parameters:
    - Token embeddings: vocab_size * hidden_size.
    - Learned absolute positions (when selected): context_length * hidden_size.
    - Attention per layer: Q (d*d), K and V (d*kv_dim each), output (d*d).
      kv_dim = (hidden_size / attention_heads) * effective_kv_heads.
      Bias adds d + kv_dim + kv_dim + d when enabled.
    - Feed-forward per layer: SwiGLU uses three matrices (gate, up, down) and bias
      F + F + d when enabled. GELU uses two matrices (up, down) and bias F + d.
    - Normalization: RMSNorm counts d per block; LayerNorm counts 2*d (weight and bias)
      per block. Each layer has two blocks, plus one final block.
    - Output head: hidden_size * vocab_size when embeddings are untied; zero when tied.
      The head has no bias term.
    Dropout and RoPE use no parameters.
    """

    d = config.hidden_size
    layers = config.num_layers
    vocab = config.vocab_size
    heads = config.attention_heads
    kv_heads = config.num_kv_heads if config.num_kv_heads is not None else heads
    kv_dim = (d // heads) * kv_heads

    embedding = vocab * d
    if config.positional_encoding == "learned":
        embedding += config.context_length * d

    attention = layers * (2 * d * d + 2 * d * kv_dim)
    if config.bias:
        attention += layers * (2 * d + 2 * kv_dim)

    feed_forward = 0
    for _ in range(layers):
        if config.activation == "swiglu":
            feed_forward += 3 * d * config.feed_forward_size
            if config.bias:
                feed_forward += 2 * config.feed_forward_size + d
        else:
            feed_forward += 2 * d * config.feed_forward_size
            if config.bias:
                feed_forward += config.feed_forward_size + d

    norm_width = d if config.norm == "rmsnorm" else 2 * d
    norm = (layers * 2 + 1) * norm_width

    output_head = 0 if config.tie_embeddings else d * vocab
    total = embedding + attention + feed_forward + norm + output_head

    return ParamBreakdown(
        embedding=embedding,
        attention=attention,
        feed_forward=feed_forward,
        norm=norm,
        output_head=output_head,
        total=total,
    )
