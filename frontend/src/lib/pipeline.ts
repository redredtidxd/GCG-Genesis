import type {
  DatasetPipelineConfig,
  DatasetPipelineRun,
  DatasetPipelineStatus,
  DocumentSeparator,
  DuplicatePolicy,
  PaddingPolicy,
  PipelineNormalization,
  TruncationPolicy,
} from '@/lib/types';
import type { BadgeTone } from '@/lib/tokenizers';

export const PIPELINE_STATUS_TONES: Record<DatasetPipelineStatus, BadgeTone> = {
  queued: 'warning',
  running: 'accent',
  cancelling: 'warning',
  interrupted: 'warning',
  cancelled: 'neutral',
  completed: 'success',
  failed: 'danger',
};

export const PIPELINE_STATUS_LABELS: Record<DatasetPipelineStatus, string> = {
  queued: 'Queued',
  running: 'Running',
  cancelling: 'Cancelling',
  interrupted: 'Interrupted',
  cancelled: 'Cancelled',
  completed: 'Completed',
  failed: 'Failed',
};

export const ACTIVE_PIPELINE_STATUSES: DatasetPipelineStatus[] = [
  'queued',
  'running',
  'cancelling',
];

export const DEFAULT_PIPELINE_CONFIG: DatasetPipelineConfig = {
  batch_size: 64,
  seed: 42,
  train_percent: 90,
  validation_percent: 5,
  test_percent: 5,
  duplicate_policy: 'exclude',
  normalization: 'none',
  lowercase: false,
  collapse_whitespace: true,
  empty_policy: 'skip',
  invalid_policy: 'skip',
  error_policy: 'skip',
  shuffle: true,
  shuffle_seed: 42,
  sequence_length: 128,
  truncation: 'truncate_end',
  padding: 'none',
  packing: false,
  document_separator: 'eos',
  add_bos: false,
  add_eos: false,
  bos_token: null,
  eos_token: null,
  pad_token: null,
};

export const DUPLICATE_POLICY_OPTIONS: Array<{ value: DuplicatePolicy; label: string }> = [
  { value: 'exclude', label: 'Exclude duplicates' },
  { value: 'include', label: 'Include duplicates' },
  { value: 'fail', label: 'Fail when duplicates exist' },
];

export const NORMALIZATION_OPTIONS: Array<{ value: PipelineNormalization; label: string }> = [
  { value: 'none', label: 'None' },
  { value: 'nfc', label: 'NFC' },
  { value: 'nfd', label: 'NFD' },
  { value: 'nfkc', label: 'NFKC' },
  { value: 'nfkd', label: 'NFKD' },
];

export const TRUNCATION_OPTIONS: Array<{ value: TruncationPolicy; label: string }> = [
  { value: 'truncate_end', label: 'Truncate the end' },
  { value: 'truncate_start', label: 'Truncate the start' },
  { value: 'skip', label: 'Skip the document' },
  { value: 'fail', label: 'Fail the run' },
];

export const PADDING_OPTIONS: Array<{ value: PaddingPolicy; label: string }> = [
  { value: 'none', label: 'No padding (variable length)' },
  { value: 'max_length', label: 'Pad to sequence length' },
];

export const DOCUMENT_SEPARATOR_OPTIONS: Array<{ value: DocumentSeparator; label: string }> = [
  { value: 'eos', label: 'EOS token between documents' },
  { value: 'none', label: 'No separator (tokens concatenated)' },
];

export const DOCUMENT_POLICY_OPTIONS: Array<{ value: 'skip' | 'fail'; label: string }> = [
  { value: 'skip', label: 'Skip the document' },
  { value: 'fail', label: 'Fail the run' },
];

export function configFromRun(run: DatasetPipelineRun): DatasetPipelineConfig | null {
  const value = run.processing_config?.config;
  if (!value) return null;
  return { ...DEFAULT_PIPELINE_CONFIG, ...value };
}

export function configSummary(config: DatasetPipelineConfig | null): string {
  if (!config) return 'Configuration snapshot unavailable';
  const parts = [
    `${config.sequence_length} tokens`,
    config.packing ? 'packed' : 'one document per sequence',
    config.padding === 'max_length' ? 'padded' : 'unpadded',
    config.shuffle ? 'shuffled' : 'source order',
    `batch ${config.batch_size}`,
  ];
  return parts.join(' · ');
}
