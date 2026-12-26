import type {
  DatasetTokenizationStatus,
  TokenizerAlgorithm,
  TokenizerSource,
  TokenizerStatus,
} from '@/lib/types';

export type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

export const ALGORITHM_LABELS: Record<TokenizerAlgorithm, string> = {
  bpe: 'BPE',
  wordpiece: 'WordPiece',
  unigram: 'Unigram',
};

export const ALGORITHM_OPTIONS: Array<{ value: TokenizerAlgorithm; label: string; hint: string }> = [
  { value: 'bpe', label: 'BPE', hint: 'Byte-pair encoding. Supports minimum token frequency.' },
  { value: 'wordpiece', label: 'WordPiece', hint: 'BERT-style subword model with [UNK], ## continuations.' },
  { value: 'unigram', label: 'Unigram', hint: 'SentencePiece-style unigram model. No minimum frequency.' },
];

export const TOKENIZER_STATUS_TONES: Record<TokenizerStatus, BadgeTone> = {
  queued: 'warning',
  training: 'accent',
  ready: 'success',
  failed: 'danger',
};

export const TOKENIZER_STATUS_LABELS: Record<TokenizerStatus, string> = {
  queued: 'Queued',
  training: 'Training',
  ready: 'Ready',
  failed: 'Failed',
};

export const TOKENIZATION_STATUS_TONES: Record<DatasetTokenizationStatus, BadgeTone> = {
  queued: 'warning',
  running: 'accent',
  completed: 'success',
  failed: 'danger',
};

export const TOKENIZATION_STATUS_LABELS: Record<DatasetTokenizationStatus, string> = {
  queued: 'Queued',
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
};

export const SOURCE_LABELS: Record<TokenizerSource, string> = {
  trained: 'Trained',
  imported: 'Imported',
};

export const NORMALIZER_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'none', label: 'None' },
  { value: 'nfc', label: 'NFC' },
  { value: 'nfd', label: 'NFD' },
  { value: 'nfkc', label: 'NFKC' },
  { value: 'nfkd', label: 'NFKD' },
  { value: 'lowercase', label: 'Lowercase' },
  { value: 'nfc_lowercase', label: 'NFC + lowercase' },
  { value: 'nfkc_lowercase', label: 'NFKC + lowercase' },
];

export const NORMALIZER_LABELS: Record<string, string> = Object.fromEntries(
  NORMALIZER_OPTIONS.map((item) => [item.value, item.label]),
);

export const PRE_TOKENIZER_LABELS: Record<string, string> = {
  byte_level: 'Byte-level',
  whitespace: 'Whitespace',
  bert: 'BERT pre-tokenizer',
  metaspace: 'Metaspace (▁)',
  BertPreTokenizer: 'BERT pre-tokenizer',
  ByteLevel: 'Byte-level',
  Metaspace: 'Metaspace (▁)',
  Whitespace: 'Whitespace',
  Sequence: 'Sequence',
  none: 'None',
};

export const DECODER_LABELS: Record<string, string> = {
  none: 'None',
  byte_level: 'Byte-level',
  wordpiece: 'WordPiece',
  metaspace: 'Metaspace (▁)',
  bpe: 'BPE',
  ByteLevel: 'Byte-level',
  WordPiece: 'WordPiece',
  Metaspace: 'Metaspace (▁)',
  BPEDecoder: 'BPE',
  Sequence: 'Sequence',
};

export const ALGORITHM_PRE_TOKENIZERS: Record<TokenizerAlgorithm, string[]> = {
  bpe: ['byte_level', 'whitespace'],
  wordpiece: ['bert', 'whitespace'],
  unigram: ['metaspace', 'whitespace'],
};

export const ALGORITHM_DECODERS: Record<TokenizerAlgorithm, string[]> = {
  bpe: ['byte_level', 'bpe', 'none'],
  wordpiece: ['wordpiece', 'none'],
  unigram: ['metaspace', 'none'],
};

export const TOKENIZER_DEFAULTS: Record<
  TokenizerAlgorithm,
  { normalizer: string; pre_tokenizer: string; decoder: string; specialTokens: string; minFrequency: string }
> = {
  bpe: {
    normalizer: 'none',
    pre_tokenizer: 'byte_level',
    decoder: 'byte_level',
    specialTokens: '<unk>, <pad>, <bos>, <eos>',
    minFrequency: '2',
  },
  wordpiece: {
    normalizer: 'nfkc_lowercase',
    pre_tokenizer: 'bert',
    decoder: 'wordpiece',
    specialTokens: '[PAD], [UNK], [CLS], [SEP], [MASK]',
    minFrequency: '2',
  },
  unigram: {
    normalizer: 'nfkc_lowercase',
    pre_tokenizer: 'metaspace',
    decoder: 'metaspace',
    specialTokens: '<unk>',
    minFrequency: '',
  },
};

export function splitList(value: string): string[] {
  return value
    .split(/[\s,]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export function componentType(summary: Record<string, unknown> | null | undefined): string {
  const type = summary && typeof summary.type === 'string' ? summary.type : 'none';
  return type;
}

export function componentLabel(
  summary: Record<string, unknown> | null | undefined,
  labels: Record<string, string>,
): string {
  const type = componentType(summary);
  return labels[type] ?? type;
}

export function shortSha(value: string | null | undefined): string {
  if (!value) return '—';
  return `${value.slice(0, 12)}…`;
}
