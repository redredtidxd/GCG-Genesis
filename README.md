# GCG Genesis

**Build. Train. Evolve.**

GCG Genesis is the AI model development and training studio by The GCG Company. This repository
contains **M1–M7: model initialization, Tokenizer Manager, Dataset Pipeline, real Training
Engine, Checkpoint Manager, Worker System & Compute Orchestration, uNexus Importer, and GPU
Watcher** on top of the Phase 1 foundation, the Phase 2 platform (**Model Studio**, **Dataset
Manager**, shared platform services), and the learning center. The current version is
**v0.9.1 — HTTPS, Owner Admin Console & Production Readiness** (pre-1.0.0).

v0.9.1 runs Genesis over HTTPS at `https://genesis-gcg.duckdns.org` behind **Caddy** (Genesis
does not use Nginx; reference config in `deploy/Caddyfile`). It adds a private owner admin
console at `/admin` with an independent backend authentication system (admin password +
mandatory TOTP + single-use recovery codes, initialized only from the server CLI), a
**Production Readiness** section with real checks, exact commands and step-by-step setup guides,
user suspension, administrative security audit events and database migration
`0015_admin_console`. See [docs/ADMIN_CONSOLE.md](docs/ADMIN_CONSOLE.md) and
[docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md).

v0.9.0 completes the platform for real use: full accounts (registration, recovery,
email verification, sessions, export/delete), browser/connected compute hardware and diagnostics,
a verified first-run checklist, a Help Center with a structured tutorial for every function
and tooltips on training parameters, the desktop client in `desktop/`, deployment assets in
`deploy/`, and a non-destructive integration into `panelcosasservidor` v1. Google Colab uses
the official user-initiated monitoring agent; automatic Colab job execution is not implemented
and is documented in `docs/COLAB.md`. No default passwords, no simulated GPU/VRAM/metrics.

## Quick deployment (PostgreSQL, no domain)

On a Debian/Ubuntu server, one command installs Genesis from GitHub in `/opt/genesis` with
PostgreSQL, Python 3.11, Node, the built web UI, migrations, and the `genesis-api` and
`genesis-worker` systemd services. It serves **HTTP by IP on port 8090** (no domain or TLS):

```bash
curl -fsSL https://raw.githubusercontent.com/redredtidxd/GCG-Genesis/main/deploy/scripts/install.sh | sudo bash
```

The installer installs **Python 3.11** explicitly (`python3.11` + `python3.11-venv`; it adds
the deadsnakes PPA on Ubuntu 22.04 when needed), never changes the system default `python3`,
and uses an explicit `PYTHON_BIN=python3.11` for the virtualenv, dependencies and Alembic. It
requires Python `>= 3.11` before continuing and rebuilds `backend/.venv` if it was created with
Python 3.10. Re-running the command resumes a partial installation: it keeps PostgreSQL and
its data, existing users/databases and `/etc/genesis/genesis.env` (so passwords are not lost).

Production requires PostgreSQL (`GENESIS_DATABASE_URL=postgresql+psycopg://...`); SQLite is
rejected when `GENESIS_ENVIRONMENT=production`. The installer generates a random database
password in `/etc/genesis/genesis.env`, keeps it on updates, and prints the public URL
(`http://SERVER_IP:8090`). Open that URL to create the owner account. Full guide:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). The `panelcosasservidor` v1 Genesis tab shows the
same command, a clickable link to the server, and controls to upload to GitHub, update from
GitHub, and start/stop/restart Genesis.

No training run, token count, checkpoint, or metric is simulated. Tokenizers are trained,
imported, inspected, and exported; datasets are counted, split, shuffled, batch-tokenized, and
packed into versioned training-ready JSONL artifacts with real token IDs. The M4 Training
Engine executes real PyTorch training on those artifacts through a worker, persists jobs and
metrics, and exposes owner-scoped API and Training Center UI. The M5 Checkpoint Manager writes
verified full and weights-only checkpoints, checks integrity, protects pinned and in-use state,
resumes compatible full checkpoints, and loads weights only into compatible model versions.
M6 adds independent enrolled workers, authenticated heartbeats, a deterministic scheduler with
explicit reasons, fenced leases, resource reservations, runtime-limit enforcement, maintenance
controls, experiments, independent evaluations, persistent job events, and a WebSocket live
monitor with REST fallback. M7 adds the read-only, confirmed and owner-scoped **uNexus Importer**
(`/imports` and `/unexus`) that scans an authorized source directory or ZIP, verifies a real
tokenizer, validates architecture and safetensors tensors, streams datasets, safely inspects or
converts checkpoints into M5, registers historical training runs with source-reported metrics,
and records provenance and verification. Real ON-U-001 source files are not present in this
repository; importing them remains pending and nothing is fabricated. GPU Watcher is
monitoring-only and never starts training jobs.

## What works in this build

### Interactive tutorial and onboarding overhaul

- **56 available lessons** across every major page of the app, with all previously planned training, checkpoint, experiment, evaluation, tokenizer, pipeline, import, and help lessons now describing real implemented features.
- **Start from the beginning** onboarding with a Tutorial hero, Overview header action and first-run banner, and sidebar shortcut: walks from creating a project and model version through dataset splits, tokenizer training and linking, pipeline artifacts, connecting Genesis Compute Agent, queueing and starting training, checkpoints, evaluations, experiments, scheduling, imports, Drive, and monitoring.
- **Interactive guides on every lesson** with validated practice text fields (`Use example`, hints, error and success states), pulsing click targets naming the exact button and location with a direct link and `I clicked it` confirmation, step-jump buttons and selector, progress bar, and page visuals with highlighted targets and numbered callouts.

### M5.1 - Genesis Compute Agent (v1.0.0)

- **Standalone Compute Agent** - a small agent that runs on a computer you own without the full Genesis application or PostgreSQL. It pairs with a one-time, expiring pairing code, reports real CPU, RAM, GPU, driver, CUDA, PyTorch, and runtime data, and runs only the owner-authorized isolated jobs that you send from Genesis. Full guide: [docs/COMPUTE_AGENT.md](docs/COMPUTE_AGENT.md).
- **Workers page integration** - Add Worker wizard (identity, pairing code, device pairing, hardware verification), single-use pairing codes with regeneration, worker lifecycle controls, hardware compatibility checks, remote agent jobs with progress/results/cancellation, and a Download Official Agent panel with OS selector, requirements, install steps, version, release notes, and SHA-256 checksums. Raw worker tokens are never shown in the UI.
- **Download Desktop App page (`/download`)** - Linked from the sidebar, Overview, Settings, Setup & System, GPU Watcher and Workers. Detects the visitor OS, offers only published Windows/Linux packages (clearly reporting macOS as unsupported), and explains what the agent shares, what it never accesses, and how to disconnect or revoke it. Installing is optional for browser-only users.
- **Security hardening (2026-12-27 audit)** - Host hardware removed from `/training/capabilities` for regular users, arbitrary server `source_path` restricted to operators/configured root, WebSocket Origin validation, CSP for the served frontend, Docker forwarded-IP trust tightened, and `docs/SECURITY_AUDIT.md` and `docs/REDAI_WEB_INTEGRATION.md` (future design only, not implemented) added. The reverse-proxy reference is `deploy/Caddyfile` (Caddy); Genesis does not use Nginx.
- **Training Center integration** - compatibility checks for RAM, VRAM, PyTorch, and CUDA; only owner-assigned compatible workers can receive authorized remote jobs; nothing starts automatically.
- **Verified updates** - the agent can check for updates, download the matching platform artifact, verify the release SHA-256 and artifact identity, and never execute an unverified update.
- **Release automation** - `.github/workflows/agent-release.yml` builds Windows installer/portable ZIP and Linux `.deb`/tarball, smoke-tests binaries and packages, generates `SHA256SUMS.txt`, `agent-release-metadata.json`, and `RELEASE_NOTES.md`, and publishes a GitHub Release on `agent-v*` tags.
- **Interactive tutorials** - new Compute Agent lessons with UI-faithful visuals, arrows, and an interactive mode with step-jump buttons and direct step selection.

### M5 - Security, Google Drive and guided learning

- **Role permissions in the backend** — public, authenticated user, administrator and owner.
  Server hardware, diagnostics, security audit and user administration are admin/owner-only at the
  API level (anonymous 401, regular user 403). Setup & System shows regular users only their own
  browser hints, connected compute, setup checklist, and public status, never hosting-server
  hardware; the owner manages roles in Settings.
- **Production HTTP/HTTPS diagnosis** — Setup & System > Production security diagnosis checks
  HTTPS, Secure cookies, docs exposure, admin endpoint protection and sensitive data exposure. An
  HTTP deployment is clearly marked **not fully secure**; HTTP is not adequate for credentials on a
  public network. Genesis is ready for HTTPS via `GENESIS_PUBLIC_APP_URL=https://...`,
  `GENESIS_COOKIE_SECURE=true` and `GENESIS_ALLOW_INSECURE_HTTP=false`.
- **Google Drive** — OAuth 2.0 with read-only `drive.readonly` scope, encrypted tokens, folder browser,
  name search, format/kind filters, size and date columns, import status, and model import to
  artifact storage or Model Studio (`genesis.model.v1` JSON). Supports `.safetensors`, `.bin`,
  `.pt`, `.pth`, `.gguf`, `.onnx`, `.json`, tokenizers and configs. Google requires an HTTPS
  callback URL for public hosts; configure a domain/TLS or use localhost for development.
- **Guided Tutorial** — `/tutorial` and `/tutorial/:lessonId` are linked in the sidebar with new
  Security & Integrations lessons and a Drive import step.
- **Secret audit** — `docs/SECURITY_AUDIT.md` records the repository and history audit: no real
  secrets found, no history rewrite performed.

### Foundation (Phase 1)

- **Accounts and sign-in (v0.9.0)** — first-run owner setup without manual database work,
  later registration disabled or open by configuration, Argon2id password hashing,
  database-backed sessions in an HttpOnly cookie, per-session CSRF tokens, login/recovery
  throttling, password recovery and email verification with SMTP (console mode for local
debugging only), active-session list and revoke-others, profile, JSON export, and account
deletion. Every account owns isolated projects, models, datasets, jobs, checkpoints, workers,
  and compute environments.
- **Overview dashboard** — real owner-scoped counts and panels for projects, models, datasets,
  storage, active training jobs, verified checkpoints, experiments, GPU Watcher environments,
  and available GPUs.
- **Setup & System (v0.9.0)** — `/system` shows limited browser-reported device details, the
  user's connected Workers (real CPU, RAM, GPU, CUDA, and PyTorch) and GPU Watcher environments
  (Colab/local/remote monitoring agents), plus administrator-only instance diagnostics and a
  first-run checklist. Hosting-server hardware is never presented as the user's device.
  `/onboarding` opens the same checklist.
- **Help Center (v0.9.0)** — `/help` provides searchable, categorized documentation. Every
  guide covers what the function is, why it exists, when to use it, prerequisites, how it works,
  options, steps, a practical example, expected result, errors and fixes, and related
  functions. Training parameters include help tooltips, including gradient accumulation with
  a numeric example, checkpoints, and workers.
- **Projects** — create, search, filter, inspect, edit, archive, restore, and delete projects with
  typed validation on the client and the server. Deletion needs the project identifier typed
  into a confirmation dialog. The project pipeline links to Model Studio and Dataset Manager
  filtered by project.
- **Settings** — profile, password, resources (storage bar, counts, enforced limits), audit log
  (first 25 events with Load more), and instance information.

### Model Studio

- Register **U-Series**, **D-Series**, **N-Series**, and **custom** models per project.
- Add immutable architecture versions with a strict decoder-only Transformer config: hidden
  size, layers, attention heads, KV heads (grouped-query attention), feed-forward size, context
  length, vocabulary, positional encoding (RoPE or learned), normalization (RMSNorm or
  LayerNorm), activation (SwiGLU or GELU), tied/untied embeddings, bias, dropout, and tokenizer
  metadata (kind and vocabulary size).
- **Parameter estimate** computed directly from the configuration, with a component breakdown
  (embeddings, attention, feed-forward, normalization, output head). This is an architecture
  estimate, not a trained model.
- **Export version** as `genesis.model.v1` JSON and **import** an exported configuration as a new
  model and version.
- Archive, restore, and delete models. Archived models keep their versions and reject new
  versions and initializations with 409.

### Model initialization (Phase 3, M1)

- **Architecture registry** (`backend/app/engine/registry.py`) supports model families `U`
  (original from scratch), `D` (adapted/derived), `N` (combined/orchestrating), and `custom`.
  It is not hardcoded to uNexus. The first registered architecture is
  `decoder_only_transformer`, available to all families.
- **Modular PyTorch implementation** (`backend/app/engine/architectures/decoder_transformer.py`)
  with RMSNorm/LayerNorm, RoPE or learned absolute positions, grouped-query causal attention,
  SwiGLU or GELU feed-forward, tied/untied embeddings, and bias on or off. Invalid combinations
  are rejected instead of silently changed.
- **Actual parameter counts** are counted from instantiated tensors and compared with the Model
  Studio estimate; a mismatch fails initialization. The engine was checked against all supported
  config variants, including a configuration equivalent to uNexus v0.1 with **33,890,816**
  parameters (8 layers, hidden 512, 8 heads, feed-forward 1408, SwiGLU, RoPE, RMSNorm, tied
  embeddings, bias off, vocabulary 16,000, context 2048).
- **Deterministic initialization** with an explicit seed (per-device fork, validated seed,
  device, and dtype). CPU and optional CUDA are supported; BF16 is not silently substituted.
- **Provenance persistence** in `model_initializations`: architecture key and family, config,
  parameter counts, seed, device, dtype, config hash, initialization hash, library versions,
  whether the device was CUDA, and `weights_persisted=false`. Weights are **not** stored and no
  training is started. Provenance is available at
  `GET /api/v1/models/{model_id}/versions/{version_id}/initializations`.
- **CLI** for local inspection and recording:
  `python -m app.engine.init_cli --preset unexus_v01_equivalent` or
  `python -m app.engine.init_cli --version-id <model_version_id>`.
- **uNexus v0.1 note:** the original uNexus files are not in this repository. The equivalent
  preset is reconstructed from the documented architecture and is explicitly marked synthetic in
  its provenance. Original uNexus files are never modified.

### Tokenizer Manager (Phase 3, M2)

- **Modular registry and adapter** (`backend/app/engine/tokenizers/`) uses Hugging Face
  `tokenizers` (pinned to `>=0.20,<1.0` because 1.x removed the Python training API) behind a
  `TokenizerAdapter` interface. Registered algorithms: **BPE**, **WordPiece**, and **Unigram**.
  The engine is imported lazily, so the API starts without the runtime until a tokenizer action
  needs it.
- **Immutable tokenizer versions** in `tokenizers` store project, name, identifier, version,
  algorithm, requested and actual vocabulary size, special tokens, normalization,
  pre-tokenization, decoder, training configuration, source (`trained` or `imported`),
  provenance, artifact reference, SHA-256 checksum, status, and timestamps. Unique
  `(project_id, identifier, version)`; versions with the same project and identifier form the
  version history. Artifacts live in Artifact Storage with kind `tokenizer`.
- **Real training** — BPE (vocabulary size, minimum frequency, special tokens, normalizer,
  pre-tokenizer, decoder, corpus dataset version, language metadata), WordPiece (requires
  `[UNK]`), and Unigram (requires `<unk>`, rejects `min_frequency`). Requested vocabulary and
  configuration are never silently changed: byte-level BPE rejects a requested vocabulary below
  `256 + special tokens`, the actual vocabulary is stored separately, and incompatible
  pre-tokenizer/decoder pairs are rejected. Training runs as a queued background job with a
  recorded job row, not inline in the request.
- **Import and export** — imports Hugging Face `tokenizer.json` up to
  `GENESIS_MAX_TOKENIZER_FILE_BYTES` (10 MB default), validates JSON structure, model type,
  vocabulary, merges, and a real encode/decode sample, and reports exact missing or unsupported
  fields. Imported bytes are preserved unchanged and the source SHA-256 is recorded. Export
  streams the stored artifact with its checksum; stored checksum mismatches block export and
  inspection.
- **uNexus v0.1 compatibility path** — dedicated profile (BPE, vocabulary 16,000, Spanish and
  English). Genesis inspects only fixed candidate file names inside an optional read-only
  `GENESIS_UNEXUS_SOURCE_DIR`. The original files are not in this repository, so the default
  result is **unavailable** and real compatibility remains **unverified**. Nothing is fabricated
  or recreated from vocabulary size, and original files are never modified.
- **Text inspection** — encodes and decodes a sample with the stored artifact and returns
  original text, token IDs, pieces, token count, and decoded text.
- **Dataset tokenization records** — `dataset_tokenizations` stores dataset version, tokenizer
  version, actual total token count, document count, failed count, status, processing
  configuration, result metadata, and timestamp. Counts come only from encoding the stored
  records with the actual tokenizer (special tokens not added). Dataset versions and source files
  are never modified. Multiple tokenizer versions can process the same dataset version. A
  duplicate dataset/tokenizer pair is rejected with 409 unless a new run is explicitly requested
  (`force_rerun=true`). Duplicate records are excluded by default.
- **Model Studio and Dataset Manager** — model versions can link a ready tokenizer version only
  when it belongs to the same owner and project, its algorithm matches `config.tokenizer.kind`,
  and its actual vocabulary equals `config.tokenizer.vocab_size`. The `byte` kind is rejected
  explicitly. Changing or unlinking an existing link requires `confirm_replace=true` and shows a
  weights-compatibility warning. Dataset details show tokenizer selection, run status, actual
  counts, and comparison across tokenizers. The M3 Dataset Pipeline below turns a version into
  versioned training sequences.
- **Security and audit** — owner-scoped queries (other owners get 404), CSRF on mutations,
  upload size limits, sanitized filenames, hash-derived artifact keys (no path traversal), no
  filesystem paths or secrets in API responses, explicit confirmation before artifact deletion
  (blocked while referenced), and audit actions for training queued/trained, import, export,
  deletion, dataset tokenization queued/tokenized, and model tokenizer linked/replaced/unlinked.
- **Tests** — `backend/tests/test_tokenizers.py` covers real BPE training, WordPiece and Unigram
  validation, special tokens, inspect encode/decode, import/export/checksum verification, path
  sanitization, corrupted and invalid artifacts, uNexus unavailable/incompatible/read-only import,
  actual token counts matching direct encoding, multiple tokenizers per dataset, duplicate
  prevention and forced reruns, model-tokenizer compatibility and confirmation warnings,
  deletion cleanup, tutorial-independent ownership isolation, and audit events.
- **Schema** — migration `0006_tokenizer_manager` adds `tokenizers` and `dataset_tokenizations`,
  adds `tokenizer` to the artifact kind constraint, and adds `model_versions.tokenizer_id`.

### Dataset Pipeline (Phase 3, M3)

- **Streaming engine** (`backend/app/engine/data/`) validates and normalizes one document at a
  time, detects invalid/empty documents, applies a configurable duplicate policy (`exclude`,
  `include`, `fail`), assigns deterministic train/validation/test splits with
  `sha256-bucket-v1`, and shuffles with a seeded affine permutation over an on-disk document
  index. The original `dataset_versions`, `dataset_records`, source files, and split manifests
  are never changed. Whole datasets are never loaded into memory.
- **Batch tokenization** reuses the selected ready tokenizer version from the same project.
  The verified tokenizer artifact is loaded once per worker execution and encodes only the
  current batch with the existing adapter interface. Real token IDs are stored in output
  sequences, not estimates. Processed, failed, remaining, and skipped duplicate document
  counts plus actual token totals are persisted after every batch; cancellation is checked at
  batch boundaries and staged output is trimmed/overwritten from the saved byte offset on
  resume.
- **Sequence preparation** supports sequence length, truncation (`truncate_end`,
  `truncate_start`, `skip`, `fail`), padding (`none`, `max_length`), attention masks, optional
  BOS/EOS/pad tokens that must exist in the tokenizer, and explicit greedy packing with a
  document-separator policy. Packed sequences never mix splits and keep document IDs and packing
  state across batches; document boundaries are recorded explicitly.
- **Durable runs and worker** — migration `0007_dataset_pipeline` adds
  `dataset_pipeline_runs`, partial unique active-configuration index, pipeline artifact kind,
  and the `interrupted` job state. Each run owns a `jobs` row (`dataset.pipeline`), a lease
  (`lease_owner`, `lease_expires_at`, heartbeat), persisted cursor/packing state, attempts, and
  cancellation flags. The worker (`backend/app/worker/pipeline_worker.py`) claims runs with an
  ownership-guarded atomic update, renews leases each batch, and recovers expired leases as
  `interrupted` (or `cancelled` when cancellation was requested). The same code runs inline as a
  FastAPI background task by default for local use, or through the standalone durable worker:
  `python -m app.worker` (set `GENESIS_PIPELINE_INLINE_EXECUTION=false` to queue without inline
  execution). The worker boundary is reusable by M4 training workers.
- **Versioned artifacts** are streaming JSONL (`genesis.dataset.v1.jsonl`) stored under
  Artifact Storage kind `dataset_pipeline` through a content-addressed, streamed file store.
  Runs record dataset version and source checksum, tokenizer version and checksum, full
  processing configuration snapshot and config hash, split statistics, sequence length, sequence
  count, actual token total, padded token total, document counts, artifact format, filename,
  SHA-256, size, and timestamps. Existing artifacts are never overwritten; identical bytes are
  shared by hash. Sequence inspection verifies the SHA-256 and streams the artifact.
- **API and UI** — `/api/v1/datasets/{dataset_id}/versions/{version_id}/pipeline-runs` supports
  list, create (202), detail, cancel, resume, and paginated sequence inspection. The Dataset
  Manager adds processing configuration, split configuration, tokenizer selection, live batch
  progress, processing history, artifact inspection, statistics by split, sequence inspection
  with attention masks/padding, and cancel/resume controls. Active identical configurations are
  rejected with 409; owners can cancel queued/interrupted runs immediately and running runs at
  the next batch boundary, then resume from the saved cursor.
- **Security and audit** — project/owner scoping returns 404 for another owner, configs are
  strictly validated (extra fields rejected, percentages must sum to 100, token names resolved
  against the tokenizer), staging paths use generated run IDs validated against traversal, and
  artifact checksums are verified before sequence inspection. Audit actions cover pipeline
  queued, completed, failed, interrupted, cancel requested/cancelled, and resumed. Dataset or
  project deletion cleans pipeline artifacts and staging folders; tokenizer deletion is blocked
  while pipeline runs reference it. Tests are in `backend/tests/test_dataset_pipeline.py`.

### Training Engine (Phase 3, M4)

- **Real PyTorch training, worker-side only.** `backend/app/engine/training/` contains a modular
  engine with `TrainingEngine`, `TrainerRegistry`, `TrainingConfig`, `TrainingContext`,
  `ModelAdapter`, `DatasetAdapter`, `OptimizerRegistry`, `SchedulerRegistry`,
  `PrecisionManager`, `MetricsTracker`, `TrainingValidator`, and `DeviceManager`. PyTorch and
  engine modules are imported lazily inside worker/engine paths; ordinary API startup does not
  import `torch`.
- **What runs**: M1 model initialization with a validated seed, verified M3 JSONL artifact
  loading, input IDs and attention masks, forward pass, token-weighted cross-entropy, backward
  pass, gradient accumulation normalized by real target tokens across the window, global-norm
  clipping, AdamW, warmup plus cosine/linear/constant LR schedules, training and validation
  loops, step/epoch tracking, tokens processed, throughput, losses, and seeded reproducibility.
  Validation runs under `torch.no_grad()` in eval mode and never updates weights. Cancellation
  stops at safe step or microbatch boundaries.
- **Strategies**: registered `causal_lm` trains `pretraining` with next-token shifted labels and
  ignores padding, attention-mask-zero positions, and explicit `-100` labels. Registered `sft`
  trains `supervised_fine_tuning` with explicit aligned labels (`-100` ignored) or
  `prompt_length`; completion-only mode requires one of those and never silently trains prompt
  tokens. Plain M3 artifacts that carry neither fail clearly with
  `training_sft_labels_missing`. Future strategies can be registered without rewriting the
  engine.
- **Devices and precision**: CPU, NVIDIA CUDA, and `auto` selection; FP32, BF16 autocast, and
  FP16 autocast with CUDA gradient scaling on FP32 master weights. Hardware is detected without
  assuming CUDA. VRAM is estimated where practical. Explicit errors cover CUDA unavailable,
  unsupported precision, device initialization failure, insufficient VRAM, and out-of-memory.
  There is no silent switch after a failed start. When `allow_cpu_fallback` is enabled, the
  fallback is recorded in `cpu_fallback_used` and `fallback_reason` and shown in the UI. The
  worker reports `assigned_device` at preflight and sets `device_used` / `precision_used` only
  after training actually starts.
- **Persistent lifecycle and worker**: migration `0008_training_engine` adds `training_jobs`
  and `training_metrics` and expands `jobs.state`; each job mirrors a `jobs` row
  (`kind="training.run"`). Statuses: `queued`, `preparing`, `running`, `validating`, `completed`,
  `failed`, `cancelling`, `cancelled`, `interrupted`. A partial unique index prevents duplicate
  active jobs for the same model version, pipeline run, strategy, and config hash. Jobs are
  created queued with `dispatch_requested=false` and start only after an explicit
  `POST /training/jobs/{id}/start`. `backend/app/worker/training_worker.py` claims queued
  dispatched jobs with an atomic conditional update, renews leases each step, exposes heartbeats
  and stale-lease reconciliation to `interrupted` (or `cancelled` with a cancel request), and
  updates state through ownership guards.
- **Checkpoint interface**: `genesis.training_state.v1` defines serializable training state
  (model, optimizer, scheduler, scaler, RNG, progress, metadata) and a handler interface. M4
  executes the training loop and calls this interface at safe optimizer-step boundaries; M4
  alone does not claim durability. M5 implements the durable handler, verification, storage,
  retention, and recovery on the same contract. Existing model or dataset artifacts are never
  modified or overwritten.
- **API and Training Center UI**: owner-scoped endpoints `GET /training/capabilities`,
  `GET/POST /training/jobs`, `GET /training/jobs/{id}`, `GET .../config`, `GET .../metrics`,
  `GET .../errors`, `POST .../start`, and `POST .../cancel`. Mutations require session auth, CSRF,
  and trusted origin; strict Pydantic validation rejects unknown fields and invalid references;
  no client filesystem paths are accepted; audit events record lifecycle actions. The Training
  Center at `/training` provides job list, New Training Job form (model, dataset version,
  completed pipeline artifact, tokenizer compatibility, strategy, optimizer, LR schedule,
  batching, precision, device, validation, seed), real progress and step/epoch, loss chart,
  metric history, configuration snapshots, errors, start/cancel controls, and separate hardware
  detected / available / assigned / actually used states. No progress or GPU use is fabricated.
- **Tests**: `backend/tests/test_training_engine.py` and `backend/tests/test_training_api.py`
  cover real forward/backward passes, optimizer and scheduler behavior, exact loss masking,
  accumulation equivalence, clipping, validation isolation, dataset adapter checks, hardware and
  precision validation, real end-to-end CPU API+worker training on a tiny model and artifact,
  duplicate prevention, owner/CSRF isolation, cancellation, stale leases, CUDA-unavailable
  failure, visible CPU fallback, corrupted artifacts, and cleanup. CUDA execution was not tested
  on the CPU-only development host; the CUDA smoke test is skipped without a GPU.
- **Schema**: migration `0008_training_engine`.

### Checkpoint Manager (Phase 3, M5)

- **Modular architecture** (`backend/app/engine/checkpointing/`): `CheckpointManager`,
  `CheckpointSerializer`, `CheckpointManifest`, `CheckpointValidator`, `CheckpointStorage`,
  `CheckpointRegistry`, `RetentionManager`, `ResumeManager`, and the M4-compatible
  `DurableCheckpointHandler`. Torch and safetensors are imported lazily inside worker/checkpoint
  paths, so API startup does not import `torch`.
- **Durable format**: a single content-addressed `.gckpt` ZIP archive stored under Artifact
  Storage kind `checkpoint` (format `genesis.checkpoint.v1`, state contract
  `genesis.training_state.v1`). Members are `manifest.json`, `model.safetensors`,
  `state.json`, and `state_tensors.safetensors` (full checkpoints only). Model weights and
  tensor states use safetensors; metadata and state use explicitly typed JSON with `__genesis_*`
  markers. No pickle is read or written.
- **Full training state**: full checkpoints preserve model weights, optimizer state, scheduler
  state, gradient scaler state, current step and epoch, gradient-accumulation position, dataset
  cursor and deterministic ordering state, Python/NumPy/PyTorch CPU RNG states, CUDA RNG states
  when applicable, training and model architecture snapshots, dataset/pipeline/tokenizer
  references, strategy, precision and device metadata, and current metrics. Saving and resuming
  happen only at safe optimizer-step boundaries; the dataset cursor resumes without repeating or
  skipping sequences.
- **Atomic writes**: the manager validates state and placement, serializes into a unique staging
  folder under `ARTIFACT_ROOT/staging/checkpoints/<uuid>/`, computes SHA-256 hashes and sizes,
  validates the serialized bundle, writes the manifest, and finalizes atomically into the
  content-addressed store and database. Existing checkpoints are never overwritten, incomplete
  writes are never listed as valid, and failed writes leave previous checkpoints intact.
- **Types**: full resumable checkpoints, weights-only checkpoints, best-validation, latest, and
  manually requested checkpoints are distinguished by type/trigger and badges. Weights-only
  checkpoints never claim optimizer, scheduler, RNG, cursor, or progress restoration.
- **Integrity and security**: SHA-256 checks on the archive, manifest, and every required
  member; manifest/schema validation; file-size limits and required-member checks; missing-file,
  corruption, CRC, and checksum-mismatch detection; ZIP member-name allow-list and path-traversal
  rejection; owner/model/job isolation; explicit deletion confirmation; audit events. No
  checkpoint file executes code, and client paths are never accepted.
- **Retention and storage reporting**: configurable keep-latest, keep-best, keep-manual,
  pin, and in-use protections plus the only-valid-resumable safety rule. Pinned and in-use
  checkpoints cannot be deleted; automatic cleanup records audit events and cleans unreferenced
  artifacts. `GET /api/v1/training/checkpoints/storage` reports storage usage and counts.
- **Resume and compatibility**: full resume creates a new queued job and requires a verified
  full resumable checkpoint from a terminal source job with the same model/architecture,
  tokenizer, dataset/pipeline artifact, strategy, precision, device, and configuration hash,
  with remaining steps. Incompatible targets report explicit blockers. Weights-only loading
  creates a queued step-0 job and never restores training progress.
- **API and Training Center UI**: authenticated owner-scoped endpoints under `/training`: list
  checkpoints, storage, detail, verify, pin/unpin, delete with `confirm=true`, resume, and
  request a manual checkpoint on a job. The Training Center checkpoint panel shows history,
  latest/best/pinned/in-use/type/trigger badges, step, epoch, tokens, losses, creation and
  verification timestamps, sizes, integrity status, manifest details, compatibility blockers,
  global storage, and verify/pin/unpin/resume/load-weights/delete-confirmation/manual actions.
- **Tests**: `backend/tests/test_checkpointing.py` covers serializer round-trips without pickle,
  dataset cursor continuity, exact engine resume mid-epoch with accumulation, validator
  corruption/missing/checksum/traversal cases, compatibility blockers, and retention
  protections. `backend/tests/test_checkpoint_api.py` covers CPU end-to-end stop/restore/continue
  exact state equivalence, corruption/missing/traversal, manual requests, weights-only, pin,
  delete, retention, owner isolation, CSRF, audit, incompatibility, stale lease recovery,
  atomic failed writes, concurrent creation, and conditional CUDA. `backend/tests/test_postgres.py`
  includes a prepared PostgreSQL M5 lifecycle/constraint/resume test.
- **Schema**: migration `0009_checkpoint_manager` adds `checkpoints` and the training-job
  resume/manual-checkpoint columns and indexes.

### uNexus Importer (Phase 3, M7)

M7 connects the original uNexus development project to Genesis through the existing M1–M6
registries. It is provider-generic (`provider=unexus` selects ON-U-001 profile comparisons); no
second model, tokenizer, dataset or checkpoint system is created. The original source is always
opened read-only and is never renamed, modified, deleted or overwritten.

- **Source configuration.** Set `GENESIS_UNEXUS_SOURCE_DIR` to an authorized read-only source
directory or `.zip` archive, or supply an authorized `source_path` in an owner-scoped scan
request. If neither is available the workflow reports the source as unavailable; it never
invents files. Source files are read through a bounded scanner with per-file/total/file-count/
archive-size/member/compression-ratio limits.
- **Staged workflow (`/imports`).** 1) Select source and project; 2) scan files read-only;
3) inspect compatibility; 4) preview the import; 5) select components and confirm explicitly;
6) execute; 7) verify artifacts; 8) register resources; 9) display the final report. Partial
imports continue when an independent component (for example a missing tokenizer) fails, and
every failed file/component appears in `failed_items`; nothing is silently skipped.
- **Inventory.** Each discovered file records relative path, type, size, SHA-256, modification
time, import compatibility and verification status. Symlinks are never followed; path traversal,
absolute paths, encrypted/oversized/high-ratio archives, archive symlinks and duplicate members
are rejected (`unsafe_archive`). A source change after scan blocks execution with `409
source_changed`; verification re-checks the source against the scanned snapshot.
- **Architecture (M1).** Reads the source configuration (including nested model/architecture
sections and common key aliases), preserves it verbatim, and generates a normalized `ModelConfig`
only when all required fields are present and valid. It compares against the documented ON-U-001
profile (8 layers, hidden 512, 8 heads, FF 1408, SwiGLU, RoPE, RMSNorm, context 2048, vocabulary
16,000, tied embeddings, no bias, ~33,890,816 parameters) and records every discrepancy. Field
provenance distinguishes `source_verified`, `verified_tokenizer_artifact`,
`documented_reference`, `source_config`, `documented_profile` and `missing`; documented values
never silently replace source values. Invalid/incomplete configurations are `Incompatible` and
import as explicit failures. The imported model is registered in Model Studio with its series,
parameters, tokenizer link, artifacts, provenance and verification state.
- **Tokenizer (M2).** Detects `tokenizer.json`, inspects algorithm, vocabulary, special tokens,
normalizer, pre-tokenizer and decoder, verifies checksum, and requires real encode/decode output
before registering an immutable tokenizer version linked to the imported model. A missing or
malformed tokenizer is reported with its exact reason, is never fabricated, and independent
components continue.
- **Datasets (M3).** Discovers JSONL, JSON, TXT, CSV, and Parquet when `pyarrow` is installed
(this environment reports Parquet unsupported); existing Genesis JSONL artifacts can also be
consumed as JSONL. Records stream one at a time and are inserted in batches without loading the
whole dataset into memory. Original bytes are preserved in the Artifact Store with SHA-256.
Document/record counts, malformed counts, empty counts, duplicate counts (duplicates are kept
and marked `is_duplicate`), character counts and real token counts with a verified tokenizer are
reported. Source-declared train/validation/test labels are preserved on records and in the
version split manifest; nothing is cleaned, deduplicated or removed automatically. Compatibility
(`Compatible`, `Compatible with warnings`, `Incompatible`, `Unverified`) checks tokenizer
presence/agreement, vocabulary, context length and training-config sequence length before import.
- **Weights (Artifact Store).** Safetensors is preferred and parsed in pure Python (header, dtype,
shape, offsets, integrity). Tensor names and shapes are validated against the expected state
dictionary from the normalized architecture, including tied `lm_head` tolerance. Missing or
unexpected tensors, shape mismatches and parameter totals are reported; `loadable` is only true
after validation. Weights are stored as Artifact kind `weights` without overwriting existing
models; incompatible/missing weights produce failed items.
- **Checkpoint safety and conversion (M5).** PyTorch `.pt/.pth/.ckpt/.bin/.pkl/.pickle` files are
never deserialized with pickle. The API inspects ZIP containers and `pickletools.genops`
allow-listed globals in pure Python, rejects legacy/raw pickle and unsafe globals without
executing code, and reports genuine PyTorch ZIP archives as structural `inspection_only`
(no weights import, no training state claim). Safe checkpoint conversion uses a JSON checkpoint
descriptor contract documented below with safe weights (safetensors), optional safe typed state
JSON `{"__tensor__": key}` references and optional `state_tensors.safetensors`. A full resumable
plan requires a complete verified optimizer/scheduler/scaler/RNG/dataset-cursor/gradient-
accumulation state at a safe boundary; otherwise it degrades explicitly to weights-only
(`weights_only_fallback`) and is never resumable. Converted bundles use the native M5
`.gckpt` archive (`genesis.checkpoint.v1`) with source provenance, SHA-256 checksums, manifest,
architecture/tokenizer/training-config/dataset/pipeline validation, missing-state reporting and
explicit `resumable` flags. Existing checkpoints are never overwritten, and missing optimizer,
RNG or progress state is never invented.
- **Training history.** Imports JSON/JSONL training metadata (steps, tokens, train/validation
loss, learning rate, throughput, duration, precision, batch configuration, sequence length,
dataset/checkpoint references, best/latest checkpoint) preserving source timestamps. Source-
reported metrics are stored with origin `source_reported`; nothing is fabricated when fields are
missing, and imported runs are registered as **historical runs not executed by Genesis**
(`result_metadata.imported_historical=true`, `genesis_executed=false`). They appear in Training
Center with these badges and are separate from newly executed or resumed Genesis jobs.
- **Controlled resume.** Only a verified full resumable imported checkpoint can create a new
Genesis training job through `POST /api/v1/imports/{id}/resume` (from Import Manager). The new
job starts from the checkpoint step, references the checkpoint, and does not alter the imported
historical run. Weights-only or incomplete checkpoints return `409 checkpoint_not_resumable`.
- **Provenance and verification.** Every imported resource stores original project identifier,
source directory identifier, source label, original relative path, original SHA-256, import
timestamp, importer version, normalized resource ID, verification status, warnings and details.
`GET /api/v1/imports/provenance` and the import report expose traceability from Genesis models,
tokenizers, datasets, pipeline runs, artifacts, checkpoints and training jobs back to the
source. Verification (`POST /api/v1/imports/{id}/verify`) re-hashes artifacts and checks the
source snapshot unchanged; tampered artifacts are marked failed. Audit events cover scan,
confirm, import outcome, verification and checkpoint-based resume.
- **uNexus project page (`/unexus`).** Shows model identity, architecture, parameter count,
tokenizer, datasets, weights, checkpoints, historical training runs, validation metrics,
provenance, verification status, compatibility warnings and limitations, linking to Model
Studio, Dataset Manager, Tokenizers and Training Center instead of duplicating them.
- **Schema.** Migration `0011_source_imports` adds `source_imports` and `imported_resources`.

#### Checkpoint descriptor contract (safe conversion)

A source checkpoint is eligible for conversion only when a JSON descriptor explicitly identifies
safe component files inside the same authorized source:

```json
{
  "checkpoint_type": "full",
  "step": 2000,
  "epoch": 1,
  "tokens_processed": 49152000,
  "trigger": "latest",
  "weights": "../weights/model.safetensors",
  "state": "full_state.json",
  "state_tensors": "full_state_tensors.safetensors",
  "metrics": {"train_loss": 2.31, "validation_loss": 2.44}
}
```

- Descriptor paths are relative to the descriptor, must stay inside the source, and must be
  safetensors/JSON; other extensions are rejected. M5 triggers are `interval`, `manual`, `best`,
  `final`; source `latest` maps explicitly to `final`.
- Without `state`, the plan is verified `weights_only` (non-resumable). A descriptor asking for
  full state without `state_tensors` degrades to `weights_only_fallback` (non-resumable).
- `state.json` must contain the typed M5 training-state fields: `contract_version`, `job_id`,
  `config_hash`, `step`, `epoch`, `tokens_processed`, `optimizer_state` (parameter states and
  param groups), `scheduler_state`, `rng_state` (with the torch RNG tensor marker), `progress`
  (including `dataset_cursor`), and `gradient_accumulation.safe_boundary=true` with
  `micro_steps_done=0`. Optimizer tensors and RNG tensors live in `state_tensors.safetensors`
  and are referenced as `{"__tensor__": "optimizer.exp_avg.0"}`; raw inline tensor data is not
  accepted. Unknown/unsafe values are rejected; missing components are recorded, never invented.
- Conversion requires real imported model, tokenizer, dataset pipeline artifact and historical
  training run references so that M5 compatibility (config hash, model version, strategy,
  precision, dataset artifact checksum, tokenizer checksum, remaining steps) is validated before
  a checkpoint is marked verified/resumable. Converted archive members are exactly
  `manifest.json`, `model.safetensors`, `state.json` and optional `state_tensors.safetensors`,
  packaged and re-validated with the native M5 writer/validator.

### GPU Watcher and notifications (monitoring only)

- **Compute environments** (Google Colab, local GPU, remote Linux) are created in **Operate →
  GPU Watcher**. Creation returns a one-time pairing code (10-minute default TTL, stored only as
  a SHA-256 hash). The owner can issue a new code (revoking previous tokens) or revoke the
  environment.
- **Official agent** (`agent/gpu_watcher_agent.py`, standard library only) exchanges the code for
  a temporary bearer token (60-minute default TTL, stored hashed), then sends heartbeats every
  15 seconds and a best-effort disconnect report. It calls `nvidia-smi` and reports only agent
  version, runtime status, declared workload, and GPU name/memory/utilization.
- **Explicit Colab flow** — open `agent/colab_genesis_agent.ipynb` in your own Colab account, set
  `GENESIS_API_URL`, run the cells, and enter the pairing code. Genesis never automates Google
  login, inspects private account data, bypasses Colab restrictions, launches a runtime, or
  exposes inbound shell access. See [agent/README.md](agent/README.md).
- **Honest state model** — environment status `pending` / `connected` / `disconnected` /
  `revoked`; runtime `unknown` / `active` / `terminated`; workload `unknown` / `idle` /
  `genesis_job` / `external`; GPU status `available` / `occupied` / `unknown`.
- **Stale handling** — if no valid heartbeat arrives within the timeout (45 seconds by default),
  owner reads mark the environment disconnected, GPUs become `unknown`, and an event is
  recorded. A disconnected, stale, pending, or revoked environment never reports a GPU as
  available.
- **Availability rule** — a GPU is available only when the environment is fresh and connected,
  runtime is active, declared workload is idle, utilization is at most 10%, and used memory is at
  most 10% of total. Missing metrics or an unknown workload produce `unknown`.
- **Notifications** — internal notification center with unread state, mark read / mark all read,
  per-category preferences, and dedupe keys that suppress duplicate notifications. Categories:
  GPU available, GPU unavailable, session disconnected, environment recovered, runtime
  terminated, job interrupted, pending job eligible, hardware changed.
- **Pending job inspection** — queued `training.run` jobs are checked against each connected
  environment for model architecture, memory requirement, dataset/artifact availability, and
  compute compatibility. Eligible jobs and reasons for ineligible jobs are shown. **No job is
  started automatically**; explicit user authorization is required.
- **UI** — GPU Watcher page (environments, one-time pairing code, hardware, last heartbeat,
  runtime/workload, eligible pending jobs, events), topbar compute indicator and unread bell,
  notification center, and real compute data on Overview. Unverifiable data is shown as
  `Unknown` or `Disconnected`.
- **Tests** — `backend/tests/test_compute_watcher.py` covers pairing, connection, GPU detection,
  available/occupied states, stale heartbeats, disconnect/recovery, runtime termination and
  recovery, hardware changes, token expiration/revocation, rate limits, notification preferences
  and dedupe, eligible jobs without auto-start, running job interruption, and no-PyTorch import.

### Dataset Manager

- Create dataset collections per project and import immutable versions from **TXT, JSONL
  (`.ndjson`), CSV, and JSON** files in UTF-8 (BOM accepted).
- Source files are stored unchanged in a content-addressed artifact store keyed only by SHA-256,
  deduplicated per owner, and removed when no version references them.
- Real import statistics: records, unique records, duplicates (case-sensitive after whitespace
  normalization), empty rows, malformed rows with up to 20 line/reason examples, characters, and
  source size. The dataset version row keeps `token_count = null`; real token counts are stored
  separately per tokenizer version in `dataset_tokenizations` and shown in Tokenization on the
  dataset detail page. Nothing is estimated from characters or words.
- Browse parsed records with text search, split filter, duplicate filter, and pagination.
- Create reproducible **train / validation / test splits** (`sha256-bucket-v1`): duplicates are
  excluded, each unique record is assigned by SHA-256 of `seed:record_index`, and the manifest
  (algorithm, seed, ratios, counts, source hash) is stored with the version. Defaults are
  90 / 5 / 5 with seed 42.
- Archive, restore, and delete datasets. Archived datasets keep versions, samples, and split
  manifests and reject imports and split changes with 409.

### Tutorial

- Permanent **Tutorial** section in the main navigation with **56 available lessons** across
  seven categories (Getting Started, Model Development, Datasets, Training, Compute,
  Integrations, Experiments & Checkpoints) covering every major page in the app. Training,
  checkpoint, experiment, evaluation, pipeline, tokenizer, import, monitoring, and help lessons
  all describe real implemented features; no lessons remain planned.
- **Start from the beginning** onboarding: a prominent hero on the Tutorial page, an Overview
  header action and first-run banner, and a permanent sidebar shortcut open a full guided
  onboarding that builds a model from zero step by step (project, model, versions, dataset,
  splits, tokenizer, tokenizer link, pipeline artifact, Genesis Compute Agent, training job,
  checkpoints, evaluations, experiments, Scheduler, import tools, Drive, monitoring, and setup).
- **Interactive guided mode on every lesson** with step-jump buttons, a step selector, progress
  bar, previous/next navigation, visual page maps with highlighted targets and numbered
  callouts, and validated practice text/textarea fields with hints, `Use example` helpers,
  error/success feedback, and optional fields.
- **Pulsing click targets** on guided steps name the exact button, where it lives, a direct route
  link, a note, and an `I clicked it` confirmation so users can see exactly where to press in the
  app.
- Search across titles, summaries, keywords, and lesson text, plus filters for category,
  difficulty (Beginner, Intermediate, Advanced), and status. Estimated reading time, step-by-step
  sections, previous and next lesson links, and links that open the matching Genesis section.
- **Beginner learning path** with 16 practical steps from onboarding to preserved checkpoints,
  evaluations, scheduling, and Google Drive model import. Requirement steps unlock as real
  workspace state is created.
- **Saved progress** in the database per workspace owner (`GET/PUT /api/v1/tutorial/progress`).
  Practical lessons complete only when real workspace state meets their requirement. Manual
  lessons are marked complete or incomplete by the user.
- **Contextual help links** on Overview, Projects, project detail, Model Studio, model detail,
  Dataset Manager, dataset detail, Tokenizers, tokenizer detail, GPU Watcher, Notifications,
  Settings, and other module pages.
- Lesson definitions: **U-Series** are original models developed from scratch; **D-Series** are
  models derived from existing models and adapted for GCG; **N-Series** are Nexus supermodels
  that combine or orchestrate multiple existing models. Compute lessons describe the implemented
  monitoring flow and state that Colab and GPU Watcher are user-initiated, monitoring-only, and
  never start jobs automatically.

### Shared platform services

- **Model Registry** — `models` and `model_versions` with owner, project, status, and immutable
  versions.
- **Artifact Storage** — local content-addressed store under `backend/data/artifacts` by default.
  Artifact kinds are `dataset_source`, `model_config`, `checkpoint`, `export`, `other`,
  `tokenizer` (M2), and `dataset_pipeline` (M3). M4 reads verified pipeline artifacts. M5 writes
  verified `.gckpt` archives with kind `checkpoint`; staging folders use generated IDs, and
  unreferenced artifacts are cleaned up.
- **Job System** — common `jobs` table. Dataset imports create and execute a job inline with real
  `queued → running → completed/failed` transitions. Tokenizer training and dataset tokenization
  create queued job rows and execute through FastAPI background tasks. M3 dataset pipeline jobs
  have durable run records, leases, heartbeats, `interrupted` recovery, and an optional standalone
  worker (`python -m app.worker`). M4 training jobs persist in `training_jobs` with a mirrored
  `jobs` row (`kind="training.run"`), have `queued`/`preparing`/`running`/`validating`/
  `cancelling`/`completed`/`failed`/`cancelled`/`interrupted` states, leases/heartbeats, explicit
  dispatch, safe cancellation, and an optional standalone worker
  (`python -m app.worker.training_worker`). The Training Center is the first jobs UI; GPU Watcher
  still reads queued `training.run` rows without starting them. M5 adds checkpoint request
  fields, resume linkage (`resumed_from_checkpoint_id`, `resume_mode`), and in-use checkpoint
  protection to the same worker lifecycle.
- **Audit Log** — append-only `audit_events` for project, model, version, dataset, version, job,
  artifact, model initialization, tokenizer training/import/export/deletion, dataset
  tokenization, dataset pipeline queue/progress/cancel/resume/completion, training job queue/
  start/cancel/completion/failure/interrupt/cancellation, checkpoint verify/pin/unpin/manual
  request/resume/delete/retention/failed-write, model tokenizer links, and GPU Watcher actions.
  Events survive resource deletion. Authentication events are not recorded yet.
- **Resource Manager** — `GET /api/v1/resources` reports artifact storage use and limits and
  workspace counts; M5 adds owner-scoped checkpoint storage reporting at
  `GET /api/v1/training/checkpoints/storage`. GPU and compute quotas are not enforced in this
  build.

### Operations and security

- **PostgreSQL is required in production.** `GENESIS_ENVIRONMENT=production` rejects SQLite
  and uses `GENESIS_DATABASE_URL=postgresql+psycopg://...`. The one-command installer creates
  PostgreSQL, the role/database and `/etc/genesis/genesis.env` automatically. The API also
  serves the built frontend (`GENESIS_FRONTEND_DIR`), so no domain or reverse proxy is needed.
  Plain HTTP is allowed only with `GENESIS_ALLOW_INSECURE_HTTP=true` and
  `GENESIS_COOKIE_SECURE=false`; HTTPS remains recommended on untrusted networks.
- **PostgreSQL tests** (`tests/test_postgres.py`: end-to-end API, backup/restore, M5
  checkpoints and M6 worker orchestration) run when `GENESIS_TEST_POSTGRES_URL` points to a
  disposable PostgreSQL database; they are skipped otherwise.
- **Backup, verify, and restore CLI** for the database and artifact store, for SQLite and
  PostgreSQL.
- **Upload and storage limits** enforced on declared and streamed request bodies, with
  allow-listed dataset formats, record limits, character limits, and a total storage cap.
- **Production defaults** hide API docs unless explicitly enabled. See
  [docs/SECURITY.md](docs/SECURITY.md) for the full review, residual risks, and deployment
  checklist.

The target architecture, data model, connector design, security model, and phase plan are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The security review is in
[docs/SECURITY.md](docs/SECURITY.md). The Phase 3 plan is in
[docs/PHASE3_PLAN.md](docs/PHASE3_PLAN.md).

## Project structure

```text
GCG Genesis/
├── agent/
│   ├── gpu_watcher_agent.py        # Official user-initiated GPU Watcher agent (stdlib only)
│   ├── colab_genesis_agent.ipynb   # Colab notebook that writes and runs the agent
│   └── README.md
├── backend/
│   ├── alembic/
│   │   └── versions/               # 0001 foundation, 0002 phase2 platform, 0003 tutorial,
│   │                               # 0004 model initializations, 0005 compute watcher,
│   │                               # 0006 tokenizer manager, 0007 dataset pipeline,
│   │                               # 0008 training engine, 0009 checkpoint manager
│   ├── alembic.ini
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py             # Database, session, and CSRF dependencies
│   │   │   ├── router.py
│   │   │   └── routes/             # auth, projects, overview, models, datasets,
│   │   │                           # dataset_pipeline, tokenizers, training, checkpoints,
│   │   │                           # platform, tutorial, compute, notifications, health
│   │   ├── core/                   # config, security, errors, storage, middleware, logging
│   │   ├── db/                     # SQLAlchemy base, engine/session, UTCDateTime type
│   │   ├── engine/                 # config.py (M0), registry.py, architectures/, initialization.py,
│   │   │                           # presets.py, init_cli.py (M1), tokenizers/ (M2), data/ (M3),
│   │   │                           # training/ (M4), checkpointing/ (M5); never imported as a
│   │   │                           # requirement by web routes
│   │   ├── worker/                 # durable dataset pipeline worker and training worker/CLIs
│   │   │                           # (M5 durable checkpoint handler runs inside training worker)
│   │   ├── models/                 # users, sessions, projects, models, model_initializations,
│   │   │                           # datasets, dataset_pipeline, tokenizer, training, checkpoint,
│   │   │                           # jobs, artifacts, audit, tutorial, compute, notifications
│   │   ├── ops/                    # backup / verify / restore CLI
│   │   ├── schemas/                # Pydantic request and response contracts
│   │   ├── services/               # auth, project, overview, model, model_params, dataset,
│   │   │                           # artifact, job, audit, resource, tutorial, initialization,
│   │   │                           # compute, notification, tokenizer, dataset_tokenization,
│   │   │                           # dataset_pipeline, tokenizer_tasks, training_service,
│   │   │                           # checkpoint_service
│   │   └── main.py                 # FastAPI app factory, middleware, lifespan
│   ├── tests/                      # API, auth, project, model, dataset, tokenizers, initialization,
│   │                               # dataset pipeline, training engine/API, checkpointing/API,
│   │                               # compute watcher, platform, tutorial, engine config, backup,
│   │                               # Postgres
│   ├── .env.example
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── layout/             # App shell, sidebar, top bar (compute indicator, bell)
│   │   │   ├── projects/           # Shared create/edit project modal
│   │   │   ├── models/             # Model, import, version, and tokenizer link panels/modals
│   │   │   ├── datasets/           # Dataset, import-version, tokenization, and pipeline panels
│   │   │   ├── tokenizers/         # Train/import/uNexus modals and text inspector
│   │   │   ├── training/           # Training job modal, real loss chart, checkpoint panel
│   │   │   ├── tutorial/           # Contextual help links to tutorial lessons
│   │   │   └── ui/                 # Buttons, fields, dialogs, alerts, table primitives
│   │   ├── context/                # Auth and toast providers
│   │   ├── features/
│   │   │   ├── auth/               # First-run setup and sign-in screen
│   │   │   └── settings/           # Resources and Audit log panels
│   │   ├── lib/                    # Typed API client, types, formatting, tutorial catalog
│   │   ├── pages/                  # Overview, projects, models, datasets, Tokenizers,
│   │   │                           # TokenizerDetail, Training, GPU Watcher, Notifications,
│   │   │                           # tutorial, tutorial lesson, settings, upcoming, 404
│   │   ├── App.tsx
│   │   ├── index.css
│   │   └── main.tsx
│   ├── index.html
│   ├── package.json
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   └── vite.config.ts
├── docs/
│   ├── ARCHITECTURE.md
│   ├── PHASE3_PLAN.md
│   └── SECURITY.md
└── README.md
```

## Requirements

- Python 3.11 or newer (developed on Python 3.13)
- [uv](https://docs.astral.sh/uv/) for the Python environment (pip works too)
- Node.js 20 or newer and npm
- For PostgreSQL backups: `pg_dump` and `pg_restore` on `PATH`
- For model initialization, M4 training execution, M5 checkpoint serialization, and training
  tests: PyTorch, installed only through the optional `worker` extra (CPU or CUDA wheel as
  appropriate). The web backend does not import or require PyTorch or CUDA.
- For Tokenizer Manager runtime actions: Hugging Face `tokenizers>=0.20,<1.0` (installed as
  `0.23.3` in the worker extra). The API starts without it; tokenizer actions report a clear
  dependency error when it is missing. Do not upgrade to tokenizers 1.x for training: 1.x removed
  the Python training API used by M2.

## Run locally

Open two terminals from the repository root.

### 1. Backend

```bash
cd backend
uv venv
uv pip install -e ".[dev]"
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Without uv:

```bash
cd backend
python -m venv .venv
# Windows Git Bash: source .venv/Scripts/activate
# macOS/Linux:      source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API starts on `http://127.0.0.1:8000`. It runs Alembic migrations on startup and creates
`backend/data/genesis.db` and `backend/data/artifacts/` by default. Interactive API docs are at
`http://127.0.0.1:8000/api/v1/docs` in development.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to `http://127.0.0.1:8000`, so the browser uses
one origin for the session cookie. `127.0.0.1` is a local address: these servers are not
published on the Internet.

On first launch, the app asks you to create the workspace owner. Passwords need at least 12
characters. There is no public sign-up after setup.

### 3. Optional worker dependencies (model initialization, tokenizers, and training)

The API and web app run without PyTorch. To run model initialization, real training execution,
the CLIs, and the M1/M4 tests, install the worker extra into the backend environment (or a
separate worker environment):

```bash
cd backend
uv pip install -e ".[worker]"
# If you need a specific CPU or CUDA build, install the matching PyTorch wheel for your
# platform first, then install the extra without replacing it.
uv run python -m app.engine.init_cli --preset unexus_v01_equivalent
```

The `worker` extra adds `torch>=2.5`, `safetensors>=0.4`, and `tokenizers>=0.20,<1.0`. `torch` is
used by M1 initialization and M4 training, `tokenizers` by M2 (training, import validation,
inspection, encoding, export, and M3/M4 tokenization), and `safetensors` by M5 checkpoints for
model weights and tensor state. M2 tokenizer training/import and dataset token counting still
run as queued FastAPI background tasks in this build; M3, M4, and M5 have durable run/job or
checkpoint records and standalone workers.

### 4. Training worker (Phase 3, M4)

`POST /api/v1/training/jobs/{id}/start` explicitly dispatches a queued job. By default the API
runs the same worker code inline as a FastAPI background task
(`GENESIS_TRAINING_INLINE_EXECUTION=true`). For a separate worker process, set
`GENESIS_TRAINING_INLINE_EXECUTION=false` for the API and start the standalone worker from
`backend/` with the worker extra installed:

```bash
cd backend
GENESIS_TRAINING_INLINE_EXECUTION=false uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# In a second terminal:
cd backend
uv run python -m app.worker.training_worker --worker-id local-worker
# Process at most one dispatched job and exit:
uv run python -m app.worker.training_worker --once
```

The worker claims only queued jobs with `dispatch_requested=true` for the owner/session database
configured by `GENESIS_DATABASE_URL` (and artifact root `GENESIS_ARTIFACT_ROOT`). It needs
read/write access to that database and artifact root. PyTorch is required; without it the worker
reports `training_worker_dependency_missing`. Inline execution is the local-development default.
A CUDA GPU is optional; `auto` selects CUDA only when genuinely available and otherwise uses
CPU. No long-running training job is started automatically by the API, GPU Watcher, or tests.
Training Center controls are in `/training` in the web UI.

### 5. Checkpoint Manager operations (Phase 3, M5)

M5 checkpoints live inside the Training Center job detail: open a job to inspect durable
checkpoints, verify integrity, pin/unpin, request a manual full or weights-only checkpoint,
resume from a verified full checkpoint, load weights only, and delete with confirmation. The
standalone worker must have the same database and `GENESIS_ARTIFACT_ROOT` as the API. Checkpoint
files are stored under the artifact root (`sha256/...`) and staging folders under
`staging/checkpoints/<generated-id>/`; a failed write never replaces a previous valid checkpoint.
`GENESIS_CHECKPOINT_KEEP_LATEST` (default 3), `GENESIS_CHECKPOINT_KEEP_BEST` (default 3),
`GENESIS_CHECKPOINT_KEEP_MANUAL` (default true), and `GENESIS_CHECKPOINT_STORAGE_LIMIT_BYTES`
(default 1,000,000,000) control retention and reporting. Full resume needs a verified full
checkpoint from a terminal source job with compatible architecture, tokenizer, dataset/pipeline
artifact, strategy, precision, device, configuration hash, and remaining steps; weights-only
loading starts at step 0 and never claims optimizer or progress restoration.

### 5c. uNexus Importer operations (Phase 3, M7)

```bash
# Backend (from backend/; create backend/.env from .env.example first)
# Optional read-only source directory or ZIP (leave unset when originals are absent):
#   GENESIS_UNEXUS_SOURCE_DIR=C:/path/to/unexus-v01
cd backend
uv run --no-sync alembic upgrade head
uv run --no-sync uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Frontend (from frontend/)
npm install
npm run dev
```

Open `http://127.0.0.1:5173/imports` (Import Manager) and `/unexus` (uNexus project view).
The same workflow is available through the API (session cookie + `X-CSRF-Token` on POSTs):

```text
GET  /api/v1/imports/source        read configured source state
GET  /api/v1/imports/profile       documented ON-U-001 profile and supported formats
POST /api/v1/imports/scan          {project_id, source_path?, provider:"unexus", project_identifier?}
GET  /api/v1/imports/{id}          stored inventory, preview, selection, report
POST /api/v1/imports/{id}/import   {confirm:true, selection:{...}} (requires explicit confirmation)
POST /api/v1/imports/{id}/verify   re-hash artifacts and confirm source unchanged
GET  /api/v1/imports/{id}/resources  provenance links for one import
GET  /api/v1/imports/provenance?resource_type=...&resource_id=...
GET  /api/v1/imports/projects/{project_id}?provider=unexus   uNexus project view
POST /api/v1/imports/{id}/resume   {checkpoint_id, mode:"full"} create a controlled new job
```

Source import limits are configurable in `backend/.env`:
`GENESIS_SOURCE_IMPORT_MAX_FILE_BYTES` (default 2,000,000,000),
`GENESIS_SOURCE_IMPORT_MAX_TOTAL_BYTES` (default 10,000,000,000),
`GENESIS_SOURCE_IMPORT_MAX_FILES` (default 500),
`GENESIS_SOURCE_IMPORT_ARCHIVE_MAX_BYTES` (default 500,000,000),
`GENESIS_SOURCE_IMPORT_ARCHIVE_MAX_MEMBERS` (default 1,000), and
`GENESIS_SOURCE_IMPORT_MAX_COMPRESSION_RATIO` (default 1,000). Uploaded dataset limits
(`GENESIS_MAX_DATASET_RECORDS`, `GENESIS_MAX_STORAGE_BYTES`) still apply to imported datasets
and artifacts. Parquet import requires the optional `pyarrow` package; when it is not installed
the preview reports Parquet as unsupported instead of guessing.

Tests and checks:

```bash
cd backend
uv run --no-sync pytest -q -p no:cacheprovider -o addopts="" tests/test_m7_imports.py
uv run --no-sync pytest -q -p no:cacheprovider -o addopts=""
uv run --no-sync alembic check
cd ../frontend
npm run build
```

Known uNexus limits: no real ON-U-001 source files are in this repository, so the real-source
import remains pending; the fixture E2E test uses genuine small artifacts and identifier
`ON-U-FIXTURE-001`, never claiming ON-U-001 was imported. Genuine PyTorch `.pt` archives are
inspected structurally only (not loaded or unpickled); conversion uses the documented safe
descriptor contract above. Parquet requires optional `pyarrow`. CUDA and PostgreSQL verification
require an environment that provides them.

### 5b. M6 Worker System, Scheduler, Experiments, and Evaluations

The API stays lightweight; workers are independent processes that own PyTorch execution.

1. Start the API and frontend, then open **Workers** and register a worker. Copy the one-time
   enrollment token (shown once, expires after 10 minutes by default).
2. Enroll and run the local worker with the same database and artifact root as the API:

```bash
cd backend
uv pip install -e ".[worker]"
uv run python -m app.worker.worker --api-url http://127.0.0.1:8000   --enrollment-token gcg_wkr_enroll_... --once
# Continuous daemon (supervised child process per training job):
uv run python -m app.worker.worker --api-url http://127.0.0.1:8000   --enrollment-token gcg_wkr_enroll_...
```

For a remote worker, run the same command on the remote host with `--api-url` pointing at the
API, `GENESIS_DATABASE_URL` pointing at the shared database, and the same `GENESIS_ARTIFACT_ROOT`
(or shared storage mount). In this build remote workers require shared database and artifact
storage access; they do not use an outbound queue or object storage. The enrollment token is
exchanged once for a worker-specific bearer token; only SHA-256 hashes are stored. Rotate
credentials from Workers (the old token is revoked) or with `POST /api/v1/workers/me/rotate`.

- **Scheduler (Operate -> Scheduler):** deterministic selection by priority (`high`, `normal`,
  `low`), fairness limit per owner, worker compatibility (PyTorch, architecture, strategy,
  precision, CUDA/GPU), capacity and active reservations. Each queue item lists eligible and
  rejected workers with reasons. Jobs stay queued when no compatible worker exists.
- **Reservations:** CPU cores, RAM, GPU, and VRAM are reserved when a job is assigned and released
  on completion, failure, cancellation, requeue, worker drain/revoke/offline, or lease expiry.
- **Leases and fencing:** claiming is atomic; each claim increments a fencing token. Stale workers
  cannot write state, metrics, or checkpoints after losing ownership. Expired leases become
  `interrupted`; auto-recovery creates a new job only from a verified full resumable checkpoint
  through M5 (`POST /training/jobs/{id}/recover` also works explicitly). Weights-only checkpoints
  never resume training progress.
- **Runtime limits:** `max_runtime_minutes` is enforced at a safe optimizer boundary and capped
  by `GENESIS_WORKER_MAX_JOB_DURATION_MINUTES`; the job stops with `stop_reason=max_runtime_minutes`
  and saves a final durable checkpoint when it has completed at least one step. On cancellation,
  the worker gets `GENESIS_WORKER_GRACE_SECONDS`; if a supervised child does not stop, the worker
  terminates it and records `worker_process_terminated_after_grace`.
- **Maintenance:** Workers supports enable, disable, drain, revoke, remove, credential rotation,
  hardware/capability inspection, reported utilization, active reservations, assigned jobs, and
  event history. Drain blocks new assignments and returns queued assignments to the queue without
  terminating an active job.
- **Experiments and Evaluations:** Experiments group existing training and evaluation runs and
  compare measured metrics/configurations without duplicating artifacts. Evaluations run real
  CPU FP32 forward passes (`torch.no_grad()`) on the stored M3 pipeline artifact and optional M5
  weights, and store loss, perplexity, token/sequence counts, and throughput. Training loss alone
  never proves model quality.
- **Live events:** persistent `job_events` with integer cursor pagination via REST
  (`GET /api/v1/training/jobs/{id}/events`) remain the source of truth. The optional WebSocket
  `/api/v1/ws/events` uses the session cookie, owner-scoped filters (`job_id`, `worker_id`,
  `evaluation_run_id`), `after_id` cursor replay, reconnect/resume, heartbeats, message rate
  limiting, and cleanup. Training Center falls back to REST polling if WebSockets are unavailable.

Tests (M6):

```bash
cd backend
uv run --no-sync pytest tests/test_worker_system.py tests/test_experiments_evaluations.py tests/test_event_stream.py
```

### 6. GPU Watcher agent (optional)

Create an environment in **GPU Watcher**, copy the one-time pairing code, then either run the
Colab notebook or the agent locally:

```bash
python agent/gpu_watcher_agent.py \
  --api-url http://127.0.0.1:8000 \
  --pairing-code gcg_pair_... \
  --once
```

Without `--once`, the agent heartbeats every 15 seconds until stopped and sends a best-effort
disconnect report on Ctrl+C. The agent uses only the Python standard library and calls
`nvidia-smi` when available. It does not start jobs, accept remote commands, or read user files.
Full steps are in [agent/README.md](agent/README.md).

## Checks

```bash
# Backend test suite (PostgreSQL tests skip unless GENESIS_TEST_POSTGRES_URL is set)
cd backend
uv run --no-sync pytest

# Model initialization and training tests require the worker extra (torch); tokenizer tests need tokenizers
uv run --no-sync pytest tests/test_model_initialization.py tests/test_compute_watcher.py tests/test_tokenizers.py
uv run --no-sync pytest tests/test_training_engine.py tests/test_training_api.py

# Checkpoint Manager tests (M5)
uv run --no-sync pytest tests/test_checkpointing.py tests/test_checkpoint_api.py

# M6 Worker System, experiments, evaluations, and event stream
uv run --no-sync pytest tests/test_worker_system.py tests/test_experiments_evaluations.py tests/test_event_stream.py

# Frontend: TypeScript check and production build
cd frontend
npm run build
```

In this delivery the backend suite result with PostgreSQL tests enabled was **188 passed, 2
skipped** (skips are conditional hardware/CUDA checks on this CPU-only host). The four PostgreSQL
integration tests in `tests/test_postgres.py` passed against a temporary PostgreSQL 16.2 server:
end-to-end API flow, backup/restore, M5 checkpoints, and M6 worker orchestration. Alembic `upgrade
head`, `alembic check` (no drift), downgrade to `0005_compute_watcher`, and upgrade head again
passed on both PostgreSQL 16.2 and SQLite. The frontend `npm run build` (strict TypeScript check
plus Vite production build) passed.

Schema drift check (with an existing migrated database, or against a temporary one):

```bash
cd backend
GENESIS_DATABASE_URL="sqlite:///./data/genesis.db" uv run --no-sync alembic check
```

### PostgreSQL verification

The models, queries, and migrations target PostgreSQL as well as SQLite. The Phase 2 schema was
verified against a real PostgreSQL 16 server. To repeat the PostgreSQL tests, create a throwaway
database and point `GENESIS_TEST_POSTGRES_URL` at it:

```bash
cd backend
GENESIS_TEST_POSTGRES_URL="postgresql+psycopg://genesis:password@127.0.0.1:5432/genesis_test" \
  uv run pytest tests/test_postgres.py
```

`tests/test_postgres.py` drops and recreates its tables inside that database. Never point it at
data you want to keep. The four PostgreSQL tests cover the end-to-end API flow, PostgreSQL
backup/restore (`pg_dump`/`pg_restore`), M5 checkpoint constraints/lifecycle/resume, and M6 worker
orchestration/events/evaluations. In this delivery all four passed against a temporary PostgreSQL
16.2 server; migrations `0006`–`0008` were fixed so batch constraint changes use native
`ALTER TABLE` on PostgreSQL and only recreate tables on SQLite. Docker could not be built on the
verification host (Docker not installed); the Compose YAML was validated syntactically.

## Backup, verify, and restore

Run these commands from `backend/`. Backups contain the database and the artifact store, with a
manifest of sizes and SHA-256 hashes. Backups are **not encrypted**.

```bash
# Create a verified backup folder under backups/
uv run python -m app.ops.backup backup --output backups

# Verify an existing backup folder
uv run python -m app.ops.backup verify backups/genesis-backup-YYYYMMDD-HHMMSS

# Stop the API first. Restore overwrites the configured database and artifact files.
uv run python -m app.ops.backup restore backups/genesis-backup-YYYYMMDD-HHMMSS --force
```

- **SQLite:** uses the SQLite online backup API, so `backup` is consistent while the API runs.
  `verify` also runs `PRAGMA integrity_check`. `restore` refuses to run without `--force`,
  replaces the database atomically, and removes old WAL/SHM files.
- **PostgreSQL:** uses `pg_dump --format=custom` and `pg_restore --clean --if-exists
  --single-transaction`. Both tools must be on `PATH`.
- Restore refuses a backup whose database dialect does not match the configured database.
- The artifact store is copied on backup and restored with hash checks (existing identical
  files are not rewritten).
- Artifact files not listed in the backup manifest are not deleted by restore.

## Configuration

Copy `backend/.env.example` to `backend/.env` to change defaults. Every setting uses the
`GENESIS_` prefix.

| Variable | Default | Purpose |
| --- | --- | --- |
| `GENESIS_ENVIRONMENT` | `development` | `development`, `test`, or `production` |
| `GENESIS_DATABASE_URL` | SQLite file in `backend/data/` (dev only) | SQLAlchemy URL; **PostgreSQL is required in production** (`postgresql+psycopg://...`) |
| `GENESIS_AUTO_MIGRATE` | `true` | Run Alembic upgrades on API startup |
| `GENESIS_ALLOWED_ORIGINS` | local dev origins | Comma-separated browser origins allowed with credentials |
| `GENESIS_ALLOWED_HOSTS` | local hosts | Comma-separated host names for `Host` header validation |
| `GENESIS_COOKIE_SECURE` | `false` | Must be `true` in production unless `GENESIS_ALLOW_INSECURE_HTTP=true` (HTTP/IP, no domain) |
| `GENESIS_ALLOW_INSECURE_HTTP` | `false` | Explicit opt-in for plain HTTP without domain/TLS; cookies are not Secure |
| `GENESIS_FRONTEND_DIR` | empty | Optional built frontend directory served by the API as a single-origin web app |
| `GENESIS_AGENT_DIST_DIR` | empty (defaults to `<repo>/agent/dist`) | Directory with the compiled Compute Agent release artifacts served by `/api/v1/agent/download/*` |
| `GENESIS_AGENT_GITHUB_REPO` | `redredtidxd/GCG-Genesis` | Repository slug used for release page and download URLs |
| `GENESIS_AGENT_RELEASE_TAG` | `agent-v1.0.0` | Tag used when the release manifest has none |
| `GENESIS_SESSION_TTL_HOURS` | `168` | Session lifetime in hours |
| `GENESIS_LOG_LEVEL` | `INFO` | Log verbosity |
| `GENESIS_EXPOSE_DOCS` | `true` (development) | Serve or hide `/api/v1/docs` and `/api/v1/openapi.json`. In production it defaults to `false` unless set explicitly |
| `GENESIS_ARTIFACT_ROOT` | `backend/data/artifacts` | Shared content-addressed artifact store |
| `GENESIS_MAX_UPLOAD_BYTES` | `25000000` | Maximum dataset upload size (decimal bytes); cannot exceed the storage limit |
| `GENESIS_MAX_STORAGE_BYTES` | `500000000` | Maximum total artifact storage for the instance (decimal bytes) |
| `GENESIS_MAX_DATASET_RECORDS` | `50000` | Maximum parsed records per dataset version |
| `GENESIS_MAX_RECORD_CHARS` | `100000` | Maximum characters per parsed record |
| `GENESIS_COMPUTE_HEARTBEAT_TIMEOUT_SECONDS` | `45` | Age after which a connected GPU Watcher environment becomes stale and disconnected |
| `GENESIS_COMPUTE_HEARTBEAT_MIN_INTERVAL_MS` | `1000` | Minimum interval accepted between agent heartbeats |
| `GENESIS_AGENT_TOKEN_TTL_MINUTES` | `60` | Lifetime of a temporary agent bearer token |
| `GENESIS_PAIRING_CODE_TTL_MINUTES` | `10` | Lifetime of a one-time pairing code |
| `GENESIS_PAIRING_RATE_LIMIT_PER_MINUTE` | `20` | Pairing attempts allowed per client IP per minute |
| `GENESIS_MAX_TOKENIZER_FILE_BYTES` | `10000000` | Maximum tokenizer.json import or uNexus compatibility file size (decimal bytes) |
| `GENESIS_UNEXUS_SOURCE_DIR` | empty | Optional authorized **read-only** directory to inspect for original uNexus v0.1 tokenizer files. Empty means unavailable; compatibility stays unverified |
| `GENESIS_TRAINING_INLINE_EXECUTION` | `true` | Run the M4 training worker inline as a FastAPI background task after `POST /training/jobs/{id}/start`. Set `false` to use the standalone training worker |
| `GENESIS_TRAINING_LEASE_SECONDS` | `120` | Training job lease duration in seconds; renewed on heartbeat and steps |
| `GENESIS_TRAINING_WORKER_POLL_SECONDS` | `2.0` | Standalone training worker polling interval when no dispatched job is queued |
| `GENESIS_CHECKPOINT_KEEP_LATEST` | `3` | Number of latest full checkpoints and latest weights-only checkpoints retained per job |
| `GENESIS_CHECKPOINT_KEEP_BEST` | `3` | Number of best-validation full checkpoints protected from automatic retention |
| `GENESIS_CHECKPOINT_KEEP_MANUAL` | `true` | Keep manually requested checkpoints regardless of latest/best counts |
| `GENESIS_CHECKPOINT_STORAGE_LIMIT_BYTES` | `1000000000` | Owner-scoped checkpoint storage reporting budget (decimal bytes) |

For PostgreSQL, set for example:

```bash
GENESIS_DATABASE_URL="postgresql+psycopg://genesis:password@127.0.0.1:5432/genesis"
```

Set `VITE_API_PROXY_TARGET` before starting the Vite dev server if the API runs on another port.

## Data contracts and decisions

- **Single-owner workspace, multi-project scope.** Setup is allowed only while the user table is
  empty. Every resource carries `owner_id` as the workspace scope and belongs to a project.
  Workspace/member hierarchy for RedAI-HQ, Outnode AI, and future studios is designed as a
  conceptual layer in `docs/ARCHITECTURE.md`; it is not implemented yet.
- **Immutable versions.** Model versions and dataset versions are never edited or overwritten.
  Archive blocks new versions, imports, splits, and model initializations with 409. Delete is
  permanent and requires typing the resource identifier in the UI.
- **Model config contract.** `ModelConfig` forbids unknown fields and supports only
  `decoder_only_transformer`. Validation errors use `config.<field>` paths. Parameter counts are
  computed from the stored config in `backend/app/services/model_params.py`, with tests for
  embeddings, learned positions, GQA attention, SwiGLU/GELU, RMSNorm/LayerNorm bias, and untied
  heads.
- **Model initialization contract (Phase 3, M1).** Initialization instantiates real tensors in
  the worker process, counts parameters from the real modules, and rejects any mismatch with the
  estimate (`model_initialization_failed`). Provenance is stored in `model_initializations` with
  `weights_persisted=false`; no weights are saved and no training starts. The CLI and API only
  record metadata about initialization that actually happened.
- **Dataset import contract.** Max 25 MB upload, 50,000 records, and 100,000 characters per record
  by default. Blank values are counted as empty and not stored; rows that cannot be parsed are
  counted as malformed with up to 20 examples; duplicates are kept, flagged, and excluded from
  splits. Record indexes are zero-based over stored records; `line_no` refers to the source line.
- **Split contract.** `sha256-bucket-v1`: bucket = first 4 bytes of
  `SHA-256("<seed>:<record_index>")` modulo 10,000, then mapped to train / validation / test by
  cumulative percentages. Duplicate records get no split. Saving a new split replaces the saved
  manifest and counts.
- **Artifact contract.** Content-addressed by SHA-256; keys never include user input. File bytes
  are removed only when no `artifacts` row references the key.
- **Job contract.** Dataset imports create a job (`kind="dataset_import"`) with real state
  transitions, executed inline. M4 training jobs persist in `training_jobs` and mirror a `jobs`
  row with `kind="training.run"` and params such as `model_version_id`, `dataset_version_id`,
  `training_job_id`, and `training_config`; GPU Watcher can inspect queued training jobs but never
  starts them. The explicit owner start endpoint is the only dispatch action.
- **GPU Watcher contract.** Agent endpoints use bearer tokens only (no browser session or CSRF):
  `POST /api/v1/compute/agent/pair`, `/heartbeat`, and `/disconnect`. Owner endpoints use the
  normal session and CSRF on writes: `GET /compute/summary`, `GET/POST /compute/environments`,
  `GET /compute/environments/{id}`, `POST /compute/environments/{id}/pairing-code`,
  `POST /compute/environments/{id}/revoke`, and `GET /compute/events`. Pairing codes and agent
  tokens are stored only as SHA-256 hashes. Status is reconciled on owner reads; a stale
  environment is disconnected and GPUs become `unknown`.
- **Notification contract.** Owner-scoped notifications are created in the same transaction as
  the watcher state change. Each notification carries a dedupe key unique per owner; duplicate
  keys are ignored. Preferences suppress new notifications only, never delete existing ones.
  Owner endpoints: `GET /notifications`, `GET/PUT /notifications/preferences`,
  `POST /notifications/{id}/read`, and `POST /notifications/read-all`.
- **Tutorial progress contract.** Only owner-scoped rows in `tutorial_progress` are stored;
  lesson content is static frontend data. `PUT /api/v1/tutorial/progress/{lesson_id}` accepts a
  strict boolean `completed`. Unknown lessons return 404 `tutorial_lesson_not_found`, and
  requirement lessons return 409 `tutorial_requirement_not_met` until real workspace rows
  satisfy the requirement. All 56 shipped lessons are available, including the onboarding
  lesson, training, checkpoints, experiments, evaluations, pipeline, tokenizer, and import
  lessons. The server keeps a `PLANNED_LESSON_IDS` set (currently empty) that returns 409
  `tutorial_lesson_planned` for any future lesson whose feature is not yet available.
- **Training config contract (Phase 3, M0; extended in M4).** `TrainingConfig` rejects unknown
  fields, validates bounds and schedule rules, finite numeric values, and checks sequence length
  against the selected model context length (`training_config_invalid`). M4 adds `device`,
  `allow_cpu_fallback`, `max_epochs`, `logging_interval_steps`, and `sft_completion_only`.
  `sequence_length` must equal the selected M3 pipeline artifact length. A stable SHA-256
  `config_hash` covers model and training configuration and is stored with the job snapshot for
  checkpoint provenance. M4 executes this configuration through the training worker.
- **Error codes added in Phase 2.** `model_identifier_taken`, `model_version_taken`,
  `model_archived`, `model_not_found`, `model_version_not_found`, `dataset_identifier_taken`,
  `dataset_version_taken`, `dataset_archived`, `dataset_not_found`, `dataset_version_not_found`,
  `job_not_found`, `payload_too_large`, `storage_limit_exceeded`, plus `validation_error`.
- **Error codes added in Phase 2.5.** `tutorial_lesson_not_found`, `tutorial_lesson_planned`,
  `tutorial_requirement_not_met`, `training_config_invalid`.
- **Error codes added in Phase 3 M1 and GPU Watcher.** `model_initialization_failed`,
  `compute_environment_not_found`, `compute_environment_revoked`, `agent_token_invalid`,
  `notification_not_found`, `notification_preferences_empty`, plus rate-limit (429) and validation
  errors from the pairing and agent endpoints.
- **Error codes added in Phase 3 M2 (Tokenizer Manager).** `tokenizer_incompatible`,
  `tokenizer_not_found`, `tokenizer_not_ready`, `tokenizer_version_taken`, `tokenizer_busy`,
  `tokenizer_in_use`, `tokenizer_project_mismatch`, `tokenizer_replace_confirmation_required`,
  `tokenizer_delete_confirmation_required`, `tokenizer_artifact_corrupted`,
  `unexus_source_unavailable`, `unexus_tokenizer_incompatible`, `dataset_tokenization_exists`.
- **Error codes added in Phase 3 M4 (Training Engine).** `training_job_not_found`,
  `training_worker_dependency_missing`, `training_architecture_incompatible`,
  `training_config_invalid`, `training_strategy_invalid`, `training_type_invalid`,
  `training_sequence_length_mismatch`, `training_tokenizer_incompatible`,
  `training_vocab_mismatch`, `training_project_mismatch`, `training_train_split_empty`,
  `training_precision_unsupported`, `training_cuda_unavailable`,
  `training_device_unavailable`, `training_device_init_failed`,
  `training_insufficient_vram`, `training_out_of_memory`, `training_dataset_artifact_missing`,
  `training_dataset_artifact_corrupted`, `training_sft_labels_missing`,
  `training_sft_labels_empty`, `training_no_target_tokens`, `training_optimizer_invalid`,
  `training_scheduler_invalid`, `training_model_init_failed`, `training_lease_expired`,
  `training_failed`.
- **Tokenizer contract (Phase 3, M2).** A tokenizer row is an immutable version. Unique
  `(project_id, identifier, version)`; version history shares owner, project, and identifier.
  Trained artifacts are produced by Hugging Face `tokenizers`; imported artifacts keep the exact
  uploaded bytes and the source SHA-256 in provenance. Stored artifacts are checked against their
  recorded SHA-256 before export and inspection; a mismatch returns
  `tokenizer_artifact_corrupted`. Upload names are sanitized metadata only; stored keys derive
  from content hashes. API responses never include filesystem paths. Delete requires
  `confirm=true` and is blocked with 409 `tokenizer_in_use` while any model version or dataset
  tokenization references the tokenizer.
- **Dataset tokenization contract (Phase 3, M2).** `dataset_tokenizations` stores one real
  encoding run for a dataset version and tokenizer version: token count, document count, failed
  count, status, processing config, result metadata, and timestamps. `dataset_versions` rows and
  source artifacts are never changed. Special tokens are not added while counting. Duplicate
  records are excluded by default; `include_duplicates=true` includes them. A duplicate
  dataset/tokenizer pair returns 409 `dataset_tokenization_exists` unless `force_rerun=true`
  records a new run number.
- **Model-tokenizer link contract (Phase 3, M2).** Model versions may reference one tokenizer
  version in the same owner and project. The tokenizer must be `ready`, its algorithm must equal
  `config.tokenizer.kind` (`byte` is rejected explicitly), and its actual vocabulary must equal
  `config.tokenizer.vocab_size`. Replacing or unlinking an existing link requires
  `confirm_replace=true`; the UI shows a weights-compatibility warning before confirmation.
  Linking never changes the model architecture, parameter count, or weights.
- **Training engine contract (Phase 3, M4).** Training jobs store owner/project/model version,
  dataset version, pipeline run, tokenizer version, strategy (`causal_lm` or `sft`), training
  type (`pretraining` or `supervised_fine_tuning`), full config and snapshots, config hash,
  requested/assigned/used device, requested/used precision, fallback visibility, counts, losses,
  throughput, errors, reproducibility metadata, lease/heartbeat fields, and timestamps. A
  partial unique index blocks duplicate active jobs with the same
  `(model_version_id, pipeline_run_id, strategy, config_hash)`. Jobs are created queued with no
  dispatch; only `POST /training/jobs/{id}/start` dispatches. The worker validates references and
  artifacts again, claims with an atomic lease, and stops safely at step boundaries on
  cancellation or lease loss. Validation uses `torch.no_grad()` and never updates weights.
  Causal LM masks padding/attention-zero and `-100` labels after shifting; SFT completion-only
  masking requires aligned labels or `prompt_length` and never silently trains prompts. M5 adds
  durable verified checkpoints and resume; model and dataset artifacts are never modified.
- **Checkpoint contract (Phase 3, M5).** `genesis.checkpoint.v1` archives contain
  `manifest.json`, `model.safetensors`, `state.json`, and (full only)
  `state_tensors.safetensors`; no pickle is used. Manifest metadata includes owner, project,
  job, model/version, type (`full` or `weights_only`), trigger (`interval`, `manual`, `best`,
  `final`), resumability, step/epoch/tokens/losses, config hash, strategy, precision, device,
  architecture/model/training snapshots, dataset/pipeline/tokenizer references, and hashes/sizes
  for each member. Full checkpoints carry weights, optimizer, scheduler, gradient scaler, RNG
  states, dataset cursor, accumulation position, and progress at safe optimizer-step boundaries.
  Atomic creation never overwrites an existing checkpoint; fails leave prior checkpoints valid.
  Retention protects latest, best, manual, pinned, in-use, and the only valid resumable
  checkpoint. Deletion requires explicit confirmation and is refused for pinned or in-use rows.
  Full resume creates a queued job only after compatibility validation (architecture, model
  config, dataset/pipeline artifact, tokenizer, strategy, optimizer/scheduler, precision, device,
  configuration hash, terminal source job, remaining steps, integrity); weights-only loading
  creates a step-0 job and never claims optimizer or progress restoration. Error codes include
  `checkpoint_not_found`, `checkpoint_integrity_failed`, `checkpoint_resume_incompatible`,
  `checkpoint_not_resumable`, `checkpoint_archive_unsafe`, `checkpoint_archive_corrupt`,
  `checkpoint_member_missing`, `checkpoint_state_invalid`, `checkpoint_unsafe_boundary`,
  `checkpoint_already_exists`, `checkpoint_invalid_path`, and `checkpoint_missing`.
- **No fake data.** `dataset_versions.token_count` stays `null`; real counts live only in
  `dataset_tokenizations` and come from actual tokenizer encoding. Tokenizer training and token
  counts run in background jobs with real job rows. Training Center progress, losses, tokens,
  throughput, devices, checkpoints, and metrics come only from real worker reports; before
  execution those fields stay empty. The Overview checkpoint summary and Experiments stay
  placeholders. GPU data comes only from fresh agent heartbeats or is shown as `Unknown` /
  `Disconnected`. uNexus v0.1 compatibility stays unverified while the original files are absent.

## Current limits

- First account is the owner; later registrations are `member` accounts with isolated data. Invitations, MFA, and finer-grained roles are not implemented yet.
- Workspace hierarchy (GCG Company → Genesis → studios/projects) is conceptual, not enforced.
- Login and pairing throttles are in memory and assume one API process. Move them to Redis or the
  database before running multiple API workers.
- SQLite writes are serialized and SQLite is for local development/tests only. Production
  requires PostgreSQL. The PostgreSQL integration suite runs when `GENESIS_TEST_POSTGRES_URL`
  is set.
- Tokenizer training, import, export, and dataset token counting are implemented (M2), but they
  run as queued FastAPI background tasks inside the API process, not a durable worker. There is
  no restart recovery, lease, or progress percentage; a job in flight when the API stops stays
  `queued`/`running`/`training` until retried or reported. The Training Center covers training
  jobs, not M2 tokenizer tasks.
- Tokenizer limits: Hugging Face `tokenizers` runtime must be installed for training, import,
  inspection, export checks, and token counts (it is in the worker extra). BPE supports
  `byte_level` or `whitespace` pre-tokenization; byte-level BPE requires a requested vocabulary of
  at least `256 + special tokens` and matching byte-level decoder. WordPiece requires `[UNK]`;
  Unigram requires `<unk>` and does not accept `min_frequency`. Import accepts only BPE, WordPiece,
  and Unigram `tokenizer.json`; other model types (including `byte`-kind models and BPE-only
  external formats without `model.merges`/vocab) are rejected with a specific reason. Token
  counting reads the full stored records in memory per run and is not the M3 batching pipeline.
- Dataset imports parse in the API request. The M3 pipeline worker prepares sequence artifacts,
  and the M4 Training Center lists training jobs; there is no general jobs page for every job
  kind.
- **M5 checkpoint limitations:** full resume creates a new queued job and requires a terminal
  source job, a verified full checkpoint, matching architecture/model config/dataset pipeline
  artifact/tokenizer/strategy/optimizer/scheduler/precision/device/config hash, and remaining
  steps. Checkpoints are written only at safe optimizer-step boundaries (no arbitrary mid-step
  resume). Weights-only checkpoints and weights-only loads restart from step 0 and never restore
  optimizer, scheduler, RNG, dataset cursor, accumulation position, or training progress.
  Checkpoint storage reporting is a configured byte budget, not a filesystem quota. Manually
  requested checkpoints are saved at the next safe boundary while a job is preparing, running,
  or validating. Archived/deleted target model versions cannot resume. SFT completion-only
  training needs artifacts that include aligned `labels` or `prompt_length`; the standard M3
  pipeline artifact does not add those fields, so completion-only SFT on a plain artifact fails
  explicitly with `training_sft_labels_missing`. Only AdamW, cosine/linear/constant schedules,
  and causal LM/SFT strategies are registered. M6 implements experiments, evaluation runs,
  persistent job events, and the WebSocket live monitor. M7 implements the uNexus Importer;
  real ON-U-001 source files remain unavailable in this environment and are not fabricated.
- **CUDA was not tested in this build.** The development host had a CPU-only PyTorch build, so
  real training tests ran on CPU. CUDA detection and failure paths are covered, but the CUDA
  smoke test is skipped without a GPU. The verification host reported an NVIDIA GeForce RTX
  4060 via nvidia-smi, but the installed PyTorch was `torch 2.16.0+cpu`
  (`torch.cuda.is_available() == False`), so no real CUDA training or CUDA checkpoint restore was
  run. CPU fallback is visible and does not claim GPU-like performance. The standalone training
  worker and the API must share the same database and artifact root; multi-host worker dispatch
  and authentication are not implemented.
- Real uNexus v0.1 (ON-U-001) original source files are not present in this repository or this
  environment; `GENESIS_UNEXUS_SOURCE_DIR` is unset. M7 imports real artifacts only when an
  authorized read-only source is supplied; the fixture E2E test proves the pipeline with genuine
  small serialized artifacts (`ON-U-FIXTURE-001`) and never claims ON-U-001 was imported. The
  real ON-U-001 import remains pending. The documented architecture preset is reconstructed and
  labeled synthetic; no original uNexus file was inspected, modified or fabricated.
- PyTorch `.pt/.pth/.ckpt/.bin/.pkl/.pickle` files are never unpickled or executed. Genuine
  `torch.save` ZIP archives are only structurally inspected (`inspection_only`); weights import
  from safetensors, and full checkpoint conversion uses the safe descriptor contract documented
  above. A safe ZIP archive without a source descriptor is not converted automatically.
- M7 dataset preview tokenizes records in API requests for counts using the verified tokenizer;
  large datasets are streamed and inserted in batches, but preview token counting still spends
  request CPU proportional to corpus size. Parquet requires optional `pyarrow` (absent here).
  Source-declared split labels are preserved on records; the stored M3 `SplitManifest` schema
  reports real source counts/ratios with `duplicates_excluded=false` and its hashing algorithm
  identifier for compatibility, and does not re-split source data.
- Imported historical training runs preserve source timestamps and metrics as `source_reported`;
  Genesis does not independently recalculate historical losses or claim to have executed those
  runs. Checkpoint conversion requires historical training metadata, a matching pipeline artifact
  and a complete safe state; otherwise checkpoints remain weights-only and non-resumable.
- M7 shares the existing limits: SQLite is for single-process development; PostgreSQL tests and
  CUDA verification remain pending where those services are unavailable.
- GPU Watcher is monitoring-only. Agents pair, heartbeat, and disconnect; they do not receive
  job commands, start workloads, upload artifacts, or expose a shell. The agent token expires
  after 60 minutes by default; reconnect by issuing a new pairing code and starting the agent
  again.
- GPU Watcher remains monitoring-only for training: eligible-job checks inspect queued
  `training.run` rows, but the watcher never starts a job or provides GPU execution.
- GPU and compute quotas are not enforced; GPU Watcher only reports what agents send.
- GPU availability requires declared workload `idle` and low utilization/memory; an external
  process can still use the GPU. The agent's `--workload-kind` flag is self-reported and is not
  verified beyond nvidia-smi metrics.
- Remote runtimes must reach the Genesis URL over the network. Local development uses
  `127.0.0.1:5173` and `127.0.0.1:8000`; real Colab/remote use needs HTTPS and allowed CORS/host
  settings for the Genesis host.
- Training Center includes M4 job control, M5 checkpoint management, the M6 live monitoring
  panel, and M7 imported-historical badges. Import Manager and the uNexus project view use real
  owner-scoped M7 rows; Workers, Scheduler, Experiments, and Evaluations pages use real
  owner-scoped API data; the standalone Checkpoints page remains an explanatory placeholder
  because checkpoint controls live in Training Center.
- M6 remote workers require shared database and artifact storage access in this build. Remote
  worker hardware reports are structurally validated but not cryptographically attested. Rate
  limits are per API process. CUDA execution, CUDA checkpoint restore, and PostgreSQL M6 tests
  remain pending on an environment that provides CUDA-enabled PyTorch and PostgreSQL.
- **GCG Genesis Desktop** (Tauri 2 packaging reusing this frontend and the existing API, D1–D7)
  is a separate later milestone. It is not started in v0.7.0. When implemented, the Python
  execution worker stays separate and the standard installer will not bundle PyTorch, CUDA, or
  large ML dependencies.
- Backups are not encrypted; store them on protected storage.
- The deployment security review is in [docs/SECURITY.md](docs/SECURITY.md). Its residual risks
  and checklist must be addressed before public exposure.

## Roadmap

1. **Phase 1 — Foundation:** repository, API, database, auth, navigation, overview, projects.
   Done.
2. **Phase 2 — Models and data:** Model Studio, Dataset Manager, shared model registry, artifact
   storage, job records, audit log, resource reporting, PostgreSQL verification, backup/restore,
   security review. Done.
3. **Phase 2.5 — Tutorial:** searchable lessons, learning path, verified progress, contextual
   help, and the Phase 3 technical plan. Done.
4. **Phase 3 — Training engine:** M0 training configuration contract, M1 model initialization,
   M2 Tokenizer Manager, M3 Dataset Pipeline, M4 Training Engine, M5 Checkpoint Manager
   (v0.5.0), M6 Worker System & Compute Orchestration (v0.6.0), M7 uNexus Importer (v0.7.0), and
   GPU Watcher monitoring (with notification center and Colab agent) are done. Next: M8
   (training UI, monitoring and real validation; not started). Plan in
   [docs/PHASE3_PLAN.md](docs/PHASE3_PLAN.md). Real ON-U-001 source import remains pending until
   an authorized source is available.
5. **Phase 4 — Compute execution:** job assignments and authorized execution on connected
   compute, real-time transport, disconnect recovery. GPU Watcher monitoring is already
   implemented ahead of this phase.
6. **Phase 5 — Advanced features:** experiment comparison, exports, advanced architecture
   management, additional compute providers.
7. **GCG Genesis Desktop (separate later milestone, not started):** Tauri 2 desktop packaging
   for Windows first, reusing this frontend, authentication, API contracts, and visual identity.
   D1–D7 cover Tauri integration, shared auth/backend connection, local files, native
   notifications, optional local worker, Windows installer/updates, and Linux/macOS support.
