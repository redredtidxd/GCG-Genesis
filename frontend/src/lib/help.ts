export interface HelpOption {
  name: string;
  description: string;
}

export interface HelpProblem {
  problem: string;
  fix: string;
}

export interface HelpRelated {
  label: string;
  path?: string;
  article?: string;
}

export interface HelpArticle {
  id: string;
  category: HelpCategoryId;
  title: string;
  summary: string;
  keywords: string[];
  what: string;
  why: string;
  when: string;
  prerequisites: string[];
  how: string[];
  options: HelpOption[];
  steps: string[];
  example: string;
  expected: string;
  errors: HelpProblem[];
  related: HelpRelated[];
}

export type HelpCategoryId =
  | 'getting-started'
  | 'accounts'
  | 'develop'
  | 'training'
  | 'checkpoints'
  | 'compute'
  | 'deployment'
  | 'desktop'
  | 'security'
  | 'troubleshooting';

export interface HelpCategory {
  id: HelpCategoryId;
  label: string;
  description: string;
}

export const HELP_CATEGORIES: HelpCategory[] = [
  { id: 'getting-started', label: 'Manual', description: 'The complete platform workflow from first account to trained model.' },
  { id: 'accounts', label: 'Accounts & access', description: 'Registration, sign-in, recovery, verification, sessions, and data rights.' },
  { id: 'develop', label: 'Models, data & imports', description: 'Model Studio, tokenizers, datasets, pipelines, and Import Manager.' },
  { id: 'training', label: 'Training & evaluation', description: 'Pretraining, fine-tuning, every parameter, evaluation, and experiments.' },
  { id: 'checkpoints', label: 'Checkpoints', description: 'Full resumable checkpoints, weights-only, resume, and recovery.' },
  { id: 'compute', label: 'Workers, Colab & servers', description: 'Hardware detection, GPU Watcher, Colab, workers, and scheduling.' },
  { id: 'deployment', label: 'Deployment', description: 'Server installation, HTTPS, database, artifacts, backups, and desktop.' },
  { id: 'desktop', label: 'Desktop app', description: 'Installing Genesis desktop and connecting it to a server.' },
  { id: 'security', label: 'Security & privacy', description: 'Protection, isolation, retention, and what is sent to external compute.' },
  { id: 'troubleshooting', label: 'Troubleshooting', description: 'Common errors, fixes, and glossary.' },
];

export const HELP_ARTICLES: HelpArticle[] = [
  {
    id: 'quick-start',
    category: 'getting-started',
    title: 'Genesis manual: first project to trained model',
    summary: 'The end-to-end workflow across accounts, models, datasets, tokenizers, training, checkpoints, and monitoring.',
    keywords: ['manual', 'quick start', 'workflow', 'overview', 'getting started', 'onboarding'],
    what: 'GCG Genesis is an AI development and training platform. It manages model definitions, datasets, tokenizers, pipeline artifacts, real PyTorch training jobs, checkpoints, evaluations, workers, and external compute.',
    why: 'A single controlled workflow prevents mismatched models, tokenizers, datasets, and checkpoints. Every artifact is versioned, owner-scoped, and verified.',
    when: 'Use this manual the first time you open Genesis and whenever you need the full path through the platform.',
    prerequisites: ['A Genesis account (first-run setup creates the workspace owner).'],
    how: [
      'Account: create or sign in. First-run setup creates the owner. Later accounts register separately and keep isolated data.',
      'Onboarding: open Setup & System and run diagnostics. It verifies the database, storage, local hardware, email, workers, and compute.',
      'Project: create a project in Projects. It groups models, datasets, and jobs.',
      'Model: register a model and an immutable architecture version in Model Studio.',
      'Tokenizer and dataset: import a TXT/JSONL/CSV/JSON dataset, train or import a tokenizer, and run the dataset pipeline to build a verified JSONL training artifact.',
      'Training: open Training Center, create a job, review compatibility, choose parameters, and start it.',
      'Monitor: watch real losses, step progress, throughput, and device usage. Save checkpoints and evaluate results.',
      'Resume and evaluate: resume a job from a full checkpoint, or run an independent evaluation from a checkpoint.',
    ],
    options: [
      { name: 'Setup & System', description: 'Onboarding checklist, real local hardware detection, and diagnostics.' },
      { name: 'Model Studio', description: 'Model families, series, architecture versions, and tokenizer links.' },
      { name: 'Dataset Manager', description: 'Immutable dataset versions, splits, token counts, and pipeline runs.' },
      { name: 'Training Center', description: 'Job creation, live metrics, checkpoints, resume, and errors.' },
      { name: 'Workers / GPU Watcher', description: 'Execution workers and external compute monitoring.' },
      { name: 'Help Center', description: 'This searchable documentation.' },
    ],
    steps: [
      'Sign in and open Setup & System to verify the instance.',
      'Create a project, then a model version.',
      'Import a dataset, train or import a tokenizer, and run the dataset pipeline.',
      'Create and start a training job, then open its metrics and checkpoints.',
      'Save a full checkpoint and resume or evaluate from it.',
    ],
    example: 'A small CPU test: project "Demo", model "Demo LM v0.1" with hidden size 64, a 10-line JSONL dataset, a BPE tokenizer trained on that dataset, a pipeline run with sequence length 32, and a causal LM job for 10 steps.',
    expected: 'The job moves from queued to running to completed, stores real train/validation losses and a full checkpoint, and the checkpoint can be verified and resumed.',
    errors: [
      { problem: 'Training button is disabled', fix: 'Complete every picker: model version, dataset version, completed pipeline artifact, and matching tokenizer.' },
      { problem: 'CUDA not available', fix: 'This machine has no usable CUDA device or the worker has CPU-only PyTorch. Use CPU, connect a GPU worker, or use the Colab monitoring flow.' },
    ],
    related: [
      { label: 'Open Setup & System', path: '/system' },
      { label: 'Training parameters', article: 'training-parameters' },
      { label: 'Checkpoints', article: 'checkpoints' },
    ],
  },
  {
    id: 'accounts',
    category: 'accounts',
    title: 'Accounts, login, password recovery, sessions, and data rights',
    summary: 'Everything about registration, sign-in, verification, active sessions, export, and account deletion.',
    keywords: ['login', 'register', 'signup', 'password', 'forgot', 'reset', 'email verification', 'sessions', 'delete account', 'export'],
    what: 'Genesis accounts use email and a password hashed with Argon2id. Sessions are stored in an HttpOnly cookie with a per-session CSRF token. Each account is the owner of its own isolated projects, models, datasets, jobs, workers, and compute environments.',
    why: 'Account isolation prevents one user from reading or changing another user\'s data. Recovery tokens and verification tokens are single-use, expiring, and stored only as SHA-256 hashes.',
    when: 'Use these flows on first access, when adding collaborators, when a password is forgotten, or when reviewing active sessions and personal data.',
    prerequisites: ['Access to the Genesis URL.', 'For recovery and verification emails: SMTP must be configured by the administrator.'],
    how: [
      'First-run setup creates the workspace owner. Later users register with name, email, and a password of at least 12 characters.',
      'When email delivery is disabled, new accounts are usable immediately. When SMTP or console delivery is configured, the email address must be verified before sign-in.',
      'Password recovery sends a one-time link to the registered email. Unknown emails get the same generic response, so accounts cannot be enumerated.',
      'Settings lists active sessions with client details, lets you revoke one session, or sign out every other session.',
      'Settings can download a JSON export of personal workspace metadata and permanently delete the account.',
    ],
    options: [
      { name: 'Registration enabled', description: 'Controlled by GENESIS_REGISTRATION_ENABLED. Disable it to close public sign-up while keeping existing accounts.' },
      { name: 'Email delivery', description: 'disabled, console (local only), or smtp. Console returns a development token for local testing.' },
      { name: 'Session TTL', description: 'GENESIS_SESSION_TTL_HOURS, default 168 hours (7 days).' },
      { name: 'Password reset TTL', description: 'Default 30 minutes; configured by GENESIS_PASSWORD_RESET_TTL_MINUTES.' },
    ],
    steps: [
      'Open the Genesis URL. If no account exists, complete the owner setup.',
      'To add an account, select Create an account, fill in name, email, and a passphrase of at least 12 characters.',
      'If verification is required, open the email link or paste the token. Request a new email if it expired.',
      'Forgot password: select Forgot password?, enter the email, then paste the token and choose a new password. All sessions are signed out.',
      'Settings → Active sessions: review devices and revoke anything you do not recognize.',
      'Settings → Data and account: download an export, or enter your password and confirm deletion.',
    ],
    example: 'A user forgets their password. They request a link, reset it within 30 minutes, and all old browser sessions stop working immediately. They sign in again with the new password.',
    expected: 'Recovery and verification tokens work once, sessions list shows the current session, export downloads without secrets, and deletion removes the account data.',
    errors: [
      { problem: 'email_delivery_not_configured (503)', fix: 'Ask the administrator to configure SMTP with GENESIS_EMAIL_DELIVERY=smtp and the SMTP variables.' },
      { problem: 'email_not_verified (403)', fix: 'Open the verification link or request a new verification email from the verification screen.' },
      { problem: 'rate_limited (429)', fix: 'Wait for the Retry-After time. Sign-in and recovery requests are throttled.' },
      { problem: 'invalid_reset_token', fix: 'The token was used, expired, or was copied incompletely. Request a new one.' },
    ],
    related: [
      { label: 'Open Settings', path: '/settings' },
      { label: 'Security and privacy', article: 'security' },
    ],
  },
  {
    id: 'models-data',
    category: 'develop',
    title: 'Models, tokenizers, datasets, and pipeline artifacts',
    summary: 'Create a model version, prepare a tokenizer and dataset, and build a verified training artifact.',
    keywords: ['model studio', 'architecture', 'series', 'tokenizer', 'dataset', 'split', 'pipeline', 'jsonl'],
    what: 'Model Studio stores model families and immutable architecture versions. Tokenizers are trained or imported as immutable versions. Dataset Manager stores immutable dataset versions, real statistics, splits, tokenizer counts, and pipeline runs.',
    why: 'Training checks the model architecture, tokenizer algorithm and vocabulary, and dataset pipeline artifact checksum before running. Versioned components guarantee reproducibility.',
    when: 'Before any training run, and whenever data or architecture changes.',
    prerequisites: ['A project.', 'A dataset file in UTF-8 (TXT, JSONL/NDJSON, CSV, or JSON).'],
    how: [
      'Model Studio: create a model (U-Series original, D-Series derived, N-Series combined, or custom) and add a version with architecture, context length, vocabulary, and tokenizer kind.',
      'Datasets: create a collection and import a version. Review records, duplicates, malformed rows, and issues.',
      'Tokenizer: train BPE/WordPiece/Unigram on a dataset version or import a tokenizer.json. Inspect real encode/decode output.',
      'Dataset pipeline: choose tokenizer, sequence length, split ratios, duplicate and truncation policy, packing, and special tokens. Run it and wait for a verified JSONL artifact.',
    ],
    options: [
      { name: 'Architecture', description: 'Decoder-only Transformer: hidden size, layers, attention heads, KV heads, feed-forward size, context length, vocabulary, RoPE/learned positions, RMSNorm/LayerNorm, SwiGLU/GELU, tied embeddings, bias, dropout.' },
      { name: 'Splits', description: 'Deterministic sha256-bucket-v1 train/validation/test assignment. Source records are never modified.' },
      { name: 'Packing', description: 'Greedy packing of multiple documents into one sequence; packed sequences never mix dataset splits.' },
      { name: 'Duplicate policy', description: 'exclude, include, or fail during pipeline processing.' },
    ],
    steps: [
      'Create a project and open Model Studio.',
      'Register a model and add a version whose vocabulary matches the tokenizer.',
      'Open Dataset Manager, create a dataset, and import a data file.',
      'Open Tokenizers, train or import a tokenizer for the same project.',
      'Open the dataset version, run the pipeline to completion, and confirm sequence and token totals.',
    ],
    example: 'A JSONL file with 1,000 paragraphs is imported as v1. A BPE tokenizer with vocabulary 512 is trained on it. A pipeline run with sequence length 128 and packing produces train/validation/test sequences with real token IDs.',
    expected: 'The pipeline run status is completed, its artifact checksum is verified, and its tokenizer matches the model version.',
    errors: [
      { problem: 'Tokenizer vocabulary mismatch', fix: 'Create a model version with vocabulary equal to the tokenizer actual vocabulary, or choose the matching tokenizer.' },
      { problem: 'Pipeline run failed', fix: 'Open the run errors. Check special tokens exist in the tokenizer, sequence length, and dataset format.' },
      { problem: 'SFT requires labels', fix: 'Use an artifact with aligned labels or prompt_length, or train with causal_lm for plain text.' },
    ],
    related: [
      { label: 'Open Model Studio', path: '/model-studio' },
      { label: 'Open Dataset Manager', path: '/datasets' },
      { label: 'Open Tokenizers', path: '/tokenizers' },
    ],
  },
  {
    id: 'training-types',
    category: 'training',
    title: 'Training types: pretraining, fine-tuning, continued pretraining, and resume',
    summary: 'Choose the right modality and understand exactly what the engine executes.',
    keywords: ['pretraining', 'fine-tuning', 'sft', 'continued pretraining', 'resume', 'strategy', 'causal lm'],
    what: 'The Training Engine executes real PyTorch training on worker processes. The registered strategies are causal_lm (next-token prediction) and sft (supervised fine-tuning with explicit labels or prompt_length).',
    why: 'Each modality has different data requirements and objectives. Separating them prevents accidentally training prompt tokens or claiming a modality the engine cannot execute.',
    when: 'Before creating a job. For plain text corpora use pretraining with causal_lm. For instruction or completion data with labels use SFT. Continued pretraining starts from existing weights (or a checkpoint) on new domain text.',
    prerequisites: ['A model version, tokenizer version, dataset version, and completed pipeline artifact that match each other.'],
    how: [
      'Pretraining from scratch: strategy causal_lm with training_type pretraining. Weights start from deterministic model initialization with the configured seed.',
      'Continued pretraining: create a run from existing compatible weights or resume a full checkpoint, then apply causal_lm on new domain data.',
      'Fine-tuning: strategy sft with training_type supervised_fine_tuning. The pipeline artifact must carry labels aligned to input_ids or prompt_length; completion-only mode ignores prompt tokens.',
      'Resume: full resumable checkpoints restore model, optimizer, scheduler, scaler, RNG, progress, gradient accumulation position, and dataset cursor.',
    ],
    options: [
      { name: 'Strategy: causal_lm', description: 'Shifts labels by one token; ignores padding and -100 positions. Always pretraining.' },
      { name: 'Strategy: sft', description: 'Trains only explicit label positions. Completion-only mode requires aligned labels or prompt_length.' },
      { name: 'Resume from checkpoint', description: 'Creates a new queued job that continues from a verified full checkpoint with the same configuration.' },
    ],
    steps: [
      'Open Training Center and select New training job.',
      'Pick project, model, model version, dataset version, completed pipeline artifact, and matching tokenizer.',
      'Choose strategy and review the compatibility check.',
      'Set parameters, precision, and device, then queue the job.',
      'Press Start training and supervise progress, metrics, and checkpoints.',
    ],
    example: 'Pretraining: 200 steps on a 10 MB text corpus with causal_lm. Fine-tuning: 50 steps on instruction JSONL with sft and completion-only labels.',
    expected: 'The job records the exact strategy and training type, verifies artifacts before starting, and stores only real metrics produced during execution.',
    errors: [
      { problem: 'training_sft_labels_missing', fix: 'Use an artifact with aligned labels or prompt_length, or switch to causal_lm.' },
      { problem: 'Checkpoint incompatible for resume', fix: 'Resume requires the same model version, pipeline artifact, tokenizer, strategy, precision, device, and configuration hash.' },
    ],
    related: [
      { label: 'Open Training Center', path: '/training' },
      { label: 'Training parameters', article: 'training-parameters' },
      { label: 'Checkpoints', article: 'checkpoints' },
    ],
  },
  {
    id: 'training-parameters',
    category: 'training',
    title: 'Every training parameter explained',
    summary: 'Gradient accumulation, batch size, learning rate, optimizer, precision, clipping, intervals, seed, and more with examples.',
    keywords: ['gradient accumulation', 'batch size', 'learning rate', 'scheduler', 'adamw', 'weight decay', 'precision', 'fp16', 'bf16', 'clip', 'checkpoint interval', 'seed', 'parameters'],
    what: 'Training parameters control how the optimizer sees data, updates weights, schedules learning rate, checks validation, and saves checkpoints. Only options the engine can execute are shown.',
    why: 'Most failures and poor results come from incompatible or misunderstood settings. These explanations help you choose safe values for your hardware and dataset.',
    when: 'When creating or resuming any training job.',
    prerequisites: ['A compatible model, tokenizer, and pipeline artifact. Hardware information is shown from real detection.'],
    how: [
      'Micro-batch size is how many sequences run through the model at once. It is limited by device memory.',
      'Gradient accumulation splits one optimizer step across several micro-batches. Effective batch = micro-batch × accumulation; optimizer steps happen after the configured number of micro-batches.',
      'Learning rate controls update size. Too high diverges; too low learns slowly. Warmup ramps it up and the schedule decays toward the minimum learning rate.',
      'AdamW is the optimizer. Beta 1 and beta 2 control momentum and variance decay. Weight decay adds regularization.',
      'Gradient clipping limits the global gradient norm to avoid explosive updates. 0 disables clipping.',
      'Precision: FP32 is full precision. BF16 and FP16 are mixed precision with FP32 master weights. FP16 requires CUDA and uses gradient scaling.',
      'Sequence length is fixed by the pipeline artifact. Seed controls initialization and shuffling.',
      'Validation interval runs evaluation without updating weights. Checkpoint interval requests durable saves at safe optimizer-step boundaries.',
    ],
    options: [
      { name: 'Micro-batch size', description: 'Sequences per forward/backward pass. Try 1-8 on small GPUs or CPU.' },
      { name: 'Gradient accumulation', description: 'Number of micro-batches per optimizer step. Example: micro-batch 4 × accumulation 8 = effective batch 32. Memory stays at micro-batch 4 while the update sees 32 sequences. Doubling it halves optimizer steps for the same data and usually stabilizes updates.' },
      { name: 'Learning rate', description: 'Peak learning rate. Common small-transformer range: 1e-4 to 1e-3. Must be greater than 0.' },
      { name: 'Minimum learning rate', description: 'Floor for cosine or linear decay. Must not exceed the learning rate.' },
      { name: 'LR schedule', description: 'cosine, linear, or constant after warmup. Controls how the rate decays over steps.' },
      { name: 'Warmup steps', description: 'Steps used to ramp the rate from near zero to the peak. Cannot exceed max steps.' },
      { name: 'Max steps', description: 'Total optimizer steps for the job. Resume continues remaining steps.' },
      { name: 'Max epochs', description: 'Optional cap on passes over the dataset. Empty means no epoch cap.' },
      { name: 'Weight decay', description: 'Regularization toward small weights, 0 to 1. Typical 0.01-0.1.' },
      { name: 'Beta 1 / Beta 2', description: 'AdamW exponential decay rates for first and second moments, typically 0.9 and 0.95-0.999.' },
      { name: 'Gradient clip norm', description: 'Global norm cap. 1.0 is a common choice; 0 disables clipping.' },
      { name: 'Precision', description: 'FP32 always works. BF16 requires supported hardware for useful speed. FP16 requires CUDA; CPU or unsupported devices are rejected instead of silently changed.' },
      { name: 'Device', description: 'auto, cpu, or a specific cuda:N detected on the worker. allow_cpu_fallback records an explicit fallback instead of hiding it.' },
      { name: 'Validation interval', description: 'Steps between validation passes. Validation never updates weights.' },
      { name: 'Checkpoint interval', description: 'Steps between automatic durable checkpoint saves. Full checkpoints are resumable.' },
      { name: 'Logging interval', description: 'Steps between persisted metric rows.' },
      { name: 'Seed', description: 'Integer used for deterministic initialization and data ordering.' },
      { name: 'Sequence length', description: 'Must equal the pipeline artifact sequence length and fit within the model context length.' },
      { name: 'Max runtime minutes', description: 'Hard limit enforced by the worker. The job stops safely when reached.' },
    ],
    steps: [
      'Set sequence length from the pipeline artifact (filled automatically).',
      'Choose micro-batch size that fits device memory. Example: 4 on 8 GB VRAM, 1 on CPU.',
      'Set gradient accumulation to reach the effective batch. Example: effective 32 with micro-batch 4 needs accumulation 8.',
      'Pick learning rate, schedule, warmup, max steps, and weight decay.',
      'Choose precision supported by the selected device.',
      'Set validation, checkpoint, and logging intervals, then review and queue.',
    ],
    example: 'Micro-batch 4, accumulation 8, effective batch 32. With sequence length 512, one micro-batch has 4 × 512 = 2,048 tokens; one optimizer step processes 8 × 2,048 = 16,384 tokens. Doubling accumulation keeps memory the same and processes 32,768 tokens per update.',
    expected: 'The job starts with the exact validated configuration. Metrics show loss decreasing and real tokens per second for the selected device.',
    errors: [
      { problem: 'FP16 rejected on CPU', fix: 'Use FP32 or BF16 on CPU, or choose a CUDA device for FP16.' },
      { problem: 'CUDA unavailable', fix: 'Select cpu or enable explicit CPU fallback. The fallback is recorded and shown in the job.' },
      { problem: 'Out of memory', fix: 'Lower micro-batch size, lower sequence length in the pipeline run, or use BF16 / a GPU with more memory.' },
      { problem: 'Sequence length mismatch', fix: 'Use the same length as the completed pipeline artifact or build a new pipeline run.' },
    ],
    related: [
      { label: 'Open Training Center', path: '/training' },
      { label: 'Training types', article: 'training-types' },
      { label: 'Checkpoints', article: 'checkpoints' },
    ],
  },
  {
    id: 'checkpoints',
    category: 'checkpoints',
    title: 'Checkpoints: save, verify, resume, and recover',
    summary: 'Full resumable checkpoints versus weights-only, how to resume, and what happens when a checkpoint is damaged.',
    keywords: ['checkpoint', 'resume', 'weights only', 'full state', 'recovery', 'corrupted', 'pin', 'retention'],
    what: 'A Genesis checkpoint is a verified ZIP archive (.gckpt) stored in the Artifact Store. A full checkpoint contains model weights, optimizer, scheduler, scaler, RNG states, progress, gradient accumulation position, dataset cursor, and training/config snapshots. A weights-only checkpoint contains model weights and metadata but no training state.',
    why: 'Full checkpoints allow exact continuation without repeating or skipping data. Weights-only checkpoints are for inference or fresh fine-tuning. Verification detects corrupted or modified files.',
    when: 'Save at intervals, before long runs, before pausing, and after validating improvements. Resume a stopped or interrupted job only from a verified full checkpoint.',
    prerequisites: ['A training job. For resume: the original job terminal, compatible model version, tokenizer, pipeline artifact, strategy, precision, device, and configuration.'],
    how: [
      'Automatic checkpoints are created at checkpoint_interval_steps. A final checkpoint is written at safe boundaries on completion.',
      'Manual checkpoints can be requested on a running job and are created at the next safe optimizer-step boundary.',
      'Verify checks the archive checksum, manifest, required members, and sizes. Modified or corrupt files are marked failed.',
      'Resume creates a new queued job from a verified full checkpoint with remaining steps. Weights-only checkpoints create a step-0 job and never claim progress restoration.',
      'Pin protects a checkpoint from automatic retention cleanup. In-use checkpoints cannot be deleted.',
    ],
    options: [
      { name: 'Full checkpoint', description: 'Resumable. Restores exact training state, including dataset cursor and RNG.' },
      { name: 'Weights-only', description: 'Weights for compatibility checks or fresh runs. Not resumable.' },
      { name: 'Triggers', description: 'interval, manual, best, final. Imported source "latest" maps explicitly to final.' },
      { name: 'Retention', description: 'Configurable keep-latest, keep-best, and keep-manual policies. Pinned and in-use checkpoints are protected.' },
    ],
    steps: [
      'Open Training Center and select a job to view its checkpoints.',
      'Confirm integrity with Verify. The type and trigger badges show whether it is resumable.',
      'Pin important checkpoints before long runs.',
      'Use Resume on a verified full checkpoint; configure the resumed job if needed, then start it.',
      'If a checkpoint is corrupt, restore from another verified checkpoint or restart from scratch.',
    ],
    example: 'A job is cancelled at step 120 of 200. Its latest full checkpoint at step 100 is verified. Resume creates a new job starting at step 100 and continues for 100 remaining steps with optimizer and RNG state restored.',
    expected: 'Verification succeeds with matching checksums, resumed job starts from the saved step, and corrupted archives are rejected with explicit errors.',
    errors: [
      { problem: 'checkpoint_not_resumable', fix: 'Choose a verified full checkpoint. Weights-only checkpoints cannot restore progress.' },
      { problem: 'Checksum mismatch / corrupted checkpoint', fix: 'The file changed or was damaged. Delete it and use another verified checkpoint.' },
      { problem: 'Resume blockers (model/tokenizer/config mismatch)', fix: 'Use the exact same model version, pipeline artifact, tokenizer, strategy, precision, device, and configuration as the source job.' },
    ],
    related: [
      { label: 'Open Training Center', path: '/training' },
      { label: 'Training types', article: 'training-types' },
      { label: 'Troubleshooting', article: 'troubleshooting' },
    ],
  },
  {
    id: 'evaluations-experiments',
    category: 'training',
    title: 'Evaluations and experiment comparison',
    summary: 'Run independent evaluations from checkpoints and compare runs inside experiments.',
    keywords: ['evaluation', 'experiment', 'compare', 'metrics', 'perplexity', 'loss'],
    what: 'Evaluations run a verified checkpoint against a dataset artifact without updating weights and store real metrics. Experiments group training runs and evaluations for comparison.',
    why: 'Comparing runs on the same data shows which configuration improved results instead of relying on one training loss curve.',
    when: 'After a checkpoint exists and when testing multiple hyperparameter or data choices.',
    prerequisites: ['At least one verified checkpoint and a compatible evaluation dataset/tokenizer.'],
    how: [
      'Open Experiments, create an experiment, and attach training jobs.',
      'Open Evaluations, create an evaluation from a checkpoint and compatible data artifact.',
      'Start the evaluation and monitor status and metrics until completed.',
      'Use Compare to view stored real metrics side by side.',
    ],
    options: [
      { name: 'Experiment status', description: 'Track planned, active, completed, or archived work.' },
      { name: 'Evaluation metrics', description: 'Only metrics computed by the evaluation worker are stored; nothing is estimated.' },
    ],
    steps: [
      'Create an experiment in Experiments.',
      'Attach the completed training jobs you want to compare.',
      'Create and start an evaluation for a checkpoint.',
      'Open the comparison table and review metrics.',
    ],
    example: 'Compare two learning rates (1e-4 and 5e-4) by attaching both runs to an experiment and evaluating their final checkpoints on the same validation artifact.',
    expected: 'Both runs and evaluations appear with real losses and metrics, and comparisons use stored values only.',
    errors: [
      { problem: 'No completed checkpoints', fix: 'Run training first and verify a checkpoint exists.' },
      { problem: 'Evaluation failed', fix: 'Open the evaluation errors. Check the checkpoint, dataset artifact, and worker availability.' },
    ],
    related: [
      { label: 'Open Experiments', path: '/experiments' },
      { label: 'Open Evaluations', path: '/evaluations' },
      { label: 'Checkpoints', article: 'checkpoints' },
    ],
  },
  {
    id: 'workers',
    category: 'compute',
    title: 'Workers: local and remote execution',
    summary: 'What workers are, how to register one, check its connection, assign jobs, and fix problems.',
    keywords: ['worker', 'local', 'remote', 'enroll', 'heartbeat', 'scheduler', 'drain', 'rotate', 'offline'],
    what: 'A worker is a process that claims assigned training or evaluation jobs, heartbeats its capabilities and utilization, and executes jobs with PyTorch. Local workers share the machine; remote workers run on another server using the same database and artifact root.',
    why: 'Workers isolate heavy training from the API, enforce leases and cancellation, detect offline nodes, and let you route jobs to the right hardware.',
    when: 'When you need durable execution, multiple jobs, GPU machines, or remote servers. Without workers, inline execution runs jobs in the API process when enabled.',
    prerequisites: ['Backend with worker extra installed where the worker runs.', 'Same GENESIS_DATABASE_URL and GENESIS_ARTIFACT_ROOT on API and worker (or shared storage/network mounts for a remote worker).'],
    how: [
      'Open Workers, register a worker (local Linux/Windows or remote), and copy the one-time enrollment token.',
      'On the worker machine run python -m app.worker.worker --api-url <url> --enrollment-token <token>. It exchanges the token for a worker credential.',
      'The worker sends heartbeats with CPU, RAM, GPU, PyTorch, precision, and architecture capabilities.',
      'In Scheduler or Training Center, start a job. The scheduler assigns it to a compatible online worker; the worker claims it with a fenced lease.',
      'Use Rotate credentials to invalidate old tokens, Drain for maintenance without killing active jobs, Disable to block new jobs, and Revoke for emergencies.',
    ],
    options: [
      { name: 'Local worker', description: 'Runs on the same machine as the backend. Needs direct database and artifact access.' },
      { name: 'Remote worker', description: 'Runs on another machine over a trusted network/VPN with shared database and artifact storage. It never receives an owner browser session.' },
      { name: 'Heartbeat timeout', description: 'Default 45 seconds. Missing heartbeats mark a worker offline and expire reservations.' },
      { name: 'Maintenance / drain', description: 'Stops new assignments while active jobs continue.' },
    ],
    steps: [
      'Open Workers and select Register worker.',
      'Install the backend worker dependencies on the target machine and configure database and artifact storage.',
      'Run the worker command with the one-time enrollment token.',
      'Confirm status Online, hardware capabilities, and last heartbeat in Workers.',
      'Create and start a training job; confirm it is assigned and running on that worker.',
    ],
    example: 'A Linux GPU server runs the worker daemon with a shared PostgreSQL database and NFS artifact mount. The worker reports a CUDA GPU; Training Center schedules a BF16 job to it and shows the lease owner.',
    expected: 'Worker shows online with real capabilities, jobs run only on compatible workers, and disconnect/reconnect is visible in worker events.',
    errors: [
      { problem: 'Enrollment token invalid or expired', fix: 'Issue a new enrollment token in Workers. Tokens are one-time and expire.' },
      { problem: 'Worker offline after a job starts', fix: 'Check heartbeat timeout, network, and worker logs. Stale leases are reconciled to interrupted and reservations released.' },
      { problem: 'Job stays queued', fix: 'Open Scheduler; read the explicit schedule reason. Usually no compatible online worker, CUDA required, or maintenance mode.' },
      { problem: 'Worker cannot see artifacts', fix: 'Use shared artifact storage with the same path or mount, and confirm the worker extra is installed.' },
    ],
    related: [
      { label: 'Open Workers', path: '/workers' },
      { label: 'Open Scheduler', path: '/scheduler' },
      { label: 'Deployment', article: 'deployment' },
    ],
  },
  {
    id: 'colab',
    category: 'compute',
    title: 'Google Colab connection and GPU monitoring',
    summary: 'Register a Colab environment, pair the official agent, verify hardware, and understand current limits.',
    keywords: ['colab', 'google', 'gpu', 'pairing', 'agent', 'notebook', 'hardware', 'monitoring'],
    what: 'Genesis includes an official, user-initiated Colab agent. It runs only inside your own Colab account, pairs with a one-time code, reports GPU hardware and utilization, and sends heartbeats. Genesis does not automate Google login, launch runtimes, inspect account data, or open inbound shell access.',
    why: 'Google does not provide a public API to fully control Colab runtimes. The authorized and reliable path is a notebook you start yourself with a pairing code.',
    when: 'When you want visibility of a Colab GPU in Genesis and want Genesis to detect its capabilities and availability.',
    prerequisites: ['A Google account and a Colab notebook.', 'A public or reachable HTTPS URL for Genesis (or a tunneling URL) so Colab can reach the API.'],
    how: [
      'Open GPU Watcher (Compute), select Add environment, choose Google Colab, and copy the one-time pairing code.',
      'Open agent/colab_genesis_agent.ipynb in your own Colab notebook and set GENESIS_API_URL to the reachable Genesis URL.',
      'Run the cells and enter the pairing code when prompted. The notebook runs the official stdlib-only agent.',
      'Genesis shows the environment Connected after heartbeats arrive, with real GPU name, VRAM, driver, and utilization.',
      'Stop the cell or close the runtime to disconnect. After the heartbeat timeout the environment becomes disconnected and GPUs show Unknown.',
    ],
    options: [
      { name: 'Pairing code', description: 'One-time code valid for 10 minutes by default, stored hashed on the server.' },
      { name: 'Agent token', description: 'Temporary in-memory bearer token (60 minutes default). Never stored on disk by the agent.' },
      { name: 'Workload declaration', description: 'The monitoring agent reports idle or unknown; it never starts or accepts training jobs.' },
      { name: 'GPU availability', description: 'Available only when connected, active, idle, utilization <= 10%, and used memory <= 10%. Otherwise occupied or unknown.' },
    ],
    steps: [
      'Start Genesis and make it reachable from Colab.',
      'Create a Colab compute environment in GPU Watcher and copy the pairing code.',
      'Open the notebook in your own Colab account, set the URL, and run the agent cell.',
      'Verify the environment shows Connected and the assigned GPU is detected.',
      'Use Training Center on a registered worker for actual training; use GPU Watcher to monitor Colab hardware.',
    ],
    example: 'A Colab T4 runtime reports 15,360 MB VRAM. Genesis shows the connected environment and GPU data in GPU Watcher. Stopping the cell marks it disconnected after 45 seconds.',
    expected: 'Connected environment with real GPU data, disconnect detected on stop, revoked or expired tokens rejected, and no automatic job execution.',
    errors: [
      { problem: 'Pairing fails from Colab', fix: 'Confirm the Genesis URL is reachable from Colab (HTTPS or public tunnel) and the code was not expired or reused.' },
      { problem: 'No GPU reported', fix: 'The Colab runtime has no GPU assigned, or nvidia-smi is unavailable. Choose a GPU runtime in Colab.' },
      { problem: 'Environment disconnected', fix: 'The notebook cell stopped or slept. Re-run the agent with a new pairing code.' },
    ],
    related: [
      { label: 'Open GPU Watcher', path: '/compute' },
      { label: 'Workers', article: 'workers' },
      { label: 'Deployment', article: 'deployment' },
    ],
  },
  {
    id: 'deployment',
    category: 'deployment',
    title: 'Server deployment, HTTPS, persistence, backups, and upgrades',
    summary: 'Run Genesis on a server, expose it securely, persist data, and recover after restart.',
    keywords: ['server', 'deployment', 'https', 'caddy', 'nginx', 'postgresql', 'backup', 'systemd', 'environment', 'docker', 'remote'],
    what: 'Genesis runs as a FastAPI backend, a built Vite frontend, an optional worker process, a database (SQLite or PostgreSQL), and an artifact folder. A reverse proxy such as Caddy terminates HTTPS and serves the frontend and API on one origin.',
    why: 'Remote access needs HTTPS, secure cookies, restrictive CORS, persistent storage, and backups. Separating workers from the API keeps training isolated.',
    when: 'When installing Genesis on a VPS or home server, exposing it to browsers or the desktop app, or moving from local use to real operations.',
    prerequisites: ['A Linux server with Python 3.11+, Node 20+ for building, domain or reachable IP, open ports 80/443, and a database choice.'],
    how: [
      'Backend: install dependencies (uv sync --extra worker for training), set GENESIS_ENVIRONMENT=production, GENESIS_COOKIE_SECURE=true, GENESIS_ALLOWED_ORIGINS=https://your.domain, GENESIS_ALLOWED_HOSTS=your.domain, and a strong database URL.',
      'Frontend: run npm ci && npm run build and serve dist/ behind the proxy; proxy /api to the backend and route WebSockets.',
      'Database: PostgreSQL recommended for multi-worker use. Alembic migrations run automatically or with alembic upgrade head; verify with alembic check.',
      'Artifacts: set GENESIS_ARTIFACT_ROOT to persistent storage. Workers must see the same store (same host or shared mount).',
      'HTTPS: put Caddy or nginx in front, forward headers, and keep the backend listening on 127.0.0.1.',
      'Backups: use python -m app.ops.backup to create and verify database + artifact backups, and test restore regularly.',
      'Panel v1 integration: see the docs and genesis/ folder for systemd units, proxy files, and scripts.',
    ],
    options: [
      { name: 'GENESIS_ENVIRONMENT', description: 'development, test, or production. Production requires secure cookies and hides API docs by default.' },
      { name: 'GENESIS_DATABASE_URL', description: 'sqlite:///path or postgresql+psycopg://user:pass@host/db.' },
      { name: 'GENESIS_ARTIFACT_ROOT', description: 'Persistent folder for datasets, tokenizers, pipeline artifacts, and checkpoints.' },
      { name: 'GENESIS_ALLOWED_ORIGINS', description: 'Comma-separated browser origins allowed to send data-changing requests.' },
      { name: 'GENESIS_TRAINING_INLINE_EXECUTION', description: 'true runs jobs in the API when no workers exist; false requires workers.' },
      { name: 'GENESIS_SMTP_*', description: 'SMTP host, port, username, password, sender, and STARTTLS for recovery and verification emails.' },
    ],
    steps: [
      'Copy backend/.env.example to backend/.env and fill production values and secrets.',
      'Install backend dependencies and build the frontend.',
      'Run migrations and start the API behind the reverse proxy.',
      'Register a worker if you want isolated training and start it on each compute node.',
      'Create a backup, restart the services, and confirm data and sessions persist.',
      'Verify /api/v1/health, HTTPS certificate, secure cookie, and file upload.',
    ],
    example: 'Caddy serves https://genesis.example.com: static dist/ for pages, /api/* to 127.0.0.1:8000, and /api/v1/ws to the same backend with WebSocket upgrade. A systemd unit restarts the API after reboot; PostgreSQL and artifact storage survive.',
    expected: 'Genesis loads over HTTPS from another computer, login works with secure cookies, data persists after restart, and backups can be verified and restored.',
    errors: [
      { problem: 'Origin not allowed (403)', fix: 'Add the exact browser origin (scheme + host + port) to GENESIS_ALLOWED_ORIGINS.' },
      { problem: 'Cookie not sent over HTTP after enabling production', fix: 'Use HTTPS or, only for local testing, set GENESIS_ENVIRONMENT=development and GENESIS_COOKIE_SECURE=false.' },
      { problem: 'Uploads fail behind proxy', fix: 'Raise proxy body size limits (for example Caddy request_body max_size) to match GENESIS_MAX_UPLOAD_BYTES.' },
      { problem: 'Worker cannot access artifacts', fix: 'Mount the same GENESIS_ARTIFACT_ROOT on worker nodes or use shared storage.' },
    ],
    related: [
      { label: 'Workers', article: 'workers' },
      { label: 'Security and privacy', article: 'security' },
      { label: 'Desktop app', article: 'desktop' },
    ],
  },
  {
    id: 'desktop',
    category: 'desktop',
    title: 'Genesis desktop application',
    summary: 'Connect a Windows desktop client to a remote Genesis server, detect local hardware, and remove it cleanly.',
    keywords: ['desktop', 'tauri', 'windows', 'installer', 'portable', 'remote', 'local agent', 'uninstall'],
    what: 'The Genesis desktop app is a thin Windows client built with Tauri 2. It connects to a Genesis backend URL, shows connection status and logs, opens the full Genesis interface, and can run the official GPU Watcher agent to report your local computer hardware.',
    why: 'You should not need to install the database and backend on every computer. The desktop app reuses a remote server while local hardware reporting stays explicit and authorized.',
    when: 'When you want a native Windows application instead of a browser tab, or need local hardware reporting to a remote Genesis server.',
    prerequisites: ['A running Genesis server reachable over HTTPS (recommended).', 'The built installer or portable executable from desktop/distribution.'],
    how: [
      'Open the desktop app, enter the Genesis server URL (for example https://genesis.example.com), and save it.',
      'Use Check connection to verify /api/v1/health and TLS reachability.',
      'Sign in inside the Genesis view using your normal account.',
      'Optional local hardware agent: create a compute environment in GPU Watcher, copy the pairing code, enter it in the desktop agent panel, and start monitoring. The agent uses Python if available and reports real GPU data.',
      'Review logs, update the server URL, or disconnect the agent from the desktop app.',
      'Uninstall from Windows Settings → Apps. User configuration and logs live in the app data folder and can be removed there.',
    ],
    options: [
      { name: 'Server URL', description: 'Base URL of the Genesis backend. HTTPS is required for production.' },
      { name: 'Local agent', description: 'Optional official agent that pairs with a one-time code and sends hardware heartbeats.' },
      { name: 'Connection status', description: 'Shows reachable/unreachable and last check time; no fake online state.' },
    ],
    steps: [
      'Install the Windows installer (or run the portable build).',
      'Enter the remote Genesis URL and check the connection.',
      'Sign in with your account.',
      'Optional: pair the local hardware agent with a code from GPU Watcher.',
      'Close the app or uninstall it when finished.',
    ],
    example: 'A Windows laptop connects to a Genesis server on a VPS. The user signs in through the desktop window, and optionally pairs the local agent so the server sees the laptop GPU in GPU Watcher.',
    expected: 'Connection check reports the real server version, login works, optional agent appears connected in GPU Watcher, and uninstall removes the application cleanly.',
    errors: [
      { problem: 'Connection check fails', fix: 'Verify the URL, HTTPS certificate, DNS, and that /api/v1/health responds from the computer.' },
      { problem: 'Local agent does not start', fix: 'Install Python 3.9+ and ensure nvidia-smi exists for GPU reporting; check desktop logs.' },
      { problem: 'Login fails in desktop', fix: 'Confirm the server URL origin is allowed in GENESIS_ALLOWED_ORIGINS and cookies are accepted.' },
    ],
    related: [
      { label: 'Deployment', article: 'deployment' },
      { label: 'Colab and monitoring', article: 'colab' },
    ],
  },
  {
    id: 'imports',
    category: 'develop',
    title: 'Import Manager and uNexus source import',
    summary: 'Scan an authorized source, preview compatibility, import safely, verify artifacts, and view provenance.',
    keywords: ['import', 'unexus', 'source', 'safetensors', 'checkpoint conversion', 'provenance', 'historical run'],
    what: 'Import Manager reads an authorized source directory or ZIP read-only, scans files, inspects architecture, tokenizer, datasets, weights, and checkpoints, and imports supported components into the existing Genesis registries with provenance.',
    why: 'Safe import preserves originals, detects incompatibilities, avoids unsafe pickle execution, and records where every imported resource came from.',
    when: 'When bringing an external project such as uNexus into Genesis.',
    prerequisites: ['An authorized read-only source directory or ZIP reachable by the backend, or GENESIS_UNEXUS_SOURCE_DIR for the uNexus profile.'],
    how: [
      'Open Import Manager, select the project and source, and scan.',
      'Review the inventory, compatibility, and preview; resolve blocking issues or accept warnings.',
      'Select components and confirm explicitly. Partial import continues when independent components fail; failures are listed.',
      'Run Import. Review the final report and failed items.',
      'Verify artifacts to re-hash stored files and confirm the source is unchanged.',
      'Open the uNexus project page for architecture, tokenizer, datasets, weights, checkpoints, history, metrics, and provenance.',
    ],
    options: [
      { name: 'Compatibility', description: 'Compatible, Compatible with warnings, Incompatible, or Unverified, with concrete reasons.' },
      { name: 'Checkpoint safety', description: 'PyTorch pickle files are never deserialized. Safe conversion requires an explicit JSON descriptor with safetensors/typed state.' },
      { name: 'Historical runs', description: 'Imported runs are marked not executed by Genesis and keep source-reported metrics separately.' },
    ],
    steps: [
      'Prepare the source directory (never modified by Genesis).',
      'Scan and inspect compatibility.',
      'Confirm import and read the report.',
      'Verify artifacts and source unchanged.',
      'Use only a verified full resumable checkpoint for controlled resume.',
    ],
    example: 'A fixture project with a config, tokenizer, dataset, safetensors, and a full checkpoint descriptor imports into Model Studio, Tokenizers, Dataset Manager, and Checkpoints with provenance for every file.',
    expected: 'Report shows imported resources, warnings, failed items, SHA-256 provenance, and verification status.',
    errors: [
      { problem: 'source_changed (409)', fix: 'The source changed after scanning. Scan again before importing.' },
      { problem: 'source unavailable', fix: 'Set an authorized source path or GENESIS_UNEXUS_SOURCE_DIR. Genesis never fabricates files.' },
      { problem: 'Unsafe pickle rejected', fix: 'Provide a safe JSON descriptor with safetensors and typed state instead of a pickle checkpoint.' },
    ],
    related: [
      { label: 'Open Import Manager', path: '/imports' },
      { label: 'Open uNexus Project', path: '/unexus' },
    ],
  },
  {
    id: 'security',
    category: 'security',
    title: 'Security, privacy, retention, and data protection',
    summary: 'How Genesis protects accounts and data, what is stored, what is shared with external compute, and how deletion works.',
    keywords: ['security', 'privacy', 'csrf', 'cookies', 'rate limit', 'isolation', 'privacy', 'retention', 'data', 'encryption', 'workers'],
    what: 'Genesis uses Argon2id password hashing, hashed session and one-time tokens, HttpOnly SameSite cookies, per-session CSRF tokens, restrictive CORS and origin checks, security headers, request and upload limits, login throttling, owner-scoped queries, and audit events.',
    why: 'Real datasets and training runs are valuable. Isolation and verification prevent cross-account access, tampering, and secret leakage.',
    when: 'Read before using real data, connecting external workers, or exposing Genesis to the internet.',
    prerequisites: ['Production deployment behind HTTPS recommended.'],
    how: [
      'Authentication: passwords are hashed with Argon2id. Sessions and reset/verification tokens are stored only as SHA-256 hashes. Changing or resetting a password revokes other sessions.',
      'Cookies and CSRF: session cookies are HttpOnly and SameSite=Lax; Secure in production. Every data-changing browser request needs the session CSRF token and an allowed Origin.',
      'Transport: use HTTPS, HSTS in production, restrictive GENESIS_ALLOWED_ORIGINS and GENESIS_ALLOWED_HOSTS, and never use * with cookies.',
      'Data isolation: every project, model, dataset, tokenizer, job, checkpoint, worker, compute environment, and import is scoped by owner account; another account receives 404.',
      'Files: uploads use content-addressed SHA-256 storage, path traversal is rejected, source imports are read-only, and unsafe pickle files are not deserialized.',
      'Workers: separate credentials, hashed tokens, one-time enrollment, short-lived compute agent tokens, rotation, revocation, fenced leases, and rate limits. Remote workers should use a private network/VPN and least-privilege OS accounts.',
      'Data rights: export your workspace metadata and delete your account. Account deletion removes database rows and unreferenced artifact files.',
    ],
    options: [
      { name: 'What Genesis stores', description: 'Account name/email/password hash, sessions metadata, projects, models, datasets and source files in the artifact store, tokenizers, pipeline artifacts, training jobs and metrics, checkpoints, workers, compute environments, imports, audit events, and tutorial progress.' },
      { name: 'What is sent to external compute', description: 'GPU Watcher agent sends hardware metrics to your Genesis URL. Workers exchange heartbeats, capabilities, and job state with the API and use the configured database/artifact storage. No data is sent to GCG or third parties by the platform itself.' },
      { name: 'What is sent to email', description: 'Only the recipient email, subject, and recovery/verification body are sent through your configured SMTP server.' },
      { name: 'Retention', description: 'Data stays until the owner deletes a resource or account, or until retention policies remove old unpinned checkpoints. Backups follow your server policy.' },
    ],
    steps: [
      'Use a unique strong passphrase and enable SMTP so recovery and verification are available.',
      'Deploy behind HTTPS with production mode and restrictive origins.',
      'Review active sessions and revoke unknown devices.',
      'Keep secrets in environment variables or secret files, never in source control.',
      'Schedule encrypted backups and test restore.',
      'Delete accounts or resources you no longer need and confirm exports first.',
    ],
    example: 'A self-hosted instance uses Caddy HTTPS, PostgreSQL, production cookie settings, SMTP recovery, a VPN for workers, and nightly verified backups. Two accounts cannot see each other\'s projects.',
    expected: 'Security headers on API responses, blocked cross-origin writes, rate-limited login, isolated accounts, verified checkpoints, and complete deletion.',
    errors: [
      { problem: 'Origin not allowed', fix: 'Add the exact HTTPS origin to GENESIS_ALLOWED_ORIGINS.' },
      { problem: 'CSRF invalid', fix: 'Refresh the page to obtain a fresh session token. Do not replay old tokens.' },
      { problem: 'Worker has too much access', fix: 'Give the worker OS user access only to the artifact root and database credentials it needs. Prefer a private network and rotate credentials.' },
    ],
    related: [
      { label: 'Accounts', article: 'accounts' },
      { label: 'Deployment', article: 'deployment' },
    ],
  },
  {
    id: 'troubleshooting',
    category: 'troubleshooting',
    title: 'Troubleshooting and error reference',
    summary: 'Common errors across accounts, training, hardware, workers, Colab, imports, and deployment with concrete fixes.',
    keywords: ['error', 'fix', 'problem', 'troubleshoot', 'failed', 'not working', 'glossary'],
    what: 'This reference lists the errors users and operators see most often and where to fix each one.',
    why: 'Clear error diagnosis reduces downtime and prevents wrong workarounds such as disabling security checks.',
    when: 'When a page shows an error, a job fails, or a connection is not working.',
    prerequisites: ['Access to the page, job errors panel, diagnostics, and server logs.'],
    how: [
      'Open Setup & System → Diagnostics to check database, storage, hardware, email, workers, and compute.',
      'For job failures, open the job errors panel and read error_code and error_message.',
      'For worker issues, check Workers events, Scheduler reasons, and worker logs.',
      'For remote access issues, verify URL, HTTPS certificate, DNS, proxy, and allowed origins.',
    ],
    options: [
      { name: 'not_authenticated (401)', description: 'Session missing or expired. Sign in again.' },
      { name: 'csrf_invalid (403)', description: 'Refresh the page; ensure cookies are enabled and origin matches.' },
      { name: 'origin_not_allowed (403)', description: 'Add the exact browser origin to GENESIS_ALLOWED_ORIGINS and restart the API.' },
      { name: 'email_delivery_not_configured (503)', description: 'Configure SMTP for recovery and verification.' },
      { name: 'training_out_of_memory', description: 'Reduce micro-batch size or sequence length, use BF16, or use a larger GPU.' },
      { name: 'training_sft_labels_missing', description: 'Use a labeled artifact or prompt_length, or causal_lm.' },
      { name: 'checkpoint_not_resumable', description: 'Use a verified full checkpoint with matching configuration.' },
      { name: 'worker_enrollment_invalid', description: 'Generate a new one-time enrollment token.' },
    ],
    steps: [
      'Read the exact error code and message in the interface.',
      'Check Diagnostics for infrastructure problems.',
      'Fix the configuration or data issue described in this reference.',
      'Retry the action and verify the result.',
    ],
    example: 'A training job fails with training_out_of_memory. The user reduces micro-batch size from 8 to 2 and restarts the job successfully.',
    expected: 'The error disappears and the action completes with real verified state.',
    errors: [
      { problem: 'Cannot reach API in browser', fix: 'Check that the backend is running and the proxy forwards /api; verify /api/v1/health.' },
      { problem: 'Upload rejected (413)', fix: 'The file exceeds GENESIS_MAX_UPLOAD_BYTES or the proxy body limit.' },
      { problem: 'CUDA not available', fix: 'Use CPU, a worker with CUDA PyTorch and a real GPU, or monitor Colab; Genesis never invents CUDA.' },
      { problem: 'Dataset pipeline stuck', fix: 'Check job status and errors; resume interrupted runs, or verify tokenizer and dataset compatibility.' },
    ],
    related: [
      { label: 'Open Setup & System', path: '/system' },
      { label: 'Training parameters', article: 'training-parameters' },
      { label: 'Workers', article: 'workers' },
    ],
  },
  {
    id: 'glossary',
    category: 'troubleshooting',
    title: 'Glossary and FAQ',
    summary: 'Definitions for Genesis concepts and answers to frequent questions.',
    keywords: ['glossary', 'faq', 'definitions', 'terms'],
    what: 'Short definitions of the terms used across Genesis.',
    why: 'Shared vocabulary keeps conversations and debugging precise.',
    when: 'Whenever a term in the interface is unclear.',
    prerequisites: [],
    how: [
      'Artifact: an immutable file stored under a SHA-256 key in the Artifact Store.',
      'Checkpoint: verified archive of weights and optionally full training state.',
      'Effective batch size: micro-batch size × gradient accumulation.',
      'Epoch: one pass over the training dataset.',
      'Full checkpoint: resumable state including optimizer, scheduler, RNG, progress, and dataset cursor.',
      'Gradient accumulation: running several micro-batches before one optimizer step.',
      'Lease: time-limited ownership of a job by a worker; expired leases allow safe recovery.',
      'Pipeline artifact: verified JSONL sequences with real token IDs produced by the dataset pipeline.',
      'Precision: numeric format used for compute; FP32, BF16, FP16.',
      'Provenance: recorded origin, path, checksum, importer version, and verification status of an imported resource.',
      'Step: one optimizer update.',
      'Tokenizer version: immutable tokenizer artifact with vocabulary and checksum.',
      'Weights-only checkpoint: model weights without resumable training state.',
      'Worker: process that claims and executes jobs with heartbeats and leases.',
    ],
    options: [
      { name: 'Is Genesis v1.0.0?', description: 'No. This is v0.9.0, a usable release before 1.0.0. Further modules and improvements will follow.' },
      { name: 'Can Genesis train on CPU?', description: 'Yes. Real PyTorch CPU training works for small models and tests. Large models need a CUDA GPU worker.' },
      { name: 'Does Genesis simulate GPU or metrics?', description: 'No. Missing hardware, VRAM, CUDA, or metrics are shown as unavailable/unknown.' },
      { name: 'Can another user see my data?', description: 'No. Resources are owner-scoped and cross-account requests return 404.' },
      { name: 'Does Colab run training jobs automatically?', description: 'No. The official Colab agent is user-initiated and monitoring-only. Use registered workers for automated job execution.' },
    ],
    steps: [
      'Search this Help Center by term or open the related article.',
      'Use Setup & System to verify real instance state.',
    ],
    example: 'If a colleague says "effective batch 32", they mean micro-batch × accumulation equals 32 sequences per optimizer update.',
    expected: 'You can map every interface term to a real implementation detail.',
    errors: [],
    related: [
      { label: 'Training parameters', article: 'training-parameters' },
      { label: 'Checkpoints', article: 'checkpoints' },
    ],
  },
  {
    id: 'google-drive',
    category: 'develop',
    title: 'Google Drive integration',
    summary: 'Connect Google Drive with OAuth 2.0 and the minimal drive.file scope, browse and filter files, and import models into Genesis.',
    keywords: ['google drive', 'oauth', 'drive.file', 'import', 'safetensors', 'gguf', 'onnx', 'tokenizer', 'models'],
    what: 'The Google Drive page connects one Google account per Genesis account through OAuth 2.0 with the minimal drive.file scope. It lists authorized folders and files, detects common model formats, and imports selected files into Genesis.',
    why: 'Models and tokenizers often live in Drive. Importing through Genesis keeps files owner-scoped, checksum-addressed and recorded with provenance instead of copying paths between machines.',
    when: 'Use it when you keep model weights, tokenizer files or Genesis model exports in Google Drive and want to bring them into Model Studio or artifact storage.',
    prerequisites: [
      'Server configuration: GENESIS_GOOGLE_OAUTH_CLIENT_ID, GENESIS_GOOGLE_OAUTH_CLIENT_SECRET and GENESIS_INTEGRATION_ENCRYPTION_KEY.',
      'A Google Cloud OAuth Web application client with the redirect URI shown on the Google Drive page.',
      'HTTPS on the public host: Google only accepts HTTPS callback URLs for non-localhost hosts.',
    ],
    how: [
      'The Connect button starts OAuth 2.0 with PKCE S256, offline access and the drive.file scope. Genesis does not request full Drive access.',
      'OAuth state is stored hashed, is single-use, belongs to one account and expires after 10 minutes. Tokens are encrypted at rest with Fernet.',
      'The explorer lists folders or files in the current folder. Search matches names across authorized files. Filters show folders, model weights, tokenizers or configs.',
      'Each item shows name, format, size, modified date and import status. Supported formats include .safetensors, .bin, .pt, .pth, .gguf, .onnx, .json, tokenizers and configs.',
      'Import downloads the selected file into owner-scoped artifact storage with its SHA-256. A genesis.model.v1 JSON file with a selected target project is also registered as a model and version in Model Studio.',
      'Disconnect revokes the tokens at Google and deletes the stored connection.',
    ],
    options: [
      { name: 'Target project', description: 'Project used when a Drive JSON file is a Genesis model export. Leave empty to store JSON files as plain artifacts.' },
      { name: 'Kind filter', description: 'Limits the list to folders, model weights, tokenizers or configs.' },
      { name: 'drive.file scope', description: 'Access is limited to files the user selects or opens with Genesis; no full Drive scope is requested.' },
    ],
    steps: [
      'Open Google Drive in the sidebar.',
      'Select Connect Google Drive and approve the permission in Google.',
      'Open folders or search for a model file; use the filter to narrow results.',
      'Choose a target project if importing a Genesis model config.',
      'Select Import on the file row. Review Recent Drive imports for the result.',
    ],
    example: 'Selecting unexus-v01.safetensors stores it once in artifact storage with its SHA-256 and marks the row Imported. Importing a genesis.model.v1 JSON with a project selected creates the model in Model Studio.',
    expected: 'The Drive account shows connected, files list with real metadata, imports appear with status Imported or Failed, and disconnecting removes the tokens.',
    errors: [
      { problem: 'drive_not_configured', fix: 'Add the Google OAuth client ID, secret and encryption key to the server environment file and restart genesis-api.' },
      { problem: 'drive_https_required', fix: 'Google requires an HTTPS redirect URI for public hosts. Configure a domain with TLS and update the redirect URI.' },
      { problem: 'drive_reconnect_required', fix: 'The stored authorization expired or cannot be read. Disconnect and connect the account again.' },
      { problem: 'drive_unsupported_format', fix: 'Only .safetensors, .bin, .pt, .pth, .gguf, .onnx and .json are importable.' },
      { problem: 'drive_project_required', fix: 'Select a target project before importing a Genesis model export JSON.' },
    ],
    related: [
      { label: 'Open Google Drive', path: '/google-drive' },
      { label: 'Open Model Studio', path: '/model-studio' },
      { label: 'Tutorial: importing models from Google Drive', path: '/tutorial/importing-models-from-google-drive' },
    ],
  },
  {
    id: 'roles-and-server-security',
    category: 'security',
    title: 'Roles, server information and production security',
    summary: 'Public, user, admin and owner permissions, protected server diagnostics, and the HTTP vs HTTPS diagnosis.',
    keywords: ['roles', 'permissions', 'admin', 'owner', 'hardware', 'https', 'cookies', 'secure', 'diagnostics', 'vps'],
    what: 'Genesis separates public access, signed-in users, administrators and the workspace owner in the backend permission matrix. Server hardware, diagnostics and the security audit are admin/owner-only. The security audit checks HTTPS, cookies, API docs exposure and production configuration.',
    why: 'Server hostname, kernel, CPU, RAM, disk, GPUs, logs and configuration are private infrastructure. Hiding UI elements is not enough, so every protected endpoint enforces the role. A plain HTTP deployment exposes credentials on a public network and is never marked fully secure.',
    when: 'Review this after installing by IP, before giving accounts to other people, and before enabling HTTPS on a real domain.',
    prerequisites: ['An owner or administrator account for diagnostics and security checks.'],
    how: [
      'Anonymous requests receive only /health and /status: availability, service and public version. They never receive hardware, database details or configuration.',
      'Regular users can work with their own projects, models and datasets. Server hardware, diagnostics, security audit and user management return 403.',
      'Administrators and the owner can read /system/hardware, /system/diagnostics and /system/security. Only the owner can list accounts and change roles in Settings > Accounts and roles.',
      'The security diagnosis checks HTTPS, Secure cookie consistency, API docs exposure, admin endpoints, sensitive information exposure, production configuration, plain HTTP opt-in and CSRF/session controls.',
      'The installer keeps GENESIS_EXPOSE_DOCS=false and GENESIS_COOKIE_SECURE=false while the site uses HTTP. Never enable Secure cookies before HTTPS works, and never disable CSRF, SameSite or session checks.',
    ],
    options: [
      { name: 'Public', description: 'No session. Service availability and public version only.' },
      { name: 'User', description: 'Signed-in account with isolated workspace data. No server infrastructure details.' },
      { name: 'Administrator', description: 'Promoted by the owner. Can read server diagnostics, hardware and the security audit.' },
      { name: 'Owner', description: 'First account. Can manage roles and sees all administrator diagnostics.' },
    ],
    steps: [
      'Sign in as owner and open Setup & System > Production security diagnosis.',
      'Read the HTTPS and Secure cookie checks. HTTP deployments show a warning and are marked Not fully secure.',
      'To move to HTTPS, add a domain with TLS, set an https:// public URL, enable GENESIS_COOKIE_SECURE=true and set GENESIS_ALLOW_INSECURE_HTTP=false, then restart and re-check.',
      'Open Settings > Accounts and roles to promote trusted accounts to administrator or return them to user.',
    ],
    example: 'On an IP-only HTTP installation the diagnosis shows HTTPS not active and a warning that HTTP is not adequate for credentials on a public network. After a domain and TLS are configured with Secure cookies, it reports Fully secure.',
    expected: 'Regular accounts cannot read server details (403), anonymous requests get 401, and the security diagnosis reflects the real transport settings.',
    errors: [
      { problem: 'Sign-in fails after enabling Secure cookies on HTTP', fix: 'Set GENESIS_COOKIE_SECURE=false until HTTPS is active; browsers do not send Secure cookies over HTTP.' },
      { problem: 'permission_denied on /system/*', fix: 'Use an administrator or owner account. The owner can promote the account in Settings.' },
      { problem: 'API docs exposed', fix: 'Set GENESIS_EXPOSE_DOCS=false and restart genesis-api.' },
    ],
    related: [
      { label: 'Open Setup & System', path: '/system' },
      { label: 'Tutorial: HTTP vs HTTPS', path: '/tutorial/http-https-production-security' },
    ],
  },
];

export function getHelpArticle(id: string | null | undefined): HelpArticle | undefined {
  if (!id) return undefined;
  return HELP_ARTICLES.find((article) => article.id === id);
}

export function searchHelpArticles(query: string): HelpArticle[] {
  const term = query.trim().toLowerCase();
  if (!term) return HELP_ARTICLES;
  return HELP_ARTICLES.filter((article) => {
    const haystack = [
      article.title,
      article.summary,
      ...article.keywords,
      article.what,
      article.why,
      article.when,
      article.how.join(' '),
      article.options.map((option) => `${option.name} ${option.description}`).join(' '),
      article.steps.join(' '),
      article.example,
      article.expected,
      article.errors.map((error) => `${error.problem} ${error.fix}`).join(' '),
    ]
      .join(' ')
      .toLowerCase();
    return haystack.includes(term);
  });
}
