import type {
  ActivationKind,
  ModelConfig,
  ModelSeries,
  ModelVersion,
  NormKind,
  PositionalEncoding,
  TokenizerKind,
} from '@/lib/types';

export type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

export const SERIES_OPTIONS: Array<{ value: ModelSeries; label: string }> = [
  { value: 'U', label: 'U-Series' },
  { value: 'D', label: 'D-Series' },
  { value: 'N', label: 'N-Series' },
  { value: 'custom', label: 'Custom' },
];

export const SERIES_LABELS: Record<ModelSeries, string> = {
  U: 'U-Series',
  D: 'D-Series',
  N: 'N-Series',
  custom: 'Custom',
};

export const SERIES_TONES: Record<ModelSeries, BadgeTone> = {
  U: 'accent',
  D: 'success',
  N: 'warning',
  custom: 'neutral',
};

export const POSITIONAL_OPTIONS: Array<{ value: PositionalEncoding; label: string }> = [
  { value: 'rope', label: 'RoPE (rotary)' },
  { value: 'learned', label: 'Learned absolute' },
];

export const NORM_OPTIONS: Array<{ value: NormKind; label: string }> = [
  { value: 'rmsnorm', label: 'RMSNorm' },
  { value: 'layernorm', label: 'LayerNorm' },
];

export const ACTIVATION_OPTIONS: Array<{ value: ActivationKind; label: string }> = [
  { value: 'swiglu', label: 'SwiGLU' },
  { value: 'gelu', label: 'GELU' },
];

export const TOKENIZER_OPTIONS: Array<{ value: TokenizerKind; label: string }> = [
  { value: 'bpe', label: 'BPE' },
  { value: 'unigram', label: 'Unigram' },
  { value: 'wordpiece', label: 'WordPiece' },
  { value: 'byte', label: 'Byte-level' },
];

export const TOKENIZER_LABELS: Record<TokenizerKind, string> = {
  bpe: 'BPE',
  unigram: 'Unigram',
  wordpiece: 'WordPiece',
  byte: 'Byte-level',
};

export const DEFAULT_MODEL_CONFIG: ModelConfig = {
  architecture: 'decoder_only_transformer',
  hidden_size: 512,
  num_layers: 8,
  attention_heads: 8,
  num_kv_heads: null,
  feed_forward_size: 2048,
  context_length: 1024,
  vocab_size: 32000,
  positional_encoding: 'rope',
  norm: 'rmsnorm',
  activation: 'swiglu',
  tie_embeddings: true,
  bias: false,
  dropout: 0.0,
  tokenizer: { kind: 'bpe', vocab_size: 32000 },
};

export const VERSION_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$/;

export function isValidVersion(value: string): boolean {
  return VERSION_PATTERN.test(value.trim());
}

export function suggestNextVersion(versions: ModelVersion[] | Array<{ version: string }>): string {
  if (versions.length === 0) {
    return 'v0.1';
  }
  const latest = versions[0].version.trim();
  const match = latest.match(/^v?(\d+)\.(\d+)$/);
  if (match) {
    return `v${match[1]}.${Number(match[2]) + 1}`;
  }
  const patch = latest.match(/^v?(\d+)\.(\d+)\.(\d+)$/);
  if (patch) {
    return `v${patch[1]}.${patch[2]}.${Number(patch[3]) + 1}`;
  }
  return '';
}

export const PARAM_BREAKDOWN_ROWS: Array<{ key: keyof Omit<ModelVersion['param_breakdown'], 'total'>; label: string }> = [
  { key: 'embedding', label: 'Token and position embeddings' },
  { key: 'attention', label: 'Attention projections' },
  { key: 'feed_forward', label: 'Feed-forward blocks' },
  { key: 'norm', label: 'Normalization layers' },
  { key: 'output_head', label: 'Output head (untied only)' },
];
