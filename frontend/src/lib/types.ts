export type ProjectObjective =
  | 'pretraining'
  | 'fine_tuning'
  | 'continued_pretraining'
  | 'experimental';

export type ProjectStatus = 'active' | 'archived';

export interface Project {
  id: string;
  name: string;
  identifier: string;
  description: string;
  objective: ProjectObjective;
  status: ProjectStatus;
  created_at: string;
  updated_at: string;
}

export interface ProjectListResponse {
  items: Project[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateProjectInput {
  name: string;
  identifier: string;
  description: string;
  objective: ProjectObjective;
}

export interface UpdateProjectInput {
  name?: string;
  description?: string;
  objective?: ProjectObjective;
  status?: ProjectStatus;
}

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: string;
  email_verified: boolean;
  created_at: string;
}

export interface AuthResponse {
  user: AuthUser;
  csrf_token: string;
  force_credential_change?: boolean;
}

export interface AuthStateResponse {
  setup_required: boolean;
  authenticated: boolean;
  user: AuthUser | null;
  csrf_token: string | null;
  registration_enabled: boolean;
  email_verification_required: boolean;
}

export interface RegisterResponse {
  verification_required: boolean;
  message: string;
  email: string;
  user: AuthUser | null;
  csrf_token: string | null;
  dev_verification_token: string | null;
}

export interface PasswordResetResponse {
  message: string;
  dev_token: string | null;
}

export interface AuthSession {
  id: string;
  created_at: string;
  expires_at: string;
  last_seen_at: string | null;
  ip_address: string | null;
  user_agent: string | null;
  current: boolean;
}

export interface SessionListResponse {
  sessions: AuthSession[];
}

export interface LocalGpuInfo {
  index: number;
  name: string;
  memory_total_mb: number | null;
  memory_free_mb: number | null;
  memory_used_mb: number | null;
  utilization_percent: number | null;
  driver_version: string | null;
  compute_capability: string | null;
  fp16_supported: boolean | null;
  bf16_supported: boolean | null;
  source: string;
}

export interface HardwareCapabilities {
  fp32: boolean;
  fp16: boolean;
  bf16: boolean;
}

export interface HardwareResponse {
  detected_at: string;
  hostname: string;
  os_name: string;
  architecture: string;
  cpu_model: string;
  cpu_logical_cores: number | null;
  cpu_physical_cores: number | null;
  ram_total_mb: number | null;
  ram_available_mb: number | null;
  disk_total_bytes: number | null;
  disk_free_bytes: number | null;
  storage_used_bytes: number;
  storage_limit_bytes: number;
  torch_installed: boolean;
  torch_version: string | null;
  cuda_available: boolean;
  cuda_version: string | null;
  cuda_device_count: number;
  gpus: LocalGpuInfo[];
  capabilities: HardwareCapabilities;
  message: string;
}

export interface DiagnosticCheck {
  key: string;
  label: string;
  status: 'ok' | 'warning' | 'error' | 'info';
  detail: string;
  action: string | null;
  action_path: string | null;
}

export interface DiagnosticsResponse {
  generated_at: string;
  version: string;
  environment: string;
  overall: 'ok' | 'warning' | 'error';
  checks: DiagnosticCheck[];
}

export interface PublicStatusResponse {
  status: 'ok';
  available: boolean;
  service: string;
  version: string;
}

export interface SecurityAuditResponse {
  generated_at: string;
  version: string;
  environment: string;
  overall: 'ok' | 'warning' | 'error';
  secure: boolean;
  https_enabled: boolean;
  cookie_secure: boolean;
  docs_exposed: boolean;
  insecure_http_allowed: boolean;
  public_url_scheme: string;
  warnings: string[];
  checks: DiagnosticCheck[];
}

export interface DashboardCounts {
  projects_total: number;
  projects_active: number;
  models_total: number;
  datasets_total: number;
  storage_bytes: number;
  active_jobs: number;
  compute_environments: number;
  checkpoints: number;
}

export interface TrainingJobSummary {
  id: string;
  name: string;
  project_id: string;
  project_name: string;
  status: string;
  current_step: number;
  max_steps: number;
}

export interface ComputeEnvironmentSummary {
  id: string;
  name: string;
  provider: string;
  status: 'pending' | 'connected' | 'disconnected' | 'revoked';
}

export interface GpuResourceSummary {
  id: string;
  name: string;
  provider: string;
  memory_total_mb: number;
  utilization_percent: number | null;
}

export interface ExperimentSummary {
  id: string;
  name: string;
  project_id: string;
  project_name: string;
  created_at: string;
}

export interface CheckpointSummary {
  id: string;
  label: string;
  project_id: string;
  project_name: string;
  step: number;
  created_at: string;
}

export interface OverviewResponse {
  generated_at: string;
  counts: DashboardCounts;
  recent_projects: Project[];
  active_jobs: TrainingJobSummary[];
  compute_environments: ComputeEnvironmentSummary[];
  gpu_resources: GpuResourceSummary[];
  recent_experiments: ExperimentSummary[];
  recent_checkpoints: CheckpointSummary[];
}

export interface HealthResponse {
  status: 'ok';
  service: string;
  version: string;
  database: 'ok';
  database_dialect: string;
}

// ---------------------------------------------------------------------------
// Model Studio
// ---------------------------------------------------------------------------

export type ModelSeries = 'U' | 'D' | 'N' | 'custom';
export type ModelStatus = 'active' | 'archived';
export type TokenizerKind = 'bpe' | 'unigram' | 'wordpiece' | 'byte';
export type PositionalEncoding = 'rope' | 'learned';
export type NormKind = 'rmsnorm' | 'layernorm';
export type ActivationKind = 'swiglu' | 'gelu';

export interface TokenizerConfig {
  kind: TokenizerKind;
  vocab_size: number;
}

export interface ModelConfig {
  architecture: 'decoder_only_transformer';
  hidden_size: number;
  num_layers: number;
  attention_heads: number;
  num_kv_heads: number | null;
  feed_forward_size: number;
  context_length: number;
  vocab_size: number;
  positional_encoding: PositionalEncoding;
  norm: NormKind;
  activation: ActivationKind;
  tie_embeddings: boolean;
  bias: boolean;
  dropout: number;
  tokenizer: TokenizerConfig;
}

export interface ParamBreakdown {
  embedding: number;
  attention: number;
  feed_forward: number;
  norm: number;
  output_head: number;
  total: number;
}

export interface ModelVersionSummary {
  id: string;
  version: string;
  param_count: number;
  created_at: string;
}

export interface ModelTokenizerReference {
  id: string;
  name: string;
  identifier: string;
  version: string;
  algorithm: string;
  vocab_size: number;
  actual_vocab_size: number | null;
  artifact_sha256: string | null;
}

export interface ModelVersion {
  id: string;
  model_id: string;
  version: string;
  config: ModelConfig;
  param_count: number;
  param_breakdown: ParamBreakdown;
  tokenizer_id: string | null;
  tokenizer: ModelTokenizerReference | null;
  created_at: string;
}

export interface RegisteredModel {
  id: string;
  project_id: string;
  project_name: string;
  name: string;
  identifier: string;
  series: ModelSeries;
  description: string;
  status: ModelStatus;
  version_count: number;
  latest_version: ModelVersionSummary | null;
  created_at: string;
  updated_at: string;
}

export interface ModelDetail extends RegisteredModel {
  versions: ModelVersion[];
}

export interface ModelListResponse {
  items: RegisteredModel[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateModelInput {
  project_id: string;
  name: string;
  identifier: string;
  series: ModelSeries;
  description: string;
}

export interface UpdateModelInput {
  name?: string;
  description?: string;
  status?: ModelStatus;
}

export interface CreateVersionInput {
  version: string;
  config: ModelConfig;
  tokenizer_id?: string | null;
}

export interface ImportModelInput {
  project_id: string;
  name: string;
  identifier: string;
  series: ModelSeries;
  description: string;
  version: string;
  config: ModelConfig;
  tokenizer_id?: string | null;
}

export interface ModelExport {
  format: 'genesis.model.v1';
  name: string;
  identifier: string;
  series: ModelSeries;
  description: string;
  version: string;
  config: ModelConfig;
}

// ---------------------------------------------------------------------------
// Dataset Manager
// ---------------------------------------------------------------------------

export type DatasetStatus = 'active' | 'archived';
export type DatasetFormat = 'txt' | 'jsonl' | 'csv' | 'json';
export type RecordSplit = 'train' | 'validation' | 'test';

export interface DatasetIssue {
  line: number;
  reason: string;
}

export interface SplitManifest {
  algorithm: 'sha256-bucket-v1';
  seed: number;
  ratios: { train: number; validation: number; test: number };
  counts: { train: number; validation: number; test: number };
  duplicates_excluded: boolean;
  source_sha256: string;
}

export interface DatasetVersion {
  id: string;
  dataset_id: string;
  version: string;
  format: DatasetFormat;
  source_filename: string;
  text_field: string | null;
  notes: string;
  byte_size: number;
  sha256: string;
  encoding: string;
  record_count: number;
  unique_count: number;
  duplicate_count: number;
  malformed_count: number;
  empty_count: number;
  char_count: number;
  token_count: null;
  train_count: number;
  validation_count: number;
  test_count: number;
  issues: DatasetIssue[];
  split: SplitManifest | null;
  split_created_at: string | null;
  created_at: string;
}

export interface DatasetVersionSummary {
  id: string;
  version: string;
  format: DatasetFormat;
  record_count: number;
  duplicate_count: number;
  malformed_count: number;
  has_split: boolean;
  created_at: string;
}

export interface DatasetSummary {
  id: string;
  project_id: string;
  project_name: string;
  name: string;
  identifier: string;
  description: string;
  status: DatasetStatus;
  version_count: number;
  latest_version: DatasetVersionSummary | null;
  created_at: string;
  updated_at: string;
}

export interface DatasetDetail extends DatasetSummary {
  versions: DatasetVersion[];
}

export interface DatasetListResponse {
  items: DatasetSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface DatasetRecordItem {
  record_index: number;
  line_no: number;
  split: RecordSplit | null;
  text: string;
  char_count: number;
  is_duplicate: boolean;
}

export interface DatasetRecordListResponse {
  items: DatasetRecordItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateDatasetInput {
  project_id: string;
  name: string;
  identifier: string;
  description: string;
}

export interface UpdateDatasetInput {
  name?: string;
  description?: string;
  status?: DatasetStatus;
}

export interface ImportVersionInput {
  file: File;
  version: string;
  text_field?: string;
  notes?: string;
}

export interface SplitInput {
  seed: number;
  train_percent: number;
  validation_percent: number;
  test_percent: number;
}

// ---------------------------------------------------------------------------
// Tokenizer Manager
// ---------------------------------------------------------------------------

export type TokenizerAlgorithm = 'bpe' | 'wordpiece' | 'unigram';
export type TokenizerStatus = 'queued' | 'training' | 'ready' | 'failed';
export type TokenizerSource = 'trained' | 'imported';
export type DatasetTokenizationStatus = 'queued' | 'running' | 'completed' | 'failed';

export interface TokenizerSummary {
  id: string;
  project_id: string;
  project_name: string;
  name: string;
  identifier: string;
  version: string;
  algorithm: TokenizerAlgorithm;
  vocab_size: number;
  actual_vocab_size: number | null;
  status: TokenizerStatus;
  source: TokenizerSource;
  special_tokens_count: number;
  created_at: string;
}

export interface TokenizerResponse {
  id: string;
  project_id: string;
  project_name: string;
  name: string;
  identifier: string;
  version: string;
  algorithm: TokenizerAlgorithm;
  vocab_size: number;
  actual_vocab_size: number | null;
  special_tokens: string[];
  normalization: Record<string, unknown>;
  pre_tokenization: Record<string, unknown>;
  decoder: Record<string, unknown>;
  training_config: Record<string, unknown>;
  source: TokenizerSource;
  source_provenance: Record<string, unknown>;
  status: TokenizerStatus;
  artifact_sha256: string | null;
  artifact_size_bytes: number | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface TokenizerVersionSummary {
  id: string;
  version: string;
  status: TokenizerStatus;
  source: TokenizerSource;
  algorithm: TokenizerAlgorithm;
  actual_vocab_size: number | null;
  created_at: string;
}

export interface TokenizerModelAssociation {
  model_id: string;
  model_name: string;
  model_identifier: string;
  version_id: string;
  version: string;
}

export interface TokenizerDatasetAssociation {
  dataset_id: string;
  dataset_name: string;
  dataset_identifier: string;
  version_id: string;
  version: string;
  tokenization_id: string;
  run_number: number;
  status: DatasetTokenizationStatus;
  token_count: number | null;
  document_count: number | null;
  created_at: string;
}

export interface TokenizerDetail extends TokenizerResponse {
  version_history: TokenizerVersionSummary[];
  associated_models: TokenizerModelAssociation[];
  associated_datasets: TokenizerDatasetAssociation[];
  artifact_checksum_valid: boolean | null;
}

export interface TokenizerListResponse {
  items: TokenizerSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface TokenizerEngineInfo {
  algorithm: string;
  engine: string;
  engine_installed: boolean;
  engine_version: string | null;
}

export interface TokenizerCapabilitiesResponse {
  algorithms: TokenizerEngineInfo[];
  normalizers: string[];
  pre_tokenizers: Record<TokenizerAlgorithm, string[]>;
  decoders: Record<TokenizerAlgorithm, string[]>;
  defaults: Record<TokenizerAlgorithm, { normalizer: string; pre_tokenizer: string; decoder: string }>;
  default_special_tokens: Record<TokenizerAlgorithm, string[]>;
  max_tokenizer_file_bytes: number;
  compatible_algorithms: string[];
}

export interface TokenizerTrainInput {
  project_id: string;
  name: string;
  identifier: string;
  version: string;
  algorithm: TokenizerAlgorithm;
  vocab_size: number;
  min_frequency?: number | null;
  special_tokens: string[];
  normalizer: string;
  pre_tokenizer: string;
  decoder: string;
  language_metadata: string[];
  corpus: { dataset_version_id: string; split?: 'train' | 'validation' | 'test' | null; include_duplicates: boolean };
}

export interface TokenizerImportInput {
  file: File;
  project_id: string;
  name: string;
  identifier: string;
  version: string;
  notes?: string;
}

export interface TokenizerInspectResponse {
  text: string;
  token_ids: number[];
  pieces: string[];
  token_count: number;
  decoded: string;
}

export interface TokenizerExportResult {
  blob: Blob;
  sha256: string;
  filename: string;
}

export interface UnexusInspectedFile {
  filename: string;
  exists: boolean;
  valid: boolean;
  compatible: boolean;
  byte_size: number | null;
  sha256: string | null;
  algorithm: string | null;
  vocab_size: number | null;
  issues: string[];
}

export interface UnexusCompatibilityResponse {
  status: 'available' | 'unavailable' | 'incompatible';
  source_configured: boolean;
  compatibility_verified: boolean;
  message: string;
  known_profile: {
    model: string;
    algorithm: string;
    vocab_size: number;
    languages: string[];
    original_corpus: string;
  };
  inspected_files: UnexusInspectedFile[];
  unverified: string[];
  never_modified_originals: boolean;
}

export interface DatasetTokenization {
  id: string;
  dataset_id: string;
  dataset_version_id: string;
  dataset_version: string;
  tokenizer_id: string;
  tokenizer_name: string;
  tokenizer_identifier: string;
  tokenizer_version: string;
  tokenizer_algorithm: TokenizerAlgorithm;
  tokenizer_status: TokenizerStatus;
  run_number: number;
  token_count: number | null;
  document_count: number | null;
  failed_document_count: number | null;
  status: DatasetTokenizationStatus;
  processing_config: Record<string, unknown>;
  result_metadata: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface DatasetTokenizationListResponse {
  items: DatasetTokenization[];
  total: number;
}

// ---------------------------------------------------------------------------
// Dataset Pipeline (M3)
// ---------------------------------------------------------------------------

export type DatasetPipelineStatus =
  | 'queued'
  | 'running'
  | 'cancelling'
  | 'interrupted'
  | 'cancelled'
  | 'completed'
  | 'failed';
export type DuplicatePolicy = 'exclude' | 'include' | 'fail';
export type DocumentPolicy = 'skip' | 'fail';
export type PipelineNormalization = 'none' | 'nfc' | 'nfd' | 'nfkc' | 'nfkd';
export type TruncationPolicy = 'truncate_end' | 'truncate_start' | 'skip' | 'fail';
export type PaddingPolicy = 'none' | 'max_length';
export type DocumentSeparator = 'none' | 'eos';

export interface DatasetPipelineConfig {
  batch_size: number;
  seed: number;
  train_percent: number;
  validation_percent: number;
  test_percent: number;
  duplicate_policy: DuplicatePolicy;
  normalization: PipelineNormalization;
  lowercase: boolean;
  collapse_whitespace: boolean;
  empty_policy: DocumentPolicy;
  invalid_policy: DocumentPolicy;
  error_policy: DocumentPolicy;
  shuffle: boolean;
  shuffle_seed: number;
  sequence_length: number;
  truncation: TruncationPolicy;
  padding: PaddingPolicy;
  packing: boolean;
  document_separator: DocumentSeparator;
  add_bos: boolean;
  add_eos: boolean;
  bos_token: string | null;
  eos_token: string | null;
  pad_token: string | null;
}

export interface PipelineSplitStats {
  documents: number;
  sequences: number;
  tokens: number;
  padded_tokens: number;
  truncated_documents: number;
}

export interface DatasetPipelineArtifact {
  id: string;
  format: string;
  filename: string;
  sha256: string;
  size_bytes: number;
  media_type: string;
  created_at: string;
}

export interface DatasetPipelineRun {
  id: string;
  dataset_id: string;
  dataset_version_id: string;
  dataset_version: string;
  project_id: string;
  tokenizer_id: string;
  tokenizer_name: string;
  tokenizer_identifier: string;
  tokenizer_version: string;
  tokenizer_algorithm: TokenizerAlgorithm;
  job_id: string;
  run_number: number;
  status: DatasetPipelineStatus;
  config_hash: string;
  processing_config: {
    algorithm?: string;
    split_algorithm?: string;
    shuffle_algorithm?: string;
    dataset?: Record<string, unknown>;
    tokenizer?: Record<string, unknown>;
    config?: DatasetPipelineConfig;
  } & Record<string, unknown>;
  batch_size: number;
  sequence_length: number;
  cursor: number;
  selected_documents: number;
  processed_documents: number;
  failed_documents: number;
  remaining_documents: number;
  skipped_duplicate_documents: number;
  processed_batches: number;
  total_batches: number | null;
  progress_percent: number;
  sequence_count: number | null;
  total_tokens: number | null;
  total_padded_tokens: number | null;
  split_stats: Record<RecordSplit, PipelineSplitStats> | null;
  artifact: DatasetPipelineArtifact | null;
  result_metadata: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  cancel_requested: boolean;
  can_cancel: boolean;
  can_resume: boolean;
  attempt_count: number;
  resumed_count: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
}

export interface DatasetPipelineRunListResponse {
  items: DatasetPipelineRun[];
  total: number;
}

export interface PipelineSequence {
  sequence_index: number;
  split: RecordSplit;
  document_ids: number[];
  input_ids: number[];
  attention_mask: number[];
  token_count: number;
  padded_tokens: number;
  truncated: boolean;
}

export interface PipelineSequenceListResponse {
  run_id: string;
  artifact_sha256: string;
  artifact_format: string;
  checksum_valid: boolean;
  split: RecordSplit | null;
  items: PipelineSequence[];
  total: number;
  limit: number;
  offset: number;
}

// ---------------------------------------------------------------------------
// Training Center (M4)
// ---------------------------------------------------------------------------

export type TrainingStrategyKey = 'causal_lm' | 'sft';
export type TrainingStatus =
  | 'queued'
  | 'preparing'
  | 'running'
  | 'validating'
  | 'completed'
  | 'failed'
  | 'cancelling'
  | 'cancelled'
  | 'interrupted';
export type TrainingPrecision = 'fp32' | 'bf16' | 'fp16';
export type CheckpointType = 'full' | 'weights_only';
export type CheckpointTrigger = 'interval' | 'manual' | 'best' | 'final';
export type CheckpointVerificationStatus = 'pending' | 'verified' | 'failed';
export type TrainingLrSchedule = 'cosine' | 'linear' | 'constant';
export type TrainingType =
  | 'pretraining'
  | 'continued_pretraining'
  | 'supervised_fine_tuning'
  | 'experimental';

export interface TrainingConfig {
  training_type: TrainingType;
  optimizer: 'adamw';
  learning_rate: number;
  min_learning_rate: number;
  lr_schedule: TrainingLrSchedule;
  warmup_steps: number;
  max_steps: number;
  weight_decay: number;
  beta1: number;
  beta2: number;
  gradient_clip_norm: number;
  micro_batch_size: number;
  gradient_accumulation_steps: number;
  sequence_length: number;
  precision: TrainingPrecision;
  seed: number;
  eval_interval_steps: number;
  checkpoint_interval_steps: number;
  max_runtime_minutes: number;
  device: string;
  allow_cpu_fallback: boolean;
  max_epochs: number | null;
  logging_interval_steps: number;
  sft_completion_only: boolean;
}

export interface TrainingJobCreate {
  project_id: string;
  model_id: string;
  model_version_id: string;
  dataset_version_id: string;
  pipeline_run_id: string;
  tokenizer_id: string;
  strategy: TrainingStrategyKey;
  config: TrainingConfig;
  experiment_id?: string | null;
  priority?: TrainingPriority;
}

export interface TrainingJob {
  id: string;
  project_id: string;
  model_id: string;
  model_name: string;
  model_identifier: string;
  model_series: string;
  model_version_id: string;
  model_version: string;
  architecture: string;
  dataset_id: string;
  dataset_name: string;
  dataset_identifier: string;
  dataset_version_id: string;
  dataset_version: string;
  pipeline_run_id: string;
  tokenizer_id: string;
  tokenizer_name: string;
  tokenizer_identifier: string;
  tokenizer_version: string;
  tokenizer_algorithm: string;
  job_id: string;
  status: TrainingStatus;
  strategy: TrainingStrategyKey;
  optimizer: string;
  lr_schedule: string;
  config_hash: string;
  sequence_length: number;
  micro_batch_size: number;
  gradient_accumulation_steps: number;
  max_steps: number;
  max_epochs: number | null;
  training_config: TrainingConfig;
  model_configuration: ModelConfig;
  requested_device: string;
  assigned_device: string | null;
  device_used: string | null;
  precision: TrainingPrecision;
  precision_used: TrainingPrecision | null;
  cpu_fallback_used: boolean;
  fallback_reason: string | null;
  current_epoch: number;
  current_step: number;
  tokens_processed: number;
  train_loss: number | null;
  validation_loss: number | null;
  throughput_tokens_per_second: number | null;
  progress_percent: number;
  dataset_summary: Record<string, unknown> | null;
  result_metadata: Record<string, unknown> | null;
  reproducibility: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  error_details: Record<string, unknown> | null;
  dispatch_requested: boolean;
  cancel_requested: boolean;
  can_start: boolean;
  can_cancel: boolean;
  lease_owner: string | null;
  lease_expires_at: string | null;
  heartbeat_at: string | null;
  attempt_count: number;
  experiment_id: string | null;
  priority: TrainingPriority;
  assigned_worker_id: string | null;
  schedule_reason: string | null;
  resource_requirements: Record<string, unknown> | null;
  resumed_from_checkpoint_id: string | null;
  resume_mode: CheckpointType | null;
  checkpoint_requested: boolean;
  checkpoint_request_type: CheckpointType | null;
  can_request_checkpoint: boolean;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface TrainingJobListResponse {
  items: TrainingJob[];
  total: number;
  limit: number;
  offset: number;
}

export interface TrainingMetric {
  id: number;
  kind: 'train' | 'validation';
  step: number;
  epoch: number;
  loss: number;
  learning_rate: number | null;
  grad_norm: number | null;
  tokens_processed: number;
  tokens_per_second: number | null;
  created_at: string;
}

export interface TrainingMetricsResponse {
  job_id: string;
  status: TrainingStatus;
  current_epoch: number;
  current_step: number;
  max_steps: number;
  tokens_processed: number;
  train_loss: number | null;
  validation_loss: number | null;
  throughput_tokens_per_second: number | null;
  items: TrainingMetric[];
  total: number;
}

export interface TrainingJobConfigResponse {
  job_id: string;
  config_hash: string;
  training_config: TrainingConfig;
  model_configuration: ModelConfig;
  model_snapshot: Record<string, unknown>;
  dataset_snapshot: Record<string, unknown>;
  strategy_snapshot: Record<string, unknown>;
  reproducibility: Record<string, unknown> | null;
}

export interface TrainingJobErrorsResponse {
  job_id: string;
  status: TrainingStatus;
  error_code: string | null;
  error_message: string | null;
  error_details: Record<string, unknown> | null;
  current_step: number;
  current_epoch: number;
  finished_at: string | null;
}

export interface Checkpoint {
  id: string;
  project_id: string;
  training_job_id: string;
  model_id: string;
  model_version_id: string;
  checkpoint_type: CheckpointType;
  trigger: CheckpointTrigger;
  is_latest: boolean;
  is_best: boolean;
  pinned: boolean;
  pinned_at: string | null;
  step: number;
  epoch: number;
  tokens_processed: number;
  train_loss: number | null;
  validation_loss: number | null;
  best_validation_loss: number | null;
  config_hash: string;
  strategy: string;
  precision: string;
  device: string;
  resumable: boolean;
  format_version: string;
  contract_version: string;
  manifest_hash: string;
  artifact_sha256: string;
  size_bytes: number;
  weights_sha256: string;
  weights_size_bytes: number;
  state_sha256: string | null;
  state_size_bytes: number | null;
  verification_status: CheckpointVerificationStatus;
  last_verified_at: string | null;
  verification_error: string | null;
  in_use: boolean;
  can_resume: boolean;
  can_load_weights: boolean;
  resume_blockers: string[];
  compatibility_warnings: string[];
  created_at: string;
  updated_at: string;
}

export interface CheckpointDetail extends Checkpoint {
  manifest: Record<string, unknown>;
}

export interface CheckpointListResponse {
  items: Checkpoint[];
  total: number;
  limit: number;
  offset: number;
}

export interface CheckpointStorageResponse {
  used_bytes: number;
  checkpoint_count: number;
  pinned_count: number;
  resumable_count: number;
  latest_count: number;
  failed_verification_count: number;
  by_type: Record<string, { count: number; bytes: number }>;
  limit_bytes: number;
  remaining_bytes: number;
  over_limit: boolean;
  active_resume_references: number;
}

export interface CheckpointResumeInput {
  mode: CheckpointType;
  model_version_id?: string | null;
}

export interface ManualCheckpointRequestResponse {
  training_job_id: string;
  requested: boolean;
  checkpoint_type: CheckpointType;
  message: string;
}

export interface TrainingHardwareDevice {
  device: string;
  kind: string;
  name: string;
  total_memory_mb: number | null;
  free_memory_mb: number | null;
}

export interface TrainingHardware {
  torch_installed: boolean;
  torch_version: string | null;
  cuda_available: boolean;
  cuda_version: string | null;
  cuda_device_count: number;
  devices: TrainingHardwareDevice[];
  message: string;
  hostname: string;
}

export interface TrainingCapabilitiesResponse {
  strategies: Array<{
    key: TrainingStrategyKey | string;
    display_name: string;
    description: string;
    training_type: string;
  }>;
  optimizers: Array<{ key: string; display_name: string; description: string | null }>;
  schedulers: Array<{ key: string; display_name: string; description: string | null }>;
  precisions: Array<{
    key: TrainingPrecision;
    label: string;
    requires_cuda: boolean;
    description: string;
  }>;
  /** Host hardware is operator-only; null for regular users. */
  hardware: TrainingHardware | null;
  torch_installed: boolean | null;
  cuda_available: boolean | null;
  checkpoint_contract_version: string;
  limits: Record<string, number>;
  notes: string[];
}

// ---------------------------------------------------------------------------
// Platform services
// ---------------------------------------------------------------------------

export interface AuditEvent {
  id: string;
  actor_id: string;
  actor_name: string;
  action: string;
  resource_type: string;
  resource_id: string;
  summary: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface AuditListResponse {
  items: AuditEvent[];
  total: number;
  limit: number;
  offset: number;
}

export interface StorageUsage {
  used_bytes: number;
  limit_bytes: number;
  artifacts: number;
  kinds: Record<string, number>;
}

export interface ResourceLimits {
  max_upload_bytes: number;
  max_storage_bytes: number;
  max_dataset_records: number;
  max_record_chars: number;
}

export interface ResourceCounts {
  models: number;
  model_versions: number;
  datasets: number;
  dataset_versions: number;
  dataset_records: number;
  jobs_total: number;
  jobs_active: number;
}

export interface ResourceSummary {
  storage: StorageUsage;
  limits: ResourceLimits;
  counts: ResourceCounts;
}

export type JobState =
  | 'queued'
  | 'preparing'
  | 'running'
  | 'validating'
  | 'cancelling'
  | 'interrupted'
  | 'completed'
  | 'failed'
  | 'cancelled';

export interface JobSummary {
  id: string;
  project_id: string;
  project_name: string;
  kind: string;
  title: string;
  state: JobState;
  params: Record<string, unknown> | null;
  result: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobListResponse {
  items: JobSummary[];
  total: number;
  limit: number;
  offset: number;
}

// ---------------------------------------------------------------------------
// Tutorial
// ---------------------------------------------------------------------------

export type TutorialRequirementKey =
  | 'project'
  | 'model'
  | 'model_version'
  | 'dataset'
  | 'dataset_version'
  | 'dataset_split'
  | 'google_drive';

export interface TutorialProgressItem {
  lesson_id: string;
  completed_at: string;
}

export interface TutorialProgressResponse {
  items: TutorialProgressItem[];
  requirements: Record<TutorialRequirementKey, boolean>;
}

// ---------------------------------------------------------------------------
// GPU Watcher and notifications
// ---------------------------------------------------------------------------

export type ComputeProvider =
  | 'colab'
  | 'kaggle'
  | 'runpod'
  | 'vast_ai'
  | 'lambda_labs'
  | 'paperspace'
  | 'lightning_ai'
  | 'custom'
  | 'local'
  | 'remote_linux';
export type EnvironmentStatus = 'pending' | 'connected' | 'disconnected' | 'revoked';
export type RuntimeStatus = 'unknown' | 'active' | 'terminated';
export type WorkloadKind = 'unknown' | 'idle' | 'genesis_job' | 'external';
export type GpuStatus = 'available' | 'occupied' | 'unknown';

export interface GpuDevice {
  device_index: number;
  name: string;
  memory_total_mb: number;
  memory_used_mb: number | null;
  free_memory_mb: number | null;
  utilization_percent: number | null;
  present: boolean;
  status: GpuStatus;
  last_seen_at: string | null;
}

export interface ComputeWorkload {
  kind: WorkloadKind;
  job_id: string | null;
}

export interface EligibleJob {
  job_id: string;
  title: string;
  project_id: string;
  project_name: string;
  state: string;
  eligible: boolean;
  reasons: string[];
  required_memory_mb: number | null;
  compatible_gpu_indexes: number[];
}

export interface ComputeEnvironment {
  id: string;
  name: string;
  provider: ComputeProvider;
  status: EnvironmentStatus;
  runtime_status: RuntimeStatus;
  workload: ComputeWorkload;
  agent_version: string | null;
  last_heartbeat_at: string | null;
  heartbeat_age_seconds: number | null;
  heartbeat_timeout_seconds: number;
  stale: boolean;
  gpus: GpuDevice[];
  eligible_jobs: EligibleJob[];
  connected_at: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ComputeEnvironmentListResponse {
  items: ComputeEnvironment[];
  total: number;
}

export interface PairingCodeResponse {
  environment: ComputeEnvironment;
  pairing_code: string;
  pairing_expires_at: string;
  pairing_code_ttl_minutes: number;
  message: string;
}

export interface ComputeSummary {
  environments_total: number;
  environments_connected: number;
  environments_disconnected: number;
  environments_pending: number;
  environments_revoked: number;
  gpus_total: number;
  gpus_available: number;
  queued_training_jobs: number;
  eligible_jobs: number;
  generated_at: string;
}

export interface ComputeEvent {
  id: string;
  environment_id: string;
  device_index: number | null;
  event_type: string;
  summary: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface ComputeEventListResponse {
  items: ComputeEvent[];
  total: number;
}

export type NotificationCategory =
  | 'gpu_available'
  | 'gpu_unavailable'
  | 'session_disconnected'
  | 'environment_recovered'
  | 'runtime_terminated'
  | 'job_interrupted'
  | 'job_eligible'
  | 'hardware_changed';

export interface AppNotification {
  id: string;
  environment_id: string | null;
  event_type: string;
  category: NotificationCategory | string;
  title: string;
  body: string;
  severity: 'info' | 'warning' | 'critical' | string;
  resource_type: string | null;
  resource_id: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationListResponse {
  items: AppNotification[];
  total: number;
  unread_count: number;
  limit: number;
  offset: number;
}

export interface NotificationReadAllResponse {
  updated: number;
  unread_count: number;
}

export interface NotificationPreferences {
  gpu_available: boolean;
  gpu_unavailable: boolean;
  session_disconnected: boolean;
  environment_recovered: boolean;
  runtime_terminated: boolean;
  job_interrupted: boolean;
  job_eligible: boolean;
  hardware_changed: boolean;
  updated_at: string | null;
}

export type NotificationPreferenceKey = Exclude<keyof NotificationPreferences, 'updated_at'>;

// ---------------------------------------------------------------------------
// M6 Worker System, Scheduler, Events, Experiments and Evaluations
// ---------------------------------------------------------------------------

export type TrainingPriority = 'low' | 'normal' | 'high';
export type WorkerEnvironment = 'local' | 'remote' | 'server' | 'external';
export type WorkerStatus =
  | 'pending'
  | 'online'
  | 'offline'
  | 'disabled'
  | 'draining'
  | 'revoked';

export interface WorkerGpuInfo {
  index: number;
  name: string;
  memory_total_mb: number;
  memory_used_mb?: number | null;
  utilization_percent?: number | null;
  temperature_c?: number | null;
  cuda_capability?: string | null;
  driver_version?: string | null;
  available: boolean;
}

export interface WorkerGpuAvailable extends WorkerGpuInfo {
  reserved_mb: number;
  free_vram_mb: number;
  reserved: boolean;
  runtime_available: boolean;
}

export interface ResourceReservation {
  id: string;
  worker_id: string;
  training_job_id: string | null;
  evaluation_run_id: string | null;
  task_kind: string;
  resource_type: 'cpu_core' | 'ram_mb' | 'gpu' | 'vram_mb';
  units: number;
  device_index: number | null;
  fencing_token: number;
  status: 'active' | 'released' | 'expired';
  created_at: string;
  released_at: string | null;
  release_reason: string | null;
}

export interface WorkerResponse {
  id: string;
  name: string;
  display_name: string;
  environment: WorkerEnvironment;
  status: WorkerStatus;
  description: string;
  tags: string[];
  enabled: boolean;
  maintenance_mode: boolean;
  heartbeat_fresh: boolean;
  enrollment_expires_at: string | null;
  connection_status: string;
  hardware: {
    os_name: string | null;
    os_version: string | null;
    architecture: string | null;
    cpu_model: string | null;
    cpu_count: number | null;
    ram_total_mb: number | null;
    gpus: WorkerGpuInfo[];
    cuda_available: boolean;
    cuda_version: string | null;
    cuda_capability: string | null;
    torch_installed: boolean;
    torch_version: string | null;
  };
  capabilities: {
    precisions: string[];
    supported_architectures: string[];
    supported_strategies: string[];
    worker_version: string | null;
  };
  resource_utilization: Record<string, unknown> | null;
  current_job_id: string | null;
  current_task_kind: string | null;
  last_heartbeat_at: string | null;
  heartbeat_expires_at: string | null;
  connected_at: string | null;
  created_at: string;
  updated_at: string;
  active_reservations: ResourceReservation[];
  available_resources: {
    cpu_cores: number | null;
    ram_mb: number | null;
    gpus: WorkerGpuAvailable[];
    note: string;
  };
}

export interface WorkerListResponse {
  items: WorkerResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface WorkerEvent {
  id: string;
  worker_id: string | null;
  event_type: string;
  summary: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface WorkerEventListResponse {
  items: WorkerEvent[];
  total: number;
  limit: number;
  offset: number;
}

export interface WorkerEnrollmentResponse {
  worker_id: string;
  name: string;
  status: WorkerStatus;
  enrollment_token: string;
  enrollment_expires_at: string;
  message: string;
}

export interface WorkerPairingCodeResponse {
  worker_id: string;
  name: string;
  status: WorkerStatus;
  enrollment_token: string;
  enrollment_expires_at: string;
  message: string;
}

export interface WorkerRotateResponse {
  worker_id: string;
  worker_token: string;
  token_expires_at: string;
  message: string;
}

export type RemoteJobKind = 'hardware_test' | 'training_smoke';
export type RemoteJobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export interface RemoteJobResponse {
  id: string;
  worker_id: string;
  kind: RemoteJobKind;
  status: RemoteJobStatus;
  progress: number;
  progress_message: string;
  result: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  cancel_requested: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface RemoteJobListResponse {
  items: RemoteJobResponse[];
  total: number;
}

export interface RemoteJobCreateInput {
  kind: RemoteJobKind;
  duration_seconds?: number;
  steps?: number;
  device?: 'auto' | 'cpu' | 'cuda';
}

export interface WorkerCompatibilityItem {
  worker_id: string;
  name: string;
  display_name: string;
  status: WorkerStatus;
  environment: WorkerEnvironment;
  online: boolean;
  compatible: boolean;
  reasons: string[];
  cpu_count: number | null;
  ram_total_mb: number | null;
  ram_free_mb: number | null;
  gpu_count: number;
  vram_total_mb: number | null;
  vram_free_mb: number | null;
  cuda_available: boolean;
  torch_installed: boolean;
  torch_version: string | null;
  worker_version: string | null;
  last_heartbeat_at: string | null;
}

export interface WorkerCompatibilityResponse {
  items: WorkerCompatibilityItem[];
  total: number;
}

export interface AgentReleaseAsset {
  key: string;
  os: string;
  os_label: string;
  arch: string;
  kind: string;
  label: string;
  filename: string;
  description: string;
  requirements: string[];
  install_steps: string[];
  available: boolean;
  size_bytes: number | null;
  sha256: string | null;
  download_url: string | null;
  github_url: string | null;
}

export interface AgentOsSupport {
  os: string;
  os_label: string;
  arch: string;
  support: string;
  details: string;
}

export interface AgentReleaseResponse {
  name: string;
  version: string;
  tag: string;
  released_at: string | null;
  minimum_genesis_version: string | null;
  protocol_version: number;
  changelog: string[];
  notes: string[];
  requirements: string[];
  os_support: AgentOsSupport[];
  release_page: string | null;
  assets: AgentReleaseAsset[];
  available: boolean;
}

export interface WorkerEvaluation {
  worker_id: string;
  name: string;
  display_name: string;
  status: string;
  environment: string;
  eligible: boolean;
  reasons: string[];
  gpu_device: number | null;
  active_jobs: number;
  free_ram_mb: number | null;
  free_cpu_cores: number | null;
}

export interface SchedulerJob {
  training_job_id: string;
  job_id: string;
  model_name: string;
  model_version: string;
  strategy: string;
  status: string;
  priority: TrainingPriority;
  dispatch_requested: boolean;
  queue_position: number | null;
  waiting_seconds: number;
  resource_requirements: Record<string, unknown>;
  assigned_worker_id: string | null;
  schedule_reason: string | null;
  eligible_workers: WorkerEvaluation[];
  rejected_workers: WorkerEvaluation[];
  selection_reason: string | null;
  created_at: string;
}

export interface SchedulerQueueResponse {
  items: SchedulerJob[];
  total: number;
  online_workers: number;
  policy: Record<string, unknown>;
}

export interface SchedulerRunResponse {
  assigned_jobs: number;
  recovery: Record<string, unknown>;
  queue: SchedulerQueueResponse;
}

export interface JobEvent {
  id: number;
  project_id: string | null;
  training_job_id: string | null;
  evaluation_run_id: string | null;
  job_id: string | null;
  worker_id: string | null;
  event_type: string;
  summary: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface JobEventListResponse {
  items: JobEvent[];
  next_cursor: number;
  has_more: boolean;
  limit: number;
}

export type ExperimentStatus = 'active' | 'archived';

export interface Experiment {
  id: string;
  project_id: string;
  project_name: string;
  name: string;
  description: string;
  status: ExperimentStatus;
  training_run_count: number;
  evaluation_run_count: number;
  checkpoint_count: number;
  created_at: string;
  updated_at: string;
}

export interface ExperimentListResponse {
  items: Experiment[];
  total: number;
  limit: number;
  offset: number;
}

export interface ExperimentRunCompareRow {
  training_job_id: string;
  job_id: string;
  model_id: string;
  model_name: string;
  model_version_id: string;
  model_version: string;
  dataset_version_id: string;
  strategy: string;
  status: string;
  priority: string;
  config_hash: string;
  max_steps: number;
  current_step: number;
  current_epoch: number;
  train_loss: number | null;
  validation_loss: number | null;
  tokens_processed: number;
  device_used: string | null;
  precision_used: string | null;
  checkpoint_count: number;
  latest_checkpoint_id: string | null;
  resumed_from_checkpoint_id: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface ExperimentEvaluationRow {
  evaluation_run_id: string;
  name: string;
  status: string;
  split: string;
  checkpoint_id: string | null;
  model_version_id: string;
  dataset_version_id: string;
  metrics: Record<string, unknown> | null;
  created_at: string;
  finished_at: string | null;
}

export interface ExperimentDetail extends Experiment {
  training_jobs: TrainingJob[];
  comparisons: ExperimentRunCompareRow[];
  evaluations: ExperimentEvaluationRow[];
}

export interface ExperimentCompareResponse {
  experiment_id: string;
  name: string;
  training_runs: ExperimentRunCompareRow[];
  evaluations: ExperimentEvaluationRow[];
  metric_keys: string[];
}

export interface ExperimentCreateInput {
  project_id: string;
  name: string;
  description?: string;
}

export type EvaluationStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'interrupted';
export type EvaluationSplit = 'train' | 'validation' | 'test' | 'all';

export interface EvaluationCreateInput {
  project_id: string;
  experiment_id?: string | null;
  name?: string | null;
  model_id: string;
  model_version_id: string;
  checkpoint_id?: string | null;
  dataset_version_id: string;
  pipeline_run_id: string;
  split: EvaluationSplit;
  config: { micro_batch_size: number; max_sequences?: number | null; max_runtime_minutes: number };
}

export interface EvaluationRun {
  id: string;
  project_id: string;
  experiment_id: string | null;
  name: string;
  model_id: string;
  model_name: string;
  model_version_id: string;
  model_version: string;
  checkpoint_id: string | null;
  dataset_id: string;
  dataset_name: string;
  dataset_version_id: string;
  dataset_version: string;
  pipeline_run_id: string;
  tokenizer_id: string;
  job_id: string;
  status: EvaluationStatus;
  split: EvaluationSplit;
  config: Record<string, unknown>;
  config_hash: string;
  checkpoint_snapshot: Record<string, unknown> | null;
  dataset_snapshot: Record<string, unknown>;
  metrics: Record<string, unknown> | null;
  result_metadata: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  error_details: Record<string, unknown> | null;
  lease_owner: string | null;
  lease_expires_at: string | null;
  heartbeat_at: string | null;
  attempt_count: number;
  cancel_requested: boolean;
  can_cancel: boolean;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface EvaluationListResponse {
  items: EvaluationRun[];
  total: number;
  limit: number;
  offset: number;
}

export interface EvaluationCompareRow {
  evaluation_run_id: string;
  name: string;
  model_version_id: string;
  checkpoint_id: string | null;
  dataset_version_id: string;
  split: string;
  status: string;
  metrics: Record<string, unknown> | null;
  created_at: string;
  finished_at: string | null;
}

export interface EvaluationCompareResponse {
  items: EvaluationCompareRow[];
  metric_keys: string[];
}

export interface SourceImportInventoryItem {
  relative_path: string;
  filename: string;
  file_type: string;
  extension: string;
  size_bytes: number;
  sha256: string | null;
  modified_at: string;
  compatibility: string;
  verification_status: string;
  issues: string[];
  metadata: Record<string, unknown>;
}

export interface SourceImportRejectedEntry {
  relative_path: string;
  code: string;
  message: string;
}

export interface ImportArchitecturePreview {
  available?: boolean;
  status?: string;
  compatibility?: string;
  files?: string[];
  issues?: string[];
  warnings?: string[];
  field_sources?: Record<string, string>;
  discrepancies?: Array<{
    field: string;
    source_value: unknown;
    documented_value: unknown;
    difference?: number;
    severity?: string;
    source?: string;
  }>;
  missing_fields?: string[];
  original_config?: Record<string, unknown> | null;
  normalized_config?: Record<string, unknown> | null;
  parameter_count?: number | null;
  expected_parameter_count?: number | null;
  parameter_breakdown?: Record<string, unknown> | null;
}

export interface ImportTokenizerPreview {
  available?: boolean;
  status?: string;
  compatibility?: string;
  algorithm?: string | null;
  vocab_size?: number | null;
  source_file?: string | null;
  source_sha256?: string | null;
  issues?: string[];
  warnings?: string[];
  encode_decode?: {
    verified?: boolean;
    sample?: string;
    token_ids?: number[];
    decoded?: string;
    roundtrip_ok?: boolean;
    roundtrip_ok_ignoring_whitespace_case?: boolean;
    checksum_verified?: boolean;
  } | null;
  raw_sections?: Record<string, unknown>;
  special_tokens?: Record<string, unknown>;
}

export interface ImportDatasetGroupPreview {
  identifier: string;
  version?: string;
  format?: string;
  text_field?: string | null;
  files?: Array<{ relative_path: string; split?: string | null; sha256?: string | null; size_bytes?: number; record_count?: number; malformed_count?: number; empty_count?: number; duplicate_count?: number; issues?: string[] }>;
  record_count?: number;
  duplicate_count?: number;
  malformed_count?: number;
  empty_count?: number;
  token_count?: number | null;
  token_count_method?: string;
  compatibility?: string;
  issues?: string[];
  warnings?: string[];
  splits?: Record<string, number>;
}

export interface ImportDatasetPreview {
  groups?: ImportDatasetGroupPreview[];
  warnings?: string[];
  issues?: string[];
  available?: boolean;
  compatibility?: string;
}

export interface ImportTensorValidation {
  validated?: boolean;
  compatible?: boolean;
  loadable?: boolean;
  expected_tensor_count?: number;
  observed_tensor_count?: number;
  missing_tensors?: string[];
  unexpected_tensors?: string[];
  shape_mismatches?: Array<{ name?: string; tensor?: string; expected?: number[]; observed?: number[]; actual?: number[] }>;
  issues?: string[];
}

export interface ImportWeightEntry {
  relative_path: string;
  sha256?: string | null;
  size_bytes?: number;
  tensor_count?: number | null;
  parameter_count?: number | null;
  loadable?: boolean;
  compatibility?: string;
  referenced_by_checkpoint?: boolean;
  validation?: ImportTensorValidation;
  issues?: string[];
  warnings?: string[];
}

export interface ImportWeightsPreview {
  available?: boolean;
  weights?: ImportWeightEntry[];
  issues?: string[];
  warnings?: string[];
}

export interface ImportCheckpointPlan {
  descriptor_path: string;
  status: string;
  checkpoint_type?: string;
  trigger?: string;
  resumable?: boolean;
  step?: number | null;
  epoch?: number | null;
  tokens_processed?: number | null;
  weights_relative_path?: string | null;
  state_relative_path?: string | null;
  state_tensors_relative_path?: string | null;
  issues?: string[];
  warnings?: string[];
  missing_state_components?: string[];
}

export interface ImportSerializationEntry {
  relative_path: string;
  sha256?: string | null;
  size_bytes?: number;
  format: string;
  safe_structure: boolean;
  can_import_weights?: boolean;
  training_state_recoverable?: boolean;
  tensor_storage_count?: number;
  globals?: string[];
  compatibility?: string;
  issues?: string[];
  warnings?: string[];
}

export interface ImportCheckpointsPreview {
  available?: boolean;
  plans?: ImportCheckpointPlan[];
  serialization_files?: ImportSerializationEntry[];
  issues?: string[];
  warnings?: string[];
}

export interface ImportHistoryPreview {
  available?: boolean;
  status?: string;
  compatibility?: string;
  source_file?: string | null;
  issues?: string[];
  warnings?: string[];
  summary?: Record<string, unknown>;
  metrics?: Array<Record<string, unknown>>;
  checkpoint_history?: Array<Record<string, unknown>>;
  provenance?: Record<string, unknown> | null;
}

export interface ImportComponentPreview {
  available?: boolean;
  status?: string;
  compatibility?: string;
  importable?: boolean;
  issues?: string[];
  warnings?: string[];
}

export interface SourceImportPreview {
  source?: Record<string, unknown>;
  provider?: string;
  project_identifier?: string;
  warnings?: string[];
  components?: Record<string, ImportComponentPreview>;
  architecture?: ImportArchitecturePreview;
  tokenizer?: ImportTokenizerPreview;
  datasets?: ImportDatasetPreview;
  weights?: ImportWeightsPreview;
  checkpoints?: ImportCheckpointsPreview;
  training_history?: ImportHistoryPreview;
  training_config?: Record<string, unknown>;
  documented_profile?: Record<string, unknown> | null;
}

export interface SourceImportReportItem {
  component: string;
  status: string;
  code?: string;
  message?: string;
  resource_id?: string | null;
  issues?: unknown[];
  warnings?: string[];
  [key: string]: unknown;
}

export interface ImportedResourceResponse {
  id: string;
  import_id: string;
  project_id: string;
  provider: string;
  resource_type: string;
  resource_id: string;
  original_project_identifier: string;
  source_directory_id: string;
  source_label: string;
  source_relative_path: string;
  source_sha256: string | null;
  importer_version: string;
  verification_status: string;
  warnings: string[];
  details: Record<string, unknown>;
  created_at: string;
}

export interface SourceImportVerificationItem {
  resource_type: string;
  resource_id: string;
  source_relative_path: string;
  status: string;
  errors: string[];
}

export interface SourceImportVerification {
  verified_at: string;
  ok: boolean;
  checked: number;
  failed: number;
  items: SourceImportVerificationItem[];
  source_unchanged: boolean | null;
  source_errors: string[];
}

export interface SourceImportStage {
  stage: string;
  status: string;
  detail: string;
}

export interface SourceImportReport {
  status?: string;
  importer_version?: string;
  provider?: string;
  project_identifier?: string;
  started_at?: string;
  completed_at?: string;
  selection?: Record<string, unknown>;
  items?: SourceImportReportItem[];
  failed_items?: SourceImportReportItem[];
  resources?: ImportedResourceResponse[];
  stages?: SourceImportStage[];
  verification?: SourceImportVerification;
  compatibility?: Record<string, unknown>;
  warnings?: string[];
  summary?: Record<string, unknown>;
}

export interface SourceImportRecord {
  id: string;
  project_id: string;
  provider: string;
  original_project_identifier: string;
  source_label: string;
  source_directory_id: string;
  source_dir: string;
  source_kind: string;
  importer_version: string;
  status: string;
  inventory: SourceImportInventoryItem[];
  rejected_entries: SourceImportRejectedEntry[];
  preview: SourceImportPreview;
  selection: Record<string, unknown>;
  report: SourceImportReport;
  warnings: string[];
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface SourceImportListResponse {
  items: SourceImportRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface ImportedResourceListResponse {
  items: ImportedResourceResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface SourceStatusResponse {
  source_configured: boolean;
  provider: string;
  source_dir: string | null;
  source_label: string | null;
  source_available: boolean;
  message: string;
}

export interface ProviderProfileResponse {
  provider: string;
  importer_version: string;
  documented_profile: Record<string, unknown> | null;
  supported_dataset_formats: string[];
  parquet_supported: boolean;
  note: string;
}

export interface SourceScanInput {
  project_id: string;
  source_path?: string | null;
  provider?: string;
  project_identifier?: string | null;
}

export interface SourceImportSelectionInput {
  import_architecture?: boolean;
  import_tokenizer?: boolean;
  import_datasets?: boolean;
  import_weights?: boolean;
  import_checkpoints?: boolean;
  import_training_history?: boolean;
  model_name?: string | null;
  model_identifier?: string | null;
  model_version?: string | null;
  dataset_identifiers?: string[] | null;
}

export interface SourceImportExecuteInput {
  confirm: boolean;
  selection?: SourceImportSelectionInput;
}

export interface UnexusProjectView {
  project_id: string;
  project_name: string;
  project_identifier: string;
  source: Record<string, unknown>;
  imports: SourceImportRecord[];
  resources: ImportedResourceResponse[];
  models: Array<Record<string, unknown>>;
  tokenizers: Array<Record<string, unknown>>;
  datasets: Array<Record<string, unknown>>;
  weights: Array<Record<string, unknown>>;
  checkpoints: Array<Record<string, unknown>>;
  training_history: Array<Record<string, unknown>>;
  validation_metrics: Record<string, unknown>;
  provenance: Array<Record<string, unknown>>;
  verification: Record<string, unknown>;
  compatibility_warnings: string[];
  architecture: ImportArchitecturePreview | null;
  tokenizer: ImportTokenizerPreview | null;
  limitations: string[];
}

// ---------------------------------------------------------------------------
// M5: Administration and Google Drive integration
// ---------------------------------------------------------------------------
export interface AdminUser {
  id: string;
  email: string;
  name: string;
  role: string;
  email_verified: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AdminUserListResponse {
  items: AdminUser[];
  total: number;
}

export type DriveItemKind = 'folder' | 'model' | 'tokenizer' | 'config' | 'dataset' | 'other';
export type DriveImportStatus = 'not_imported' | 'imported' | 'failed';

export interface DriveStatus {
  configured: boolean;
  connected: boolean;
  account_email: string | null;
  scope: string | null;
  scope_requested: string;
  redirect_uri: string;
  redirect_uri_https: boolean;
  https_required: boolean;
  missing_config: string[];
  hint: string | null;
  connected_at: string | null;
}

export interface DriveConnectResponse {
  authorization_url: string;
  expires_in_minutes: number;
  scope: string;
}

export interface DriveFileItem {
  id: string;
  name: string;
  kind: DriveItemKind;
  format: string;
  mime_type: string;
  size_bytes: number | null;
  modified_time: string | null;
  is_folder: boolean;
  import_status: DriveImportStatus;
  import_id: string | null;
  imported_resource_type: string | null;
  imported_resource_id: string | null;
}

export interface DriveFileListResponse {
  items: DriveFileItem[];
  folder_id: string | null;
  next_page_token: string | null;
  supported_formats: string[];
  total: number;
}

export interface DriveImportResponse {
  id: string;
  drive_file_id: string;
  file_name: string;
  mime_type: string;
  size_bytes: number | null;
  model_format: string;
  status: 'imported' | 'failed';
  resource_type: string | null;
  resource_id: string | null;
  artifact_sha256: string | null;
  message: string;
  created_at: string;
  updated_at: string;
}

export interface DriveImportListResponse {
  items: DriveImportResponse[];
  total: number;
}
