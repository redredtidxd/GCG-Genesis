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
  { id: 'compute', label: 'Workers, Colab & servers', description: 'Connected hardware, GPU Watcher, Colab, workers, and scheduling.' },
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
      'Onboarding: open Setup & System to review this browser, your connected workers and GPU Watcher environments, and the setup checklist.',
      'Project: create a project in Projects. It groups models, datasets, and jobs.',
      'Model: register a model and an immutable architecture version in Model Studio.',
      'Tokenizer and dataset: import a TXT/JSONL/CSV/JSON dataset, train or import a tokenizer, and run the dataset pipeline to build a verified JSONL training artifact.',
      'Training: open Training Center, create a job, review compatibility, choose parameters, and start it.',
      'Monitor: watch real losses, step progress, throughput, and device usage. Save checkpoints and evaluate results.',
      'Resume and evaluate: resume a job from a full checkpoint, or run an independent evaluation from a checkpoint.',
    ],
    options: [
      { name: 'Setup & System', description: 'Onboarding checklist, browser and connected compute hardware, and administrator diagnostics.' },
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
      { name: 'Registration enabled', description: 'Controlled by the workspace administrator. Disabled registration closes public sign-up while keeping existing accounts.' },
      { name: 'Email delivery', description: 'Managed by the workspace administrator for recovery and verification emails.' },
      { name: 'Session TTL', description: 'A session stays signed in for up to 7 days by default.' },
      { name: 'Password reset TTL', description: 'A password reset code expires after 30 minutes by default.' },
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
      { problem: 'email_delivery_not_configured (503)', fix: 'Ask the workspace administrator to enable email delivery.' },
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
    what: 'A worker is a computer you own that runs Genesis Compute Agent. It pairs with a single-use code, reports real hardware and heartbeats, and executes only owner-authorized isolated jobs inside a dedicated work folder.',
    why: 'Workers isolate heavy compute from the Genesis host, enforce leases and cancellation, detect offline computers, and let you route jobs to the right hardware. The agent connects outbound, opens no inbound port, and never accepts arbitrary shell commands.',
    when: 'When you want to use another computer for training or hardware probes, or when you need durable job execution with clear progress and cancellation.',
    prerequisites: ['A Genesis account with access to Workers.', 'Another computer running Windows 10/11 x64 or Linux x86_64 with outbound access to your Genesis URL.'],
    how: [
      'Open Workers and click Add Worker. Enter a worker name, optional description, type, and tags.',
      'Copy the single-use Workers pairing code from Step 2. It expires automatically and is shown only once. Never use a GPU Watcher code here.',
      'Download the official Genesis Compute Agent from the Download Official Agent section and install it on that computer.',
      'In the agent, enter your Genesis URL and the pairing code, then click Connect.',
      'Complete Step 4 hardware verification and use compatibility checks before sending isolated jobs or starting training.',
      'Use Disable to stop new work, Drain for maintenance, Revoke to invalidate credentials immediately, and New pairing code to reconnect an offline worker.',
    ],
    options: [
      { name: 'Local computer', description: 'A computer on the same network as Genesis, paired through the agent.' },
      { name: 'External computer', description: 'Another computer you own that reaches your Genesis URL over HTTPS.' },
      { name: 'Heartbeat timeout', description: 'Default 45 seconds. Missing heartbeats mark a worker offline and stop new assignments.' },
      { name: 'Maintenance / drain', description: 'Stops new assignments while active jobs continue.' },
    ],
    steps: [
      'Open Workers and click Add Worker.',
      'Download and install Genesis Compute Agent on the computer you want to connect.',
      'Create the worker, copy the single-use pairing code, and enter the Genesis URL and code in the agent.',
      'Confirm status online, hardware values, and a fresh heartbeat in Workers.',
      'Send an authorized hardware test or start a training job from Training Center with an explicit Start action.',
    ],
    example: 'An office PC runs Genesis Compute Agent and reports an RTX GPU with verified CUDA. Training Center shows it online and compatible, and dispatches a training job only after you press Start training.',
    expected: 'Worker shows online with real hardware values, jobs run only on compatible online workers you own, and disconnect, reconnect, and revocation are visible in worker events.',
    errors: [
      { problem: 'Pairing code expired or was already used', fix: 'Generate a new single-use pairing code in Workers. Codes expire automatically and can never be reused.' },
      { problem: 'Compute Agent rejects the code immediately', fix: 'Make sure the code came from Workers → Add Worker (gcg_wkr_enroll_...). GPU Watcher codes (gcg_pair_...) only work with the GPU Watcher agent or Colab notebook. Generate a new Workers code and enter that in Genesis Compute Agent.' },
      { problem: 'Worker offline after a job starts', fix: 'Check the network, heartbeat timeout, and agent logs. Running jobs recover safely when the agent stops heartbeating.' },
      { problem: 'Job stays queued', fix: 'Open the worker details and compatibility panel. Usually no compatible online worker is available or the worker is disabled or draining.' },
      { problem: 'GPU or CUDA not shown', fix: 'Update the graphics driver and install a 64-bit Python with a matching PyTorch build on the worker, then reconnect.' },
    ],
    related: [
      { label: 'Open Workers', path: '/workers' },
      { label: 'Tutorial: Connect Your Computer to Genesis', path: '/tutorial/connect-your-computer-to-genesis' },
      { label: 'Security and privacy', article: 'security' },
    ],
  },
  {
    id: 'colab',
    category: 'compute',
    title: 'Colab, Kaggle and external GPU providers',
    summary: 'Connect Colab, Kaggle, RunPod, Vast.ai, Lambda, Paperspace, Lightning AI or any custom GPU server for GPU monitoring.',
    keywords: ['colab', 'kaggle', 'runpod', 'vast.ai', 'lambda', 'paperspace', 'lightning', 'gpu', 'pairing', 'agent', 'notebook', 'hardware', 'monitoring', 'custom server'],
    what: 'Genesis includes an official, user-initiated Colab agent. It runs only inside your own Colab account, pairs with a one-time code, reports GPU hardware and utilization, and sends heartbeats. Genesis does not automate Google login, launch runtimes, inspect account data, or open inbound shell access.',
    why: 'Google does not provide a public API to fully control Colab runtimes. The authorized and reliable path is a notebook you start yourself with a pairing code.',
    when: 'When you want visibility of a Colab GPU in Genesis and want Genesis to detect its capabilities and availability.',
    prerequisites: ['A Google account and a Colab notebook.', 'A public or reachable HTTPS URL for Genesis (or a tunneling URL) so Colab can reach the API.'],
    how: [
      'Open GPU Watcher (Compute), select Add environment, choose your provider (Google Colab, Kaggle, RunPod, Vast.ai, Lambda, Paperspace, Lightning AI, custom server, local GPU or remote Linux), and copy the one-time pairing code.',
      'In the pairing panel, choose Open in Google Colab or download the notebook (.ipynb) for Colab/Kaggle. For cloud or custom servers, copy the ready-to-run command.',
      'Run the notebook cell or terminal command and paste the pairing code when prompted. It downloads and runs only the official GPU Watcher agent.',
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
      { problem: 'Pairing fails from Colab or a GPU server', fix: 'Confirm the Genesis URL is reachable from that runtime (HTTPS in production), the code came from GPU Watcher (gcg_pair_...), not from Workers, and the code was not expired or reused. Generate a new code and run the notebook cell or command again.' },
      { problem: 'No GPU reported on a rented server', fix: 'Confirm the provider started a GPU instance with NVIDIA drivers installed and that nvidia-smi works in the same terminal. The agent reports zero GPUs when nvidia-smi is missing.' },
      { problem: 'No GPU reported', fix: 'The Colab runtime has no GPU assigned, or nvidia-smi is unavailable. Choose a GPU runtime in Colab.' },
      { problem: 'Environment disconnected', fix: 'The notebook cell stopped or slept. Re-run the agent with a new pairing code.' },
    ],
    related: [
      { label: 'Open GPU Watcher', path: '/compute' },
      { label: 'Workers', article: 'workers' },
      { label: 'Tutorial: Google Colab', path: '/tutorial/google-colab' },
    ],
  },
  {
    id: 'deployment',
    category: 'deployment',
    title: 'Access, HTTPS, and keeping Genesis available',
    summary: 'Use Genesis securely from your browser, recognize connection warnings, and understand what your workspace administrator manages.',
    keywords: ['access', 'https', 'availability', 'secure connection', 'backup', 'upgrade', 'administrator', 'browser'],
    what: 'GCG Genesis is accessed through a web address in your browser. Connection security, storage, backups, and updates are managed for your workspace by the Genesis administrator and are not configured from the browser.',
    why: 'HTTPS protects your sign-in and workspace data while it travels over the network. Keeping server maintenance with the administrator prevents accidental data loss or exposed credentials.',
    when: 'When you cannot reach Genesis, when your browser warns about the connection, or when you need to know how workspace availability and backups are handled.',
    prerequisites: ['The Genesis web address provided by your workspace administrator.', 'A current browser with cookies enabled.'],
    how: [
      'Open the Genesis web address in a current browser. The production address should use HTTPS.',
      'Sign in with your own account. Never share your password or pairing codes.',
      'If the browser shows a certificate warning or the page does not load, stop and contact your workspace administrator. Do not bypass security warnings.',
      'Workspace data, checkpoints, and backups are kept by the administrator according to the workspace retention policy.',
      'Updates and maintenance are performed by the administrator during planned windows. Refresh the page after an update notice.',
    ],
    options: [
      { name: 'Secure connection', description: 'HTTPS and secure cookies are required for a fully secure workspace connection.' },
      { name: 'Workspace availability', description: 'Shown in Setup & System for your account. It reflects real service health, not a guarantee.' },
      { name: 'Backups and retention', description: 'Managed by the workspace administrator. Ask before deleting data you may need later.' },
    ],
    steps: [
      'Use the exact Genesis address given to you, including https:// when provided.',
      'Keep your browser up to date and enable cookies for the Genesis address.',
      'Report connection warnings, slow pages, or repeated errors to your workspace administrator.',
      'Download any data you need before asking for account or workspace cleanup.',
    ],
    example: 'You open your Genesis HTTPS address in a current browser, sign in, and work in your projects. When the administrator performs a scheduled update, you refresh the page after the notice and continue.',
    expected: 'Genesis loads over a secure connection, sign-in works with secure session cookies, and your workspace data is still present after maintenance.',
    errors: [
      { problem: 'The page will not load', fix: 'Check your network connection and the Genesis address. If it still fails, contact your workspace administrator.' },
      { problem: 'Sign-in stops working after a security change', fix: 'Make sure you are using the HTTPS address. Ask the administrator to confirm secure session settings.' },
      { problem: 'A file upload is rejected', fix: 'The file may exceed the workspace upload size limit. Reduce the file size or ask your administrator about the limit.' },
      { problem: 'You see a certificate warning', fix: 'Do not continue past the warning. Contact your workspace administrator with the address you used.' },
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
    summary: 'Connect a Windows desktop client to your Genesis workspace, detect local hardware, and remove it cleanly.',
    keywords: ['desktop', 'windows', 'installer', 'portable', 'remote', 'local agent', 'uninstall'],
    what: 'The Genesis desktop app is a thin Windows client. It connects to your Genesis URL, shows connection status and logs, opens the full Genesis interface, and can pair the official compute agent to report your local computer hardware.',
    why: 'You should not need to install the workspace service on every computer. The desktop app reuses your Genesis URL while local hardware reporting stays explicit and authorized.',
    when: 'When you want a native Windows application instead of a browser tab, or need local hardware reporting to your Genesis workspace.',
    prerequisites: ['A Genesis web address reachable over HTTPS (recommended).', 'The official installer or portable build from the Genesis download page.'],
    how: [
      'Open the desktop app, enter your Genesis URL (for example https://genesis.example.com), and save it.',
      'Use Check connection to verify the address is reachable.',
      'Sign in inside the Genesis view using your normal account.',
      'Optional GPU Watcher monitoring only: create an environment in GPU Watcher, copy its code (gcg_pair_...), and use it in the desktop app local agent panel. The desktop app runs gpu_watcher_agent.py and needs Python 3.9+. For jobs on a computer, use Workers with Genesis Compute Agent and a Workers code instead.',
      'Review logs, update the Genesis URL, or disconnect the agent from the desktop app.',
      'Uninstall from Windows Settings → Apps. User configuration and logs live in the app data folder and can be removed there.',
    ],
    options: [
      { name: 'Genesis URL', description: 'Address of your Genesis workspace. HTTPS is recommended for production.' },
      { name: 'Local agent', description: 'Optional official agent that pairs with a one-time code and sends hardware heartbeats.' },
      { name: 'Connection status', description: 'Shows reachable/unreachable and last check time; no fake online state.' },
    ],
    steps: [
      'Install the Windows installer (or run the portable build).',
      'Enter your Genesis URL and check the connection.',
      'Sign in with your account.',
      'Optional: pair the desktop app local monitoring agent with a GPU Watcher code only. Workers codes work only in Genesis Compute Agent.',
      'Close the app or uninstall it when finished.',
    ],
    example: 'A Windows laptop connects to a Genesis workspace. The user signs in through the desktop window, and optionally pairs the local agent so the workspace sees the laptop GPU.',
    expected: 'Connection check reports the real service version, login works, optional agent appears connected, and uninstall removes the application cleanly.',
    errors: [
      { problem: 'Connection check fails', fix: 'Verify the URL, HTTPS certificate, DNS, and network connection from the computer.' },
      { problem: 'Local agent does not start', fix: 'Install a 64-bit Python with PyTorch and check the graphics driver; review desktop logs.' },
      { problem: 'Login fails in desktop', fix: 'Confirm the Genesis URL uses HTTPS and cookies are accepted. Ask the workspace administrator if the address is allowed.' },
    ],
    related: [
      { label: 'Access and HTTPS', article: 'deployment' },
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
    prerequisites: ['An authorized read-only source directory or ZIP made available by the workspace administrator.'],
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
      { problem: 'source unavailable', fix: 'Ask the workspace administrator to make an authorized source available. Genesis never fabricates files.' },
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
      'Transport: use HTTPS, restrictive allowed origins and hosts, and never use wildcard origins with cookies.',
      'Data isolation: every project, model, dataset, tokenizer, job, checkpoint, worker, compute environment, and import is scoped by owner account; another account receives 404.',
      'Files: uploads use content-addressed SHA-256 storage, path traversal is rejected, source imports are read-only, and unsafe pickle files are not deserialized.',
      'Workers: separate credentials, hashed tokens, single-use expiring pairing codes, short-lived compute agent tokens, revocation, fenced leases, and rate limits. The compute agent runs only allowlisted isolated jobs inside dedicated work folders with resource and time limits.',
      'Data rights: export your workspace metadata and delete your account. Account deletion removes database rows and unreferenced artifact files.',
    ],
    options: [
      { name: 'What Genesis stores', description: 'Account name/email/password hash, sessions metadata, projects, models, datasets and source files in the artifact store, tokenizers, pipeline artifacts, training jobs and metrics, checkpoints, workers, compute environments, imports, audit events, and tutorial progress.' },
      { name: 'What is sent to external compute', description: 'Genesis Compute Agent sends real hardware, heartbeat, and job data to your Genesis URL. GPU Watcher agents send hardware metrics. No data is sent to GCG or third parties by the platform itself.' },
      { name: 'What is sent to email', description: 'Only the recipient email, subject, and recovery/verification body are sent through the configured email service.' },
      { name: 'Retention', description: 'Data stays until the owner deletes a resource or account, or until retention policies remove old unpinned checkpoints. Backups follow the workspace retention policy.' },
    ],
    steps: [
      'Use a unique strong passphrase and ask the administrator to enable email delivery so recovery and verification are available.',
      'Connect only over HTTPS when using a public network.',
      'Review active sessions and revoke unknown devices.',
      'Keep secrets private and never share pairing codes or credentials.',
      'Delete accounts or resources you no longer need and confirm exports first.',
    ],
    example: 'A Genesis workspace is accessed over HTTPS with secure session cookies, email recovery enabled, a VPN for private resources, and regular verified backups. Two accounts cannot see each other\'s projects.',
    expected: 'Security headers on API responses, blocked cross-origin writes, rate-limited login, isolated accounts, verified checkpoints, and complete deletion.',
    errors: [
      { problem: 'Origin not allowed', fix: 'Ask the workspace administrator to allow the exact HTTPS address you are using.' },
      { problem: 'CSRF invalid', fix: 'Refresh the page to obtain a fresh session token. Do not replay old tokens.' },
      { problem: 'Worker has too much access', fix: 'Keep the worker computer on a trusted network and avoid sharing its local account with other services. Revoke the worker if you suspect misuse.' },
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
      'Open Setup & System to check your browser, connected workers and compute, and (for administrators) instance diagnostics.',
      'For job failures, open the job errors panel and read error_code and error_message.',
      'For worker issues, check Workers events, Scheduler reasons, and worker logs.',
      'For connection issues, verify the Genesis address, HTTPS certificate, and your network connection.',
    ],
    options: [
      { name: 'not_authenticated (401)', description: 'Session missing or expired. Sign in again.' },
      { name: 'csrf_invalid (403)', description: 'Refresh the page; ensure cookies are enabled and origin matches.' },
      { name: 'origin_not_allowed (403)', description: 'Ask the workspace administrator to allow the browser address you are using.' },
      { name: 'email_delivery_not_configured (503)', description: 'Ask the administrator to enable email delivery for recovery and verification.' },
      { name: 'training_out_of_memory', description: 'Reduce micro-batch size or sequence length, use BF16, or use a larger GPU.' },
      { name: 'training_sft_labels_missing', description: 'Use a labeled artifact or prompt_length, or causal_lm.' },
      { name: 'checkpoint_not_resumable', description: 'Use a verified full checkpoint with matching configuration.' },
      { name: 'worker_enrollment_invalid', description: 'Generate a new single-use pairing code in Workers.' },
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
      { problem: 'Cannot reach Genesis in browser', fix: 'Check your network connection and the Genesis address. If it still fails, contact your workspace administrator.' },
      { problem: 'Upload rejected (413)', fix: 'The file exceeds the workspace upload size limit. Reduce the file size or ask your administrator.' },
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
      { name: 'Is Genesis v1.0.0?', description: 'No. This is v0.9.1, a usable release before 1.0.0. Further modules and improvements will follow.' },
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
    summary: 'Connect Google Drive with OAuth 2.0 and read-only access, browse and filter files, and import models into Genesis.',
    keywords: ['google drive', 'oauth', 'drive.readonly', 'import', 'safetensors', 'gguf', 'onnx', 'tokenizer', 'models'],
    what: 'The Google Drive page connects one Google account per Genesis account through OAuth 2.0 with read-only Drive access (drive.readonly). It lists your Drive folders and files, detects common model formats, and imports selected files into Genesis. It never edits, uploads, shares or deletes Drive files.',
    why: 'Models and tokenizers often live in Drive. Importing through Genesis keeps files owner-scoped, checksum-addressed and recorded with provenance instead of copying paths between machines.',
    when: 'Use it when you keep model weights, tokenizer files or Genesis model exports in Google Drive and want to bring them into Model Studio or artifact storage.',
    prerequisites: [
      'Google Drive integration enabled for this Genesis workspace by the administrator.',
      'A Google Cloud OAuth Web application client with the redirect URI shown on the Google Drive page.',
      'HTTPS on the public address: Google only accepts HTTPS callback URLs for non-localhost hosts.',
    ],
    how: [
      'The Connect button starts OAuth 2.0 with PKCE S256, offline access and the drive.readonly scope. Read-only access is required to list and search your Drive; write, edit, upload, share and delete permissions are never requested.',
      'OAuth state is stored hashed, is single-use, belongs to one account and expires after 10 minutes. Tokens are encrypted at rest with Fernet.',
      'The explorer lists folders or files in the current folder. Search matches names across authorized files. Filters show folders, model weights, tokenizers or configs.',
      'Each item shows name, format, size, modified date and import status. Supported formats include .safetensors, .bin, .pt, .pth, .gguf, .onnx, .json, tokenizers and configs.',
      'Import downloads the selected file into owner-scoped artifact storage with its SHA-256. A genesis.model.v1 JSON file with a selected target project is also registered as a model and version in Model Studio.',
      'Disconnect revokes the tokens at Google and deletes the stored connection.',
    ],
    options: [
      { name: 'Target project', description: 'Project used when a Drive JSON file is a Genesis model export. Leave empty to store JSON files as plain artifacts.' },
      { name: 'Kind filter', description: 'Limits the list to folders, model weights, tokenizers or configs.' },
      { name: 'drive.readonly scope', description: 'Read-only access to list, search and download Drive files the user chooses. Genesis cannot modify, upload, share or delete files.' },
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
      { problem: 'drive_not_configured', fix: 'Ask the workspace administrator to finish Google Drive OAuth setup using the steps shown on the Google Drive page. Add GENESIS_GOOGLE_OAUTH_CLIENT_ID and GENESIS_GOOGLE_OAUTH_CLIENT_SECRET, then restart genesis-api.' },
      { problem: 'Google shows an error after consent', fix: 'Confirm the OAuth client is a Web application, the Authorized redirect URI matches the one shown on the Google Drive page exactly, the Google Drive API is enabled, and the drive.readonly scope is on the OAuth consent screen.' },
      { problem: 'Access blocked: app not verified', fix: 'While the Google Cloud app is in Testing, add your Google account as a test user in the OAuth consent screen.' },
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
    title: 'Roles, host diagnostics and production security',
    summary: 'Public, user, admin and owner permissions, protected host diagnostics, and the HTTP vs HTTPS diagnosis.',
    keywords: ['roles', 'permissions', 'admin', 'owner', 'hardware', 'https', 'cookies', 'secure', 'diagnostics'],
    what: 'Genesis separates public access, signed-in users, administrators and the workspace owner. Instance diagnostics and the security audit are admin/owner-only, and operator host-hardware endpoints remain protected. The security audit checks HTTPS, cookies, API documentation exposure and production settings.',
    why: 'Host hardware, logs and configuration are private infrastructure. Hiding UI elements is not enough, so every protected endpoint enforces the role. A plain HTTP connection exposes credentials on a public network and is never marked fully secure.',
    when: 'Review this before giving accounts to other people and before moving to an HTTPS address.',
    prerequisites: ['An owner or administrator account for diagnostics and security checks.'],
    how: [
      'Open Setup & System to check whether Genesis is using a secure connection, secure session cookies, and hidden API documentation.',
      'Ask the workspace administrator to correct any warning shown. Server configuration is managed by the administrator and is not edited from the browser.',
      'Administrators and the owner can view instance diagnostics and security checks in Setup & System, while connected hardware comes from the browser and the user\'s own paired agents. Only the owner can list accounts and change roles in Settings > Accounts and roles.',
      'The security diagnosis reports real transport settings and flags HTTP, insecure cookies, exposed API docs, and missing access controls.',
      'Never share passwords, session cookies, or pairing codes. Use CSRF, SameSite cookies, and session protections exactly as provided.',
    ],
    options: [
      { name: 'Public', description: 'No session. Service availability and public version only.' },
      { name: 'User', description: 'Signed-in account with isolated workspace data. No host infrastructure details.' },
      { name: 'Administrator', description: 'Promoted by the owner. Can read instance diagnostics and the security audit.' },
      { name: 'Owner', description: 'First account. Can manage roles and sees all administrator diagnostics.' },
    ],
    steps: [
      'Sign in as owner and open Setup & System > Production security diagnosis.',
      'Read the HTTPS and Secure cookie checks. HTTP access shows a warning and is marked Not fully secure.',
      'To move to HTTPS, ask the workspace administrator to configure a domain with TLS, secure session cookies, and the HTTPS public address, then re-run the diagnosis.',
      'Open Settings > Accounts and roles to promote trusted accounts to administrator or return them to user.',
    ],
    example: 'On an HTTP-only address the diagnosis shows HTTPS not active and warns that HTTP is not adequate for credentials on a public network. After HTTPS and secure cookies are enabled, it reports Fully secure.',
    expected: 'Regular accounts cannot read host details (403), anonymous requests get 401, and the security diagnosis reflects the real transport settings.',
    errors: [
      { problem: 'Sign-in fails after secure cookies are enabled on HTTP', fix: 'Ask the workspace administrator to complete HTTPS setup. Browsers do not send Secure cookies over plain HTTP.' },
      { problem: 'permission_denied on /system/*', fix: 'Use an administrator or owner account. The owner can promote the account in Settings.' },
      { problem: 'API documentation is publicly visible', fix: 'Ask the workspace administrator to hide API documentation in the server settings.' },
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
