"""Decoder-only Transformer compatible with Genesis ModelConfig and the uNexus design.

Parameter shapes intentionally reproduce ``app.services.model_params`` exactly:

* embeddings: V*d plus T*d when positional_encoding == "learned"
* attention per layer: 2*d*d + 2*d*kv_dim (q, o, k, v) plus biases when enabled
* feed-forward per layer: SwiGLU 3*d*F, GELU 2*d*F, plus biases when enabled
* norms: (2*L + 1) * d for RMSNorm, * 2d for LayerNorm
* output head: d*V only when embeddings are untied (no bias)

This module imports torch at import time, so only execution-worker code may import it.
"""

from __future__ import annotations

import math

import torch
from torch import Tensor, nn
import torch.nn.functional as F

from app.schemas.model import ModelConfig


class RMSNorm(nn.Module):
    def __init__(self, dim: int, eps: float = 1e-6) -> None:
        super().__init__()
        self.eps = eps
        self.weight = nn.Parameter(torch.ones(dim))

    def forward(self, x: Tensor) -> Tensor:
        variance = x.float().pow(2).mean(dim=-1, keepdim=True)
        normalized = x.float() * torch.rsqrt(variance + self.eps)
        return normalized.to(x.dtype) * self.weight


class LayerNorm(nn.Module):
    def __init__(self, dim: int, eps: float = 1e-5) -> None:
        super().__init__()
        self.eps = eps
        self.weight = nn.Parameter(torch.ones(dim))
        self.bias = nn.Parameter(torch.zeros(dim))

    def forward(self, x: Tensor) -> Tensor:
        mean = x.mean(dim=-1, keepdim=True)
        variance = (x - mean).pow(2).mean(dim=-1, keepdim=True)
        normalized = (x - mean) * torch.rsqrt(variance + self.eps)
        return normalized * self.weight + self.bias


def build_norm(kind: str, dim: int) -> nn.Module:
    if kind == "rmsnorm":
        return RMSNorm(dim)
    if kind == "layernorm":
        return LayerNorm(dim)
    raise ValueError(f"Unsupported norm: {kind}")


class RotaryEmbedding(nn.Module):
    """Rotary position embeddings computed from a deterministic frequency table.

    The cos/sin cache is a non-persistent buffer, so it adds no parameters and is
    not written to checkpoints.
    """

    def __init__(self, head_dim: int, max_seq_len: int, base: float = 10000.0) -> None:
        super().__init__()
        if head_dim % 2 != 0:
            raise ValueError("RoPE requires an even head dimension.")
        self.head_dim = head_dim
        self.max_seq_len = max_seq_len
        inv_freq = 1.0 / (base ** (torch.arange(0, head_dim, 2, dtype=torch.float32) / head_dim))
        positions = torch.arange(max_seq_len, dtype=torch.float32)
        angles = torch.outer(positions, inv_freq)
        # rotate_half splits the head dimension into two halves, so each half uses
        # the same frequencies and cos/sin cover the full head dimension.
        cos = torch.cat((angles.cos(), angles.cos()), dim=-1)
        sin = torch.cat((angles.sin(), angles.sin()), dim=-1)
        self.register_buffer("cos_cached", cos, persistent=False)
        self.register_buffer("sin_cached", sin, persistent=False)

    @staticmethod
    def _rotate_half(x: Tensor) -> Tensor:
        first, second = x.chunk(2, dim=-1)
        return torch.cat((-second, first), dim=-1)

    def forward(self, x: Tensor, seq_len: int) -> Tensor:
        if seq_len > self.max_seq_len:
            raise ValueError(
                f"Sequence length {seq_len} exceeds context_length {self.max_seq_len}."
            )
        cos = self.cos_cached[:seq_len][None, None, :, :].to(device=x.device, dtype=x.dtype)
        sin = self.sin_cached[:seq_len][None, None, :, :].to(device=x.device, dtype=x.dtype)
        return (x * cos) + (self._rotate_half(x) * sin)


class CausalSelfAttention(nn.Module):
    def __init__(self, config: ModelConfig) -> None:
        super().__init__()
        self.hidden_size = config.hidden_size
        self.num_heads = config.attention_heads
        self.head_dim = config.hidden_size // config.attention_heads
        self.num_kv_heads = config.num_kv_heads or config.attention_heads
        self.num_kv_groups = self.num_heads // self.num_kv_heads
        self.kv_dim = self.num_kv_heads * self.head_dim
        self.dropout = config.dropout

        self.q_proj = nn.Linear(config.hidden_size, config.hidden_size, bias=config.bias)
        self.k_proj = nn.Linear(config.hidden_size, self.kv_dim, bias=config.bias)
        self.v_proj = nn.Linear(config.hidden_size, self.kv_dim, bias=config.bias)
        self.o_proj = nn.Linear(config.hidden_size, config.hidden_size, bias=config.bias)

        self.rotary = (
            RotaryEmbedding(self.head_dim, config.context_length)
            if config.positional_encoding == "rope"
            else None
        )

    def forward(self, x: Tensor) -> Tensor:
        batch, seq_len, _ = x.shape
        q = self.q_proj(x).view(batch, seq_len, self.num_heads, self.head_dim).transpose(1, 2)
        k = (
            self.k_proj(x)
            .view(batch, seq_len, self.num_kv_heads, self.head_dim)
            .transpose(1, 2)
        )
        v = (
            self.v_proj(x)
            .view(batch, seq_len, self.num_kv_heads, self.head_dim)
            .transpose(1, 2)
        )

        if self.rotary is not None:
            q = self.rotary(q, seq_len)
            k = self.rotary(k, seq_len)

        if self.num_kv_groups > 1:
            k = k.repeat_interleave(self.num_kv_groups, dim=1)
            v = v.repeat_interleave(self.num_kv_groups, dim=1)

        scores = torch.matmul(q, k.transpose(-2, -1)) / math.sqrt(self.head_dim)
        causal = torch.ones(seq_len, seq_len, dtype=torch.bool, device=x.device).triu(1)
        scores = scores.masked_fill(causal[None, None, :, :], torch.finfo(scores.dtype).min)
        weights = F.softmax(scores, dim=-1)
        weights = F.dropout(weights, p=self.dropout, training=self.training)
        output = torch.matmul(weights, v)
        output = output.transpose(1, 2).contiguous().view(batch, seq_len, self.hidden_size)
        return self.o_proj(output)


class FeedForward(nn.Module):
    def __init__(self, config: ModelConfig) -> None:
        super().__init__()
        self.activation = config.activation
        intermediate = config.feed_forward_size
        if self.activation == "swiglu":
            self.gate_proj = nn.Linear(config.hidden_size, intermediate, bias=config.bias)
            self.up_proj = nn.Linear(config.hidden_size, intermediate, bias=config.bias)
            self.down_proj = nn.Linear(intermediate, config.hidden_size, bias=config.bias)
        else:
            self.fc1 = nn.Linear(config.hidden_size, intermediate, bias=config.bias)
            self.fc2 = nn.Linear(intermediate, config.hidden_size, bias=config.bias)
        self.dropout = config.dropout

    def forward(self, x: Tensor) -> Tensor:
        if self.activation == "swiglu":
            hidden = F.silu(self.gate_proj(x)) * self.up_proj(x)
            output = self.down_proj(hidden)
        else:
            hidden = F.gelu(self.fc1(x))
            output = self.fc2(hidden)
        return F.dropout(output, p=self.dropout, training=self.training)


class DecoderBlock(nn.Module):
    def __init__(self, config: ModelConfig) -> None:
        super().__init__()
        self.norm1 = build_norm(config.norm, config.hidden_size)
        self.attn = CausalSelfAttention(config)
        self.norm2 = build_norm(config.norm, config.hidden_size)
        self.mlp = FeedForward(config)
        self.dropout = config.dropout

    def forward(self, x: Tensor) -> Tensor:
        x = x + F.dropout(self.attn(self.norm1(x)), p=self.dropout, training=self.training)
        x = x + F.dropout(self.mlp(self.norm2(x)), p=self.dropout, training=self.training)
        return x


class DecoderTransformer(nn.Module):
    """First supported Genesis architecture: a uNexus-compatible decoder Transformer."""

    def __init__(self, config: ModelConfig) -> None:
        super().__init__()
        if config.hidden_size % config.attention_heads != 0:
            raise ValueError("attention_heads must divide hidden_size evenly.")
        self.config = config
        self.context_length = config.context_length

        self.token_embeddings = nn.Embedding(config.vocab_size, config.hidden_size)
        self.position_embeddings = (
            nn.Embedding(config.context_length, config.hidden_size)
            if config.positional_encoding == "learned"
            else None
        )
        self.dropout = config.dropout
        self.layers = nn.ModuleList([DecoderBlock(config) for _ in range(config.num_layers)])
        self.final_norm = build_norm(config.norm, config.hidden_size)

        # The output head never has a bias, matching the parameter estimate contract.
        self.lm_head = nn.Linear(config.hidden_size, config.vocab_size, bias=False)
        if config.tie_embeddings:
            self.lm_head.weight = self.token_embeddings.weight

    def _parameter_group(self, name: str) -> str:
        if name.startswith("token_embeddings.") or name.startswith("position_embeddings."):
            return "embedding"
        if name.startswith("lm_head."):
            return "output_head"
        if name.startswith("final_norm."):
            return "norm"
        if name.startswith("layers."):
            _, rest = name.split(".", 1)
            _, submodule = rest.split(".", 1)
            if submodule.startswith("attn."):
                return "attention"
            if submodule.startswith("mlp."):
                return "feed_forward"
            if submodule.startswith("norm1.") or submodule.startswith("norm2."):
                return "norm"
        raise ValueError(f"Unclassified model parameter: {name}")

    def parameter_breakdown(self) -> dict[str, int]:
        groups = {
            "embedding": 0,
            "attention": 0,
            "feed_forward": 0,
            "norm": 0,
            "output_head": 0,
        }
        for name, parameter in self.named_parameters():
            groups[self._parameter_group(name)] += parameter.numel()
        groups["total"] = sum(groups.values())
        return groups

    def forward(self, input_ids: Tensor) -> Tensor:
        if input_ids.ndim != 2:
            raise ValueError("input_ids must have shape (batch, sequence).")
        if input_ids.dtype not in (torch.long, torch.int):
            raise ValueError("input_ids must be an integer tensor.")
        _, seq_len = input_ids.shape
        if seq_len == 0 or seq_len > self.context_length:
            raise ValueError(
                f"Sequence length must be between 1 and context_length ({self.context_length})."
            )
        x = self.token_embeddings(input_ids)
        if self.position_embeddings is not None:
            positions = torch.arange(seq_len, device=input_ids.device)
            x = x + self.position_embeddings(positions)[None, :, :]
        x = F.dropout(x, p=self.dropout, training=self.training)
        for layer in self.layers:
            x = layer(x)
        x = self.final_norm(x)
        return self.lm_head(x)
