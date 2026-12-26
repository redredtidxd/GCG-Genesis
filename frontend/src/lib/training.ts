import type {
  TrainingConfig,
  TrainingPrecision,
  TrainingStatus,
} from '@/lib/types';

export type TrainingTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

export const TRAINING_ACTIVE_STATUSES: TrainingStatus[] = [
  'queued',
  'preparing',
  'running',
  'validating',
  'cancelling',
];

export const TRAINING_STATUS_LABELS: Record<TrainingStatus, string> = {
  queued: 'Queued',
  preparing: 'Preparing',
  running: 'Running',
  validating: 'Validating',
  completed: 'Completed',
  failed: 'Failed',
  cancelling: 'Cancelling',
  cancelled: 'Cancelled',
  interrupted: 'Interrupted',
};

export const TRAINING_STATUS_TONES: Record<TrainingStatus, TrainingTone> = {
  queued: 'outline',
  preparing: 'warning',
  running: 'accent',
  validating: 'accent',
  completed: 'success',
  failed: 'danger',
  cancelling: 'warning',
  cancelled: 'neutral',
  interrupted: 'warning',
};

export function isTrainingActive(status: TrainingStatus): boolean {
  return TRAINING_ACTIVE_STATUSES.includes(status);
}

export const PRECISION_LABELS: Record<TrainingPrecision, string> = {
  fp32: 'FP32',
  bf16: 'BF16 mixed',
  fp16: 'FP16 mixed',
};

export const STRATEGY_LABELS: Record<string, string> = {
  causal_lm: 'Causal LM pretraining',
  sft: 'Supervised fine-tuning',
};

export const SCHEDULE_LABELS: Record<string, string> = {
  cosine: 'Cosine decay',
  linear: 'Linear decay',
  constant: 'Constant after warmup',
};

export const DEFAULT_TRAINING_CONFIG: TrainingConfig = {
  training_type: 'pretraining',
  optimizer: 'adamw',
  learning_rate: 0.0003,
  min_learning_rate: 0,
  lr_schedule: 'cosine',
  warmup_steps: 10,
  max_steps: 100,
  weight_decay: 0.01,
  beta1: 0.9,
  beta2: 0.95,
  gradient_clip_norm: 1,
  micro_batch_size: 2,
  gradient_accumulation_steps: 1,
  sequence_length: 32,
  precision: 'fp32',
  seed: 42,
  eval_interval_steps: 25,
  checkpoint_interval_steps: 50,
  max_runtime_minutes: 120,
  device: 'auto',
  allow_cpu_fallback: false,
  max_epochs: null,
  logging_interval_steps: 1,
  sft_completion_only: true,
};

export function formatLoss(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return value.toFixed(4);
}

export function formatThroughput(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return `${new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(value)} tok/s`;
}

export function formatMemoryMb(value: number | null): string {
  if (value === null) return '—';
  return `${new Intl.NumberFormat('en-US').format(value)} MB`;
}

export function formatDeviceTransition(job: {
  requested_device: string;
  assigned_device: string | null;
  device_used: string | null;
}): string {
  const assigned = job.assigned_device ?? 'not assigned';
  const used = job.device_used ?? 'not executed';
  return `${job.requested_device} → ${assigned} → ${used}`;
}
