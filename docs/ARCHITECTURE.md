# GCG Genesis Architecture

This document defines the full target architecture for GCG Genesis and records what Phases 1, 2,
2.5, and Phase 3 through M7 (training configuration, model initialization, tokenizer manager,
dataset pipeline, real training engine, checkpoint manager, worker system and orchestration,
uNexus importer, and GPU Watcher monitoring)
implement. It is the reference for later phases and for integration with other GCG systems such
as Outnode AI. The Phase 3 implementation plan is in [PHASE3_PLAN.md](PHASE3_PLAN.md).

## 1. Product boundary

GCG Genesis is an AI development and model training studio. It covers:

- Model architecture design and validation.
- Dataset management, inspection, and splits.
- Pretraining from scratch, supervised fine-tuning, continued pretraining, and experimental runs.
- Evaluation and benchmarking.
- Checkpoint storage, restore, and export.
- Compute environments: authorized Google Colab runtimes first, local GPUs, remote Linux servers,
  dedicated GCG GPU infrastructure, and compatible cloud GPU providers later.

The interface never performs training in the browser. It sends requests to the Genesis API, which
validates permissions and delegates work to the training engine and compute connectors.

Brand: **GCG Genesis** by **The GCG Company**. Tagline: **Build. Train. Evolve.**

## 1.1 Platform ownership and workspace structure

Genesis is the common technology platform of The GCG Company. Studios and internal teams run on
one infrastructure, with separate projects and independent permissions:

```text
THE GCG COMPANY
  Platform owner
        │
        ▼
GCG GENESIS
  Common technology platform
  Model Registry · Artifact Storage · Job System · Audit Log · Resource Manager
        │
        ├── RedAI-HQ
        ├── Outnode AI
        ├── Future studios
        └── Internal projects
```

In Phase 2 this structure is **conceptual**. The data model has a single owner (the workspace owner
account), and every resource carries `owner_id` as the workspace scope plus a `project_id`. That
keeps the ownership boundary ready for later multi-workspace support without pretending it exists
yet. `workspace_members`, roles, and studio-level tenancy are planned; until then there is one
owner and one workspace.

## 2. System overview

```text
                          ┌─────────────────────────────────────┐
                          │      Browser: React + TypeScript   │
                          │  Overview · Projects · Model Studio │
                          │  Datasets · Training · Experiments  │
                          │  Checkpoints · Compute · Settings   │
                          └─────────────────┬───────────────────┘
                                            │ HTTPS + WSS, /api/v1
                                            │ HttpOnly session + CSRF
                          ┌─────────────────▼───────────────────┐
                          │        Genesis API (FastAPI)        │
                          │  auth · validation · permissions    │
                          │  project registry · job control     │
                          │  dashboard queries · event gateway  │
                          └───────┬─────────────────┬───────────┘
                                  │                 │
                     ┌────────────▼──────┐   ┌──────▼─────────────────────┐
                     │ Control database  │   │  Training orchestrator     │
                     │ SQLite → Postgres │   │  job leases, queue, state  │
                     │ users, sessions,  │   │  (separate process, Phase 3)│
                     │ projects, models, │   └──────┬──────────────┬──────┘
                     │ datasets, jobs,   │          │              │
                     │ checkpoints, etc. │   ┌──────▼──────┐  ┌────▼─────────────┐
                     └───────────────────┘   │ Training    │  │ Connector layer  │
                                             │ engine      │  │ GCG Compute      │
                                             │ PyTorch     │  │ Connector        │
                                             └──────┬──────┘  └────┬─────────────┘
                                                    │              │ outbound WSS
                                             ┌──────▼──────┐  ┌────▼─────────────────┐
                                             │ Checkpoint  │  │ Execution agents     │
                                             │ + artifact  │  │ Colab, local GPU,    │
                                             │ storage     │  │ remote Linux, cloud  │
                                             └─────────────┘  └──────────────────────┘
```

### Runtime boundaries

| Component | Responsibility | Must not do |
| --- | --- | --- |
| Web client | Render state, edit forms, show live events, request commands | Hold provider secrets, execute training, invent metrics |
| Genesis API | Authenticate, authorize, validate, persist metadata, expose job controls, serve event stream | Import PyTorch into the API process or run training in request handlers |
| Training orchestrator | Queue authorized jobs, lease them to one worker, track heartbeats, timeouts, and retries | Accept unauthenticated job submissions |
| Training engine | Build models, load data, train, evaluate, write checkpoints and metrics | Decide who may start or stop a job |
| Compute connector | Translate one provider protocol to Genesis job, event, and artifact contracts | Leak provider credentials to the browser or expose inbound shell access |
| Execution agent | Run only assigned, signed, allow-listed jobs inside the user's runtime | Accept arbitrary shell commands or report unverified metrics |
| Artifact store | Keep checkpoints, exported weights, and dataset snapshots | Be reachable without short-lived, scoped access |

## 3. Implementation status

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Repository, FastAPI API, database, auth, navigation, overview, projects, settings | **Implemented** |
| 2 | Model Studio, architecture validation, Dataset Manager, shared platform services | **Implemented** (M2 adds linked tokenizer versions and real dataset token counts; M3 adds dataset pipeline runs and artifacts) |
| 2.5 | Tutorial learning center, contextual help, verified progress, Phase 3 plan | **Implemented** |
| 3 | PyTorch training engine, tokenizer pipeline, evaluation, checkpoints, recovery, live monitor, uNexus import | **In progress:** M0 training configuration contract, M1 model initialization, M2 Tokenizer Manager, M3 Dataset Pipeline, M4 Training Engine (real PyTorch training, persistent jobs, owner-scoped API, Training Center UI), and M5 Checkpoint Manager (durable full/weights-only checkpoints, verification, retention, resume, weights-only loading, Training Center checkpoint UI), and M6 Worker System (enrollment/auth, scheduler, fenced leases, reservations, runtime limits, recovery, maintenance, experiments, evaluations, persistent job events, WebSocket live monitor), GPU Watcher monitoring, notifications and official agent, and M7 uNexus Importer (read-only source scan/inventory, architecture and parameter validation, real tokenizer import, streaming dataset import with token counts/splits/duplicates, safetensors validation, safe PyTorch structural inspection, M5 checkpoint conversion, historical training runs, provenance/verification, `/imports` Import Manager and `/unexus` project view) implemented. Real ON-U-001 source import remains pending until an authorized source is available; M8 is planned ([PHASE3_PLAN.md](PHASE3_PLAN.md)) |
| 4 | GCG Compute Connector job execution, real-time transport, recovery | Planned (GPU Watcher monitoring protocol already implemented) |
| 5 | Experiment comparison, exports, extra compute providers | Planned (notifications and basic GPU status exist; advanced monitoring planned) |

Phase 1 tables are `users`, `sessions`, and `projects`. Phase 2 adds `models`, `model_versions`,
`datasets`, `dataset_versions`, `dataset_records`, `artifacts`, `jobs`, and `audit_events`.
Phase 2.5 adds `tutorial_progress`. Phase 3 M1 adds `model_initializations`; GPU Watcher adds
`compute_environments`, `compute_agent_tokens`, `compute_gpu_devices`, `compute_events`,
`notifications`, and `notification_preferences`; M2 adds `tokenizers` and
`dataset_tokenizations` and `model_versions.tokenizer_id`; M3 adds `dataset_pipeline_runs`; M4
adds `training_jobs` and `training_metrics` plus a mirrored `jobs` row (`kind="training.run"`)
per job; M5 adds `checkpoints` and resume/manual-checkpoint columns on `training_jobs`; M7 adds
`source_imports` (scan inventory, preview, selection, report) and `imported_resources`
(polymorphic provenance links). Overview counts and lists now come from real rows for projects, models, datasets, artifact storage,
compute environments, and verified available GPUs. Training Center reads real training job,
metric, checkpoint, and event rows; Workers, Scheduler, Experiments, and Evaluations pages use
real owner-scoped data in v0.7.0; Import Manager and the uNexus project view use real M7 rows.
The standalone Checkpoints page and Overview checkpoint summary remain explanatory summaries in this build.

### 3.1 Phase 2 platform services

| Service | Phase 2 implementation | Later phases |
| --- | --- | --- |
| Model Registry | `models` and `model_versions`: owner, project, series, status, immutable config versions, parameter estimate, export/import `genesis.model.v1` | Model–tokenizer–dataset links for training |
| Artifact Storage | `artifacts` metadata plus content-addressed files under `sha256/<prefix>/<hash>`; deduplicated per owner; streamed file writes; unreferenced files removed. M2 adds artifact kind `tokenizer`; M3 adds artifact kind `dataset_pipeline` and validated per-run staging folders under `staging/pipeline/<run_id>`; M5 uses artifact kind `checkpoint` for single verified `.gckpt` ZIP archives and staging folders under `staging/checkpoints/<uuid>/`. | Exports, objects, scoped URLs |
| Job System | `jobs` table; dataset imports execute inline with queued → running → completed/failed transitions. M2 tokenizer jobs use FastAPI background tasks. M3 adds `interrupted`, durable pipeline run records with leases/heartbeats, and `python -m app.worker`. M4 adds training job lifecycle states, `training_jobs`/`training_metrics`, leases/heartbeats, and `python -m app.worker.training_worker`. M5 adds resume linkage, manual checkpoint request fields, and durable checkpoint callbacks to the same training lifecycle. | Experiments, conversion jobs, job events, WebSocket monitor |
| Audit Log | Append-only `audit_events` for project, model, dataset, version, job, and artifact actions; API list endpoint and Settings panel | Auth events, job control, token issuance, retention rules |
| Resource Manager | `GET /resources`: artifact storage use, limits, and workspace counts; upload, storage, record, and character limits enforced; M5 adds `GET /training/checkpoints/storage` for owner-scoped checkpoint bytes, counts, and remaining budget | GPU, memory, quotas, execution limits, cost tracking with Compute and Training |

## 3.2 Model and dataset semantics

- **Immutable versions.** Model and dataset versions are never edited or overwritten. Archive a
  model or dataset to block new versions, imports, and splits with 409 (`model_archived`,
  `dataset_archived`). Delete is permanent.
- **Model config contract.** `ModelConfig` forbids unknown fields; only
  `decoder_only_transformer` is accepted. Tokenizer kind (`bpe`, `unigram`, `wordpiece`, `byte`)
  and vocabulary size are declared metadata. M2 model versions may link one ready tokenizer
  version whose algorithm and actual vocabulary match; linking never changes the architecture or
  weights. Token counts live in `dataset_tokenizations`, not on `dataset_versions`.
- **Dataset import contract.** The only accepted formats are `.txt`, `.jsonl`/`.ndjson`, `.csv`,
  and `.json`, decoded as UTF-8 (BOM accepted). Defaults: 25 MB upload, 50,000 records, 100,000
  characters per record, 500 MB total artifact storage. Blank rows or values are counted as empty
  and not stored. Rows that cannot be parsed are counted as malformed with up to 20 examples.
  Duplicates (case-sensitive after collapsing whitespace) are kept, flagged, and excluded from
  splits. Token count is never estimated.
- **Split contract.** `sha256-bucket-v1`: bucket = first 4 bytes of
  `SHA-256("<seed>:<record_index>")` modulo 10,000, mapped to train, validation, or test by
  cumulative percentages. The manifest (algorithm, seed, ratios, counts, duplicates excluded,
  source hash) is stored in `dataset_versions.split_manifest`. The same file, seed, and ratios
  always produce the same assignment. Recomputing replaces the saved split.

## 3.3 Tutorial and Phase 3 foundation (Phase 2.5)

- **Tutorial content** is static frontend data in `frontend/src/lib/tutorial.ts`: 56 available
  lessons in seven categories, including the **Start from the beginning** onboarding lesson and
  interactive guides with practice fields, pulsing click targets, and page visuals. Training,
  traversal, checkpoint, experiment, evaluation, pipeline, tokenizer, import, monitoring, and
  help features are all implemented and covered. Reading time is estimated from lesson text at
  200 words per minute. The U-Series (original from scratch), D-Series (derived and adapted for
  GCG), and N-Series (Nexus supermodels that combine or orchestrate existing models) definitions
  match the product brief.
- **Lesson ids and requirements** are authoritative on the server in
  `app/services/tutorial_service.py`. A lesson with a requirement can be completed only when the
  corresponding real rows exist: project, model, model version, dataset, dataset version, or a
  dataset version with a saved split manifest. Any ids added to `PLANNED_LESSON_IDS` (currently
  empty) always return 409.
- **Progress** is one row per completed lesson per owner in `tutorial_progress` (id, owner_id,
  lesson_id, completed_at; unique owner + lesson). Incomplete lessons have no row. Progress
  changes are not written to the audit log.
- **Contextual help** is a `ContextHelp` component that links from module pages to related
  lessons. It adds no data or state.
- **Training configuration contract (Phase 3, M0)** lives in `app/engine/config.py`. It is pure
  Pydantic, is not imported by routes, and defines `TrainingConfig`, model compatibility rules,
  batch and token math, and a stable configuration hash. No PyTorch code or execution path exists.

## 3.4 Phase 3 foundation: model initialization and GPU Watcher

### Model initialization (M1)

- **PyTorch stays optional.** The web backend and all owner/API routes import without PyTorch or
  CUDA. PyTorch is in the optional `worker` extra (`torch`, `safetensors`, `tokenizers`; only
  `torch` is used by M1) and is imported lazily by the engine modules. A test spawns a fresh
  interpreter and verifies `app.main` and the API routes do not import `torch`.
- **Architecture registry** (`app/engine/registry.py`) maps architecture keys to builder
  callables and metadata. `ArchitectureSpec` records key, display name, supported model families
  (`U`, `D`, `N`, `custom`), status, and validator/estimator/builder hooks. Lookup is lazy so a
  missing worker dependency produces a domain error when building, not at API import. The first
  architecture is `decoder_only_transformer`, registered for all four families. Adding another
  architecture does not change the model registry or model contracts.
- **Decoder-only Transformer** (`app/engine/architectures/decoder_transformer.py`) implements
  token embeddings, optional learned absolute positions or RoPE, RMSNorm or LayerNorm, causal
  grouped-query attention, SwiGLU or GELU feed-forward, optional bias, tied or untied output head,
  and dropout. It validates sequence length against context length and batch/input shapes.
- **Initialization** (`app/engine/initialization.py`) validates config, seed, device, and dtype,
  forks the RNG and seeds it explicitly, builds the model on CPU or CUDA, counts real parameters
  through `parameter_breakdown()`, and compares actual counts with the Model Studio estimate. Any
  mismatch raises a domain error (API 422 `model_initialization_failed`). Provenance records
  architecture, family, config, estimate, count, seed, device, dtype, config hash, initialization
  hash, torch/CUDA availability and versions, and `weights_persisted=false`.
- **Persistence and CLI.** `model_initializations` rows are owner-scoped through the model and
  version and are immutable. `GET /models/{model_id}/versions/{version_id}/initializations` lists
  them. `python -m app.engine.init_cli --preset unexus_v01_equivalent` or `--version-id <id>`
  runs initialization in the worker environment and records provenance. No weights are written;
  no training starts. The uNexus-equivalent preset is explicitly synthetic because the original
  uNexus files are not in this repository; its architecture (8 layers, hidden 512, 8 heads,
  feed-forward 1408, SwiGLU, RoPE, RMSNorm, tied embeddings, bias off, vocabulary 16,000, context
  2048) counts **33,890,816** parameters, matching the Model Studio estimate.

### Tokenizer Manager (Phase 3, M2)

- **Adapter registry.** `app/engine/tokenizers/` defines `TokenizerAdapter` and a registry with
  BPE, WordPiece, and Unigram adapters backed by Hugging Face `tokenizers` (pinned
  `>=0.20,<1.0`; 1.x removed the Python training API). The runtime import is lazy inside adapter
  methods, so `app.main`, routes, and API startup work without the library; a missing runtime
  produces a domain configuration error on tokenizer actions.
- **Immutable versions.** `tokenizers` stores owner, project, name, identifier, version,
  algorithm, requested vocabulary size, actual vocabulary size, special tokens, normalization,
  pre-tokenization, decoder summaries, training config JSON, source (`trained` or `imported`),
  source provenance JSON, artifact reference, artifact checksum, status, error fields, and
  timestamps. Unique `(project_id, identifier, version)`. Version history shares owner, project,
  and identifier; rows are never edited after creation, except status/provenance completion while
  a background job runs. Artifact kind `tokenizer` stores the tokenizer.json bytes.
- **Real training.** BPE, WordPiece, and Unigram train through Hugging Face trainers from the
  selected dataset version's stored records read in a short database session, then run in a
  FastAPI background task. Requested vocabulary and configuration are validated before queuing
  and never silently changed. Byte-level BPE rejects a requested vocabulary below
  `256 + special tokens`; the actual vocabulary comes from the trained tokenizer. WordPiece
  requires `[UNK]`; Unigram requires `<unk>` and rejects `min_frequency`. Training creates a job
  row and audit events (`tokenizer.training_queued`, `tokenizer.trained`).
- **Import and export.** `POST /tokenizers/import` validates size, UTF-8, JSON structure,
  supported model type, vocab, merges for BPE, and a real encode/decode sample. Failures report
  the exact missing or unsupported piece and record a failed job. Imported bytes are stored with
  the source SHA-256 and `preserved_unchanged=true`; originals are never rewritten. Export streams
  the stored artifact with its SHA-256 and `Content-Disposition`; a stored checksum mismatch
  returns `tokenizer_artifact_corrupted` and blocks inspection/export.
- **Inspection.** `POST /tokenizers/{id}/inspect` runs the stored artifact on a bounded sample
  (20,000 characters) and returns original text, token IDs, pieces, token count, and decoded
  text. Tokens are counted with special tokens excluded during dataset counting; inspection uses
  the artifact as stored.
- **uNexus v0.1 path.** `GET /tokenizers/unexus/compatibility` inspects only fixed relative file
  names inside the optional authorized read-only `GENESIS_UNEXUS_SOURCE_DIR`. The known profile
  is BPE, vocabulary 16,000, Spanish/English. Original files are absent from this repository, so
  the default state is `unavailable`, `compatibility_verified=false`, and no import is offered.
  A file is accepted only when its actual algorithm is BPE and its actual vocabulary is 16,000;
  import copies bytes unchanged and records the source checksum. No filesystem path is returned.
- **Dataset tokenization.** `dataset_tokenizations` stores dataset version, tokenizer version,
  run number, token count, document count, failed count, status, processing config, result
  metadata, error fields, and timestamps. A FastAPI background task encodes every selected stored
  record with the actual artifact; `dataset_versions` and dataset source files are untouched. One
  tokenizer version can process a dataset version alongside others. Duplicate records are
  excluded unless `include_duplicates=true`; a duplicate dataset/tokenizer pair returns 409
  `dataset_tokenization_exists` unless `force_rerun=true` creates a new run number.
- **Model link and safety.** A model version links a tokenizer only when it is ready, belongs to
  the same owner and project, matches `config.tokenizer.kind` (the `byte` kind is rejected), and
  matches the exact declared vocabulary size. Replacing or unlinking an existing link requires
  `confirm_replace=true` and the UI shows a weights warning. No link is replaced silently.
  Delete requires `confirm=true`, removes the stored artifact when unreferenced, and is blocked
  with 409 `tokenizer_in_use` while any model version or dataset tokenization references it.
  Upload names are sanitized metadata only; stored keys derive from content hashes, and API
  responses never include filesystem paths.

### Dataset Pipeline (Phase 3, M3)

- **Engine** (`app/engine/data/pipeline.py`) contains database-free deterministic primitives:
  document normalization, invalid-control detection, `sha256-bucket-v1` split assignment, seeded
  affine-permutation shuffling, truncation policies, sequence padding/attention masks, special
  token insertion, and a stateful `SequenceAssembler` that packs greedily within a split and
  serializes its pending sequence state between batches. `TokenizerAdapter.open_batch_encoder`
  loads a verified tokenizer artifact once and encodes real token batches.
- **Durable run model.** `dataset_pipeline_runs` stores dataset version, tokenizer, job FK, run
  number, status (`queued`, `running`, `cancelling`, `interrupted`, `cancelled`, `completed`,
  `failed`), configuration hash, full processing snapshot, batch size, sequence length, cursor
  position, staged index flag, cursor/packing/offset JSON, document counters, batch progress,
  split statistics, artifact metadata, lease owner/expiry/heartbeat, attempts/resumes,
  cancellation flags, errors, and timestamps. A partial unique index on
  `(dataset_version_id, tokenizer_id, config_hash)` for active statuses prevents duplicate active
  configurations. `jobs` gains `interrupted`.
- **Streaming worker.** `app/worker/pipeline_worker.py` claims queued/interrupted runs with an
  atomic conditional update, then processes in batches. Preparation streams record indexes into
  a compact on-disk index with configurable duplicate handling. Each batch maps shuffled
  positions through the index, loads only that batch's records/text, encodes with the real
  tokenizer, assembles sequences, writes JSONL at the persisted byte offset, and commits cursor,
  counters, split stats, packing state, and lease renewal in one ownership-guarded transaction.
  Stale leases are reconciled to `interrupted` (or `cancelled` if cancellation was requested).
  Completed runs finalize the analyzer artifact through `artifact_service.store_file` and remove
  staging only after commit. The optional inline FastAPI background task and
  `python -m app.worker` share this exact code.
- **API and service.** `dataset_pipeline_service.py` validates ownership/project/tokenizer and
  special-token existence, rejects active duplicates, queues a durable job/run, lists history,
  cancels (immediately for queued/interrupted; at next batch boundary for running), resumes
  interrupted/cancelled runs, and streams sequence inspection after verifying artifact SHA-256.
  Artifacts are versioned JSONL and never overwritten; staging paths are derived only from
  generated run IDs.

### Training Engine (Phase 3, M4)

- **Process boundary.** PyTorch stays worker-side. `app.engine.training` and the training worker
  are imported lazily; ordinary API startup and API routes do not import `torch`. The
  `/training/capabilities` route detects hardware through a lazy engine import only for
  admin/owner roles and reports `torch_installed=false` when PyTorch is absent. Regular users
  receive the static strategy/precision catalog with `hardware=null`, `torch_installed=null`
  and `cuda_available=null`; their hardware view comes from their own paired workers.
- **Engine modules** (`app/engine/training/`): `TrainingEngine` (real training loop),
  `TrainerRegistry` (strategy adapters), `TrainingConfig` (extended M0 contract: device,
  `allow_cpu_fallback`, `max_epochs`, `logging_interval_steps`, `sft_completion_only`),
  `TrainingContext`, `ModelAdapter` (M1 initialization), `DatasetAdapter` (verified M3 artifact
  reader with causal/SFT label-mask handling), `OptimizerRegistry` (AdamW), `SchedulerRegistry`
  (cosine, linear, constant with warmup and minimum LR), `PrecisionManager` (FP32, BF16 autocast,
  FP16 autocast + CUDA `GradScaler`), `MetricsTracker`, `TrainingValidator`, and `DeviceManager`.
- **Training semantics.** Causal LM trains `pretraining` with next-token shifted labels;
  padding, attention-mask-zero positions, and explicit `-100` labels are ignored. SFT trains
  `supervised_fine_tuning` with explicit aligned labels or `prompt_length`; completion-only mode
  refuses artifacts with neither (`training_sft_labels_missing`) and all-masked targets
  (`training_sft_labels_empty`), so prompt tokens are never silently trained. Gradients accumulate
  from per-sequence token-loss sums and are divided by the real target-token count in the window
  before clipping and the optimizer step, giving the same objective as token-mean cross-entropy.
  Validation runs under `torch.no_grad()` in eval mode and never updates weights. Seeds cover
  model initialization and data ordering; metrics are token-weighted means from real steps.
- **Hardware and precision.** `DeviceManager` detects CPU/CUDA, selects `auto` (CUDA when genuinely
  available, otherwise CPU), checks precision support and estimated VRAM, and raises explicit
  errors instead of silently switching devices after start. Explicit CUDA requests fail with
  `training_cuda_unavailable` unless `allow_cpu_fallback=true`; a fallback is recorded in
  `cpu_fallback_used` and `fallback_reason`. `assigned_device` is set during worker preflight;
  `device_used` and `precision_used` are set only when the engine loop actually starts. FP16 on
  CPU is rejected.
- **Persistence and lifecycle.** `training_jobs` stores owner/project/model version, dataset
  version, pipeline run, tokenizer version, strategy, optimizer/scheduler/config snapshot and
  hash, requested/assigned/used device, precision, progress counters, losses, throughput,
  errors, reproducibility metadata, lease owner/expiry/heartbeat, attempts, dispatch/cancel flags,
  and timestamps. `training_metrics` stores real train/validation metric rows. Each training job
  mirrors a `jobs` row (`kind="training.run"`) so existing job and GPU Watcher queries keep
  working. Statuses: `queued`, `preparing`, `running`, `validating`, `completed`, `failed`,
  `cancelling`, `cancelled`, `interrupted`. A partial unique index on active jobs for the same
  `(model_version_id, pipeline_run_id, strategy, config_hash)` prevents duplicate active work.
- **Worker and API.** Jobs stay queued until `POST /training/jobs/{id}/start` sets dispatch.
  `app/worker/training_worker.py` atomically claims queued dispatched jobs, renews leases,
  updates job state through ownership-guarded callbacks, reconciles stale leases to `interrupted`
  (or `cancelled` when cancellation was requested), and finishes cancellation at a safe step or
  microbatch boundary. Inline execution uses FastAPI background tasks when
  `GENESIS_TRAINING_INLINE_EXECUTION=true`; the standalone CLI `python -m
  app.worker.training_worker` handles dispatched jobs across processes. Owner-scoped endpoints:
  `GET /training/capabilities`, `GET/POST /training/jobs`, `GET /training/jobs/{id}`,
  `GET .../config`, `GET .../metrics`, `GET .../errors`, `POST .../start`, and `POST .../cancel`.
  Mutations require session auth, CSRF, and owner/project scoping; references are validated
  before queueing and audit events record lifecycle actions.
- **Checkpoint interface.** M4 defined `genesis.training_state.v1` with serializable training
  state (step, epoch, tokens, model/optimizer/scheduler/scaler/RNG state, progress, metadata)
  and the checkpoint handler interface. M5 implements the durable handler and builds on that
  contract without rewriting the training engine; model and dataset artifacts are never
  overwritten.
- **Training Center UI.** React page `/training` lists real jobs, creation form with model,
  dataset version, completed pipeline artifact, tokenizer compatibility checks, strategy,
  optimizer/schedule, batching, precision, device, validation, and seed controls; active jobs
  poll the API; detail view shows real progress, step/epoch, loss chart, metric history,
  configuration snapshots, errors, start/cancel, separate hardware detected / available /
  assigned / actually used states, and the M5 checkpoint panel with integrity, retention,
  storage, resume, and weights-only controls. The interface never fabricates progress, GPU
  usage, or checkpoint entries.

### Checkpoint Manager (Phase 3, M5)

- **Modules** (`app/engine/checkpointing/`): `CheckpointManager` (save/verify/list/delete/pin
  orchestration), `CheckpointSerializer` (typed JSON without pickle plus safetensors),
  `CheckpointManifest` (strict Pydantic manifest), `CheckpointValidator` (member, size, hash,
  manifest, traversal, and compatibility checks), `CheckpointStorage` (staging and atomic ZIP
  finalization), `CheckpointRegistry` (format/contract versions, types, triggers),
  `RetentionManager` (retention rules and protections), `ResumeManager` (preflight and
  compatibility assessment), and `DurableCheckpointHandler` (adapter for the M4 handler
  interface).
- **Durable format and atomicity.** Each checkpoint is one `.gckpt` ZIP archive stored through
  the content-addressed artifact store as kind `checkpoint`; format `genesis.checkpoint.v1`,
  contract `genesis.training_state.v1`. Required members are `manifest.json`,
  `model.safetensors`, `state.json`, and `state_tensors.safetensors` for full checkpoints.
  Writes serialize into a unique staging folder, hash every member and the archive, validate the
  serialized bundle, write the manifest, then atomically finalize into Artifact Storage and the
  database. Existing checkpoints are never overwritten; failed writes never replace a prior
  valid checkpoint and staging is hidden from lists.
- **Full training state.** Full checkpoints store model weights, optimizer state, scheduler
  state, gradient scaler state, current step/epoch, gradient-accumulation position, dataset
  cursor and deterministic ordering, Python/NumPy/PyTorch CPU RNG states, CUDA RNG states where
  applicable, training/model configuration snapshots, dataset/pipeline/tokenizer references,
  strategy, precision/device metadata, and metrics. Saving and resume occur only at safe
  optimizer-step boundaries; the dataset cursor resumes without repeating or skipping sequences.
- **Types, retention, and protection.** Checkpoints are full resumable, weights-only,
  best-validation, latest, or manual (trigger). Weights-only files never claim optimizer,
  scheduler, RNG, cursor, or progress restoration. `RetentionManager` keeps configured latest
  counts, best-validation checkpoints, manual checkpoints, pinned checkpoints, in-use resume
  references, and the only valid resumable checkpoint; automatic cleanup records audit events
  and cleans unreferenced artifacts. Pinned and in-use checkpoints cannot be deleted; explicit
  deletion requires `confirm=true`. Storage usage is reported through
  `GET /api/v1/training/checkpoints/storage`.
- **Integrity, compatibility, and resume.** `CheckpointValidator` verifies ZIP CRC, member
  allow-list, duplicate/unsafe member names, traversal, uncompressed and per-member limits,
  required members, manifest schema, sizes, and SHA-256 hashes. No pickle is read or written.
  `ResumeManager` validates owner/model/job isolation, target model/architecture/config,
  dataset version and pipeline artifact/checksum, tokenizer version/algorithm/vocabulary,
  strategy, optimizer/scheduler, precision, device, config hash, source job terminal state,
  remaining steps, and full integrity. Full resume creates a new queued job; weights-only loading
  creates a step-0 job and reports no progress restoration. Incompatible targets get explicit
  blockers.
- **API and UI.** Owner-scoped endpoints under `/api/v1/training`: `GET /checkpoints`,
  `GET /checkpoints/storage`, `GET /checkpoints/{id}`, `POST /checkpoints/{id}/verify`,
  `POST /checkpoints/{id}/pin`, `DELETE /checkpoints/{id}?confirm=true`,
  `POST /checkpoints/{id}/resume`, and `POST /jobs/{id}/checkpoints` (manual request). Mutations
  require session auth, CSRF, and trusted origin; another owner gets 404. The Training Center
  checkpoint panel shows history, latest/best/pinned/in-use/type/trigger badges, step, epoch,
  tokens, train/validation/best loss, created/verified timestamps, archive/weights/state sizes,
  integrity status, manifest members and hashes, compatibility blockers, storage totals, and
  verify/pin/unpin/resume/load-weights/delete-confirmation/manual request controls.
- **Migration and limits.** Migration `0009_checkpoint_manager` adds `checkpoints` and training
  job resume/manual-checkpoint columns and indexes. Resume creates a queued job rather than
  mutating a terminal job; checkpoints are only safe-boundary; weights-only loading never
  restores progress; storage reporting is a configured byte budget, not an enforced filesystem
  quota.

### Worker System and Compute Orchestration (Phase 3, M6)

- **Process boundary.** `backend/app/worker/` contains the M6 modules: `manager.py`
  (WorkerManager: registration, one-time enrollment, bearer auth, heartbeat, rotation, revocation,
  enable/disable/drain/remove, stale worker recovery), `capabilities.py` (WorkerCapabilities:
  validated hardware/capability reporting and real host collection), `resource_monitor.py`
  (WorkerResourceMonitor: real CPU/RAM/disk/`nvidia-smi`/PyTorch readings; unavailable values stay
  null), `leases.py` (WorkerLeaseManager: atomic claims, fenced guarded updates, lease expiry),
  `scheduler.py` (WorkerScheduler: compatibility, deterministic selection, rejection reasons,
  reservations, priority/fairness queue snapshot), `policy.py` (WorkerPolicyManager), `heartbeat.py`
  (WorkerHeartbeat HTTP client), `recovery.py` (WorkerRecoveryManager), `events.py`
  (WorkerEventManager), `executor.py` (WorkerExecutor: in-process or supervised child process),
  `evaluation_worker.py` (independent real forward-pass evaluation), `training_worker.py` (M4/M6
  training with fenced leases, runtime limits, checkpoint events), and `worker.py` (standalone CLI
  `python -m app.worker.worker`). PyTorch is loaded only in worker/engine paths.
- **Enrollment and auth.** An owner registers a worker via `POST /api/v1/workers`, which returns a
  one-time enrollment token (hashed at rest, TTL). `POST /api/v1/workers/enroll` validates the
  capabilities payload, consumes the token, and issues a worker-specific bearer token (hashed at
  rest, TTL, rotation/revocation). Worker-authenticated endpoints: `GET /workers/me`,
  `POST /workers/heartbeat`, `POST /workers/me/rotate`, `POST /workers/me/offline`. Owner endpoints:
  list/get workers, worker events/jobs, rotate, enable, disable, drain, revoke, delete under
  `/api/v1/workers`; `/api/v1/scheduler/queue` and `/api/v1/scheduler/run`.
- **Scheduling and reservations.** Resource requirements are computed at job creation
  (`cpu_cores`, `ram_mb`, `gpu_required`, `gpu_count`, `vram_mb`, precision, architecture).
  The scheduler evaluates owner-scoped workers by status, fresh heartbeat, PyTorch, architecture,
  strategy, precision, CUDA/GPU runtime availability, VRAM, active jobs, CPU/RAM reservations, and
  owner fairness (`worker_max_jobs_per_owner`). Selection ranks active jobs, free RAM, environment,
  name, and worker ID; reasons are stored on the job and in events. Assignment uses a conditional
  update plus a worker row lock on PostgreSQL; reservations are rows in `resource_reservations`
  with `cpu_core`, `ram_mb`, `gpu`, `vram_mb`, fencing token, and release/expiry metadata.
- **Leases and fencing.** Claiming is atomic (`queued` + `lease_owner IS NULL` + owner/assignment
  checks); every claim increments `lease_fence`. Guarded updates, metrics, checkpoint handlers, and
  evaluator writes verify owner, status, and exact fence. Stale workers cannot write after losing
  ownership. Lease expiry reconciles jobs to `interrupted`, expires reservations, records
  `job.lease_expired`, and marks stale workers offline.
- **Recovery and runtime limits.** `WorkerRecoveryManager` auto-recovers only `interrupted` jobs
  with a verified full resumable checkpoint and remaining steps via M5 `ResumeManager` (mode
  `full`), creating a new queued dispatched job and recording `job.resumed`; weights-only or
  unverified checkpoints are refused. `POST /training/jobs/{id}/recover` is the explicit path.
  `max_runtime_minutes` is enforced at safe accumulation boundaries and capped by
  `worker_max_job_duration_minutes` through `context.runtime_limit_seconds`; the engine stops with
  `stop_reason=max_runtime_minutes` and saves a final durable checkpoint. A supervised worker child
  gets `worker_grace_seconds` on cancellation then is terminated with
  `error_details.termination=worker_process_terminated_after_grace`.
- **Events and WebSocket.** `job_events` stores owner-scoped persistent events with integer IDs
  (job queued/dispatched/assigned/scheduling_waiting/accepted/started/progress/checkpoint/validation/
  cancelled/lease_expired/resumed/completed/failed/requeued, worker events, evaluation events).
  REST: `GET /api/v1/events`, `/training/jobs/{id}/events`, `/evaluations/{id}/events` with
  `after_id` cursor and `next_cursor`/`has_more`. WebSocket `/api/v1/ws/events` authenticates the
  session cookie (close 4401 otherwise), supports `job_id`/`worker_id`/`evaluation_run_id` filters
  and `after_id` replay, `subscribe`/`unsubscribe`/`resume`/`ping`, heartbeats, message rate limits
  (close 4429), and polls the database cursor so REST remains the source of truth and fallback.
- **Experiments and evaluations.** `experiments` groups related runs by owner/project; training
  jobs reference `experiment_id`; comparisons expose training metrics/config hashes and evaluation
  rows; deletion detaches runs and keeps artifacts. `evaluation_runs` are independent jobs with
  config hash, snapshots, lease fields, metrics and result metadata. Evaluation runs real CPU FP32
  `torch.no_grad()` forward passes using the stored M3 pipeline artifact and optional M5 weights
  (integrity assessed); it stores loss, perplexity, token/sequence counts, throughput, and a note
  that training loss alone does not prove model quality. Inline execution uses FastAPI background
  tasks by default (`evaluation_inline_execution`); standalone workers also claim evaluations.
- **Frontend.** `/workers`, `/scheduler`, `/experiments`, `/evaluations` pages use real owner-scoped
  API data; Training Center adds a live monitoring panel with WebSocket reconnect/cursor metadata,
  REST fallback, job event history, current worker hardware/usage, and active reservations.
- **Known M6 limitations.** Remote workers require shared database and artifact storage in this
  build. GPU scheduling relies on validated worker capability reports plus PyTorch CUDA availability;
  CUDA execution and verification remain pending on a host with a CUDA-enabled PyTorch build (this
  host has CPU-only PyTorch). PostgreSQL tests are prepared but skipped without a PostgreSQL server.
  The in-process rate limiters are per API process. Auto-recovery is attempt-once per interrupted
  job; the explicit recover endpoint remains available.

### uNexus Importer (Phase 3, M7)

- **Provider-generic importer package.** `backend/app/importer/` contains `scanner.py` (bounded
  read-only directory/ZIP access, SHA-256 inventory, symlink/traversal/archive safeguards),
  `architecture.py` (flexible config extraction with field provenance, ON-U-001 profile
  comparison, ModelConfig validation, parameter estimate), `tokenizer` analysis via the M2
  adapter (`metadata.py`), `datasets.py` (metadata grouping, streaming JSONL/JSON/TXT/CSV and
  optional Parquet readers, duplicate/malformed/empty counting, verified tokenizer token
  counts, compatibility rules), `weights.py` (pure-Python safetensors parser/validator and
  PyTorch ZIP/`pickletools` structural inspection without torch/pickle execution),
  `checkpoints.py` (descriptor discovery, safe typed state validation and M5 state payload
  encoder), and `preview.py` (composed preview, plans and component importability). Provider
  `unexus` enables the documented ON-U-001 comparison; future providers reuse the pipeline.
- **Persistence and service.** `source_imports` stores source identity, read-only source dir/
  archive, inventory, rejected entries, preview, selection, report, warnings and status;
  `imported_resources` stores owner/project/import/type/resource id, original project id, source
  directory id, relative path, original SHA-256, importer version, verification status, warnings
  and details. `app/services/source_import_service.py` owns scan, staged execution in nested
  savepoints (tokenizer, architecture/model, datasets, weights; pipeline preparation; historical
  training run; checkpoints; final report/verification), provenance, artifact/file cleanup for
  failed savepoints, verification and controlled resume. It reuses M1 ModelConfig/registry and
  model rows, M2 tokenizer service/adapter and immutable tokenizer artifacts, M3 dataset
  version/record/artifact service and pipeline `create_run` + in-process pipeline worker,
  M4 training job/metric rows, M5 `CheckpointStorage`/`CheckpointValidator`/`ResumeManager`,
  Artifact Store and audit service; no parallel registry exists.
- **Architecture and model.** Source config bytes are preserved as an artifact. Required fields
  are extracted from top-level or nested `model`/`architecture` sections with aliases; optional
  fields absent from source are labeled `documented_reference`, never silently substituted.
  Missing/invalid required fields give `Incompatible` and `normalized_config=null`. Discrepancies
  vs ON-U-001 and parameter totals are reported; verified configs become immutable Model Studio
  versions with tokenizer link, artifacts, provenance and verification state.
- **Tokenizer.** Real M2 adapter validation + encode/decode inspection gates import; source bytes
  are stored unchanged and linked to the model. Missing/malformed tokenizers fail explicitly and
  other components continue.
- **Datasets.** Original bytes are content-addressed and preserved; records stream row by row
  and insert in batches. Duplicates are kept and flagged, malformed/empty rows counted, source
  split labels stored on records and represented in the M3 split manifest with real counts,
  `duplicates_excluded=false`, and a note that source labels were preserved. Compatibility is
  evaluated from actual tokenizer/model/context/training-config data; unverified tokenizer/model
  stays `Unverified`. No automatic cleaning or removal.
- **Weights and checkpoints.** Safetensors tensors are validated against the expected state
  dictionary from the normalized architecture (tied `lm_head` tolerated); `loadable` requires
  validation. Imported weights are Artifact kind `weights` with provenance. PyTorch legacy pickle
  is rejected; genuine ZIP archives are inspected structurally in pure Python with an allow-list
  of tensor-rebuild globals and reported `inspection_only` (never unpickled, no resumability
  claim). Safe descriptor conversion packages native M5 `.gckpt` bundles via
  `CheckpointStorage.package_directory`, preserving weights bytes and typed state/tensors, then
  validates with M5 before marking verified. Full plans require complete safe optimizer/
  scheduler/scaler/RNG/dataset-cursor/gradient-accumulation state; missing state degrades
  explicitly to weights-only fallback and is non-resumable.
- **Historical runs and resume.** Source history JSON/JSONL is parsed without inventing missing
  metrics. `training_jobs` rows mirror real M4 rows with `result_metadata.imported_historical=true`,
  `genesis_executed=false`, `execution_origin=imported_historical`, `metrics_origin=source_reported`,
  preserved source timestamps and a mirrored completed `jobs` row. Only a verified full
  resumable imported checkpoint can call M4/M5 resume to create a new queued Genesis job at the
  checkpoint step; weights-only returns `409 checkpoint_not_resumable`.
- **API and UI.** Owner-scoped endpoints under `/api/v1/imports` (source, profile, list, scan,
  detail, execute with `confirm=true`, verify, resources, provenance, project view, controlled
  resume). `/imports` renders the nine-stage workflow (source/inventory/preview/selection/
  confirmation/progress/report/failed items/verification/provenance/resume); `/unexus` shows
  the imported project view and links to existing Model Studio, Dataset Manager, Tokenizers and
  Training Center pages. Training Center marks imported historical runs as not Genesis-executed.
- **Known M7 limitations.** Real ON-U-001 files are absent and `GENESIS_UNEXUS_SOURCE_DIR` is
  unset, so real-source import remains pending; fixture E2E uses genuine small artifacts and
  identifier `ON-U-FIXTURE-001`. Genuine `torch.save` archives are inspection-only; conversion
  needs the documented safe descriptor contract. Parquet requires optional `pyarrow` (absent in
  this environment). CUDA and PostgreSQL verification remain pending where unavailable. Preview
  token counting is streamed but still runs in the API request.

### GPU Watcher protocol and notifications

- **Entities.** `compute_environments` stores owner, name, provider (`colab`, `kaggle`, `runpod`,
  `vast_ai`, `lambda_labs`, `paperspace`, `lightning_ai`, `custom`, `local`, `remote_linux`),
  status (`pending`, `connected`, `disconnected`, `revoked`), runtime status
  (`unknown`, `active`, `terminated`), workload (`unknown`, `idle`, `genesis_job`, `external`),
  hashed pairing code and expiry, heartbeat timestamps, state revision, and agent version.
  `compute_agent_tokens` stores hashed temporary bearer tokens with expiry and revocation.
  `compute_gpu_devices` stores the latest reported device per environment and index;
  `compute_events` stores owner-scoped watcher transitions. `notifications` stores the
  notification center and dedupe keys; `notification_preferences` stores per-owner category
  toggles.
- **Agent endpoints** use a bearer token and no browser session or CSRF:
  `POST /compute/agent/pair` (one-time code to temporary token), `/heartbeat` (runtime, workload,
  GPUs, agent version), and `/disconnect`. Pairing codes are single-use, expire after 10 minutes
  by default, and are stored only as SHA-256 hashes. Agent tokens expire after 60 minutes by
  default, are stored only as hashes, and are revoked when a new pairing code is issued or the
  environment is revoked. Pairing attempts are limited per client IP; heartbeat frequency is
  throttled per environment. The agent sends credentials in the `Authorization: Bearer` header,
  and CORS allows that header for configured browser origins.
- **Status derivation.** The server never trusts a stored GPU status. Environment freshness
  requires a valid heartbeat within the timeout (45 seconds default). Stale environments are
  reconciled to `disconnected` on owner reads, with runtime/workload set to `unknown` (unless
  termination was explicitly reported) and an event/notification recorded. A GPU is
  `available` only when the environment is fresh and connected, runtime is active, declared
  workload is idle, utilization is at most 10%, and used memory is at most 10% of total. Missing
  metrics or unknown workload yield `unknown`; other reported GPUs are `occupied`. Disconnected,
  pending, revoked, and stale environments always produce `unknown` GPU status.
- **Events, notifications, dedupe.** State transitions are compared with the previous revision
  and recorded as events with server timestamps and audit entries. Notifications are staged in
  the same transaction as the transition, filtered by per-owner category preference, and guarded
  by a unique `(owner_id, dedupe_key)` constraint so retries and repeated heartbeats do not
  duplicate alerts. Preferences change future notifications only.
- **Pending jobs.** For queued `training.run` jobs, eligibility checks look at the model version
  architecture (registered architecture support), parameter count and optional
  `required_memory_mb` against reported GPU memory, dataset and artifact availability, and
  compute compatibility (`environment_id` pins, runtime/workload state, available GPUs). Results
  list compatible GPU indexes or human-readable reasons. Nothing is executed; there is no job
  creation API yet and explicit user authorization will be required before execution exists.
- **Agent integration.** `agent/gpu_watcher_agent.py` is standard-library-only, parses
  `nvidia-smi`, pairs with an explicit URL and pairing code, heartbeats every 15 seconds by
  default, and sends a best-effort disconnect on Ctrl+C. `agent/colab_genesis_agent.ipynb` writes
  and runs that agent in a user-controlled Colab notebook. The agent never automates Google
  sign-in, inspects private account data, bypasses Colab restrictions, accepts job commands, or
  reads user files. Monitoring is complete; job execution permissions, signed assignments, and
  remote command handling are planned for Phase 4.

## 4. Current repository layout

```text
agent/
  gpu_watcher_agent.py      official stdlib-only agent (pair, heartbeat, disconnect)
  colab_genesis_agent.ipynb user-run Colab notebook that writes and runs the agent
  README.md
backend/
  alembic/
    env.py
    versions/0001_foundation.py, 0002_phase2_platform.py, 0003_tutorial_progress.py,
             0004_model_initializations.py, 0005_compute_watcher.py,
             0006_tokenizer_manager.py, 0007_dataset_pipeline.py,
             0008_training_engine.py
  app/
    main.py                  FastAPI app factory, middleware, startup migrations
    core/                    config, security, errors, storage, logging, middleware, migrations
    db/                      SQLAlchemy base, session factory, UTCDateTime type
    engine/                  config.py (M0), registry.py, architectures/decoder_transformer.py,
                             initialization.py, presets.py, init_cli.py (M1), tokenizers/ (M2),
                             data/ (M3), training/ (M4); never imported as a requirement by the
                             API process
    worker/                  durable dataset pipeline worker and training worker/CLIs
    models/                  user, project, model, model_initialization, dataset, dataset_pipeline,
                             tokenizer, training, job, artifact, audit, tutorial, compute,
                             notification
    schemas/                 Pydantic contracts (auth, project, overview, model, initialization,
                             dataset, dataset_pipeline, tokenizer, training, platform, tutorial,
                             compute, notification)
    services/                auth, project, overview, model, model_params, dataset,
                             artifact, job, audit, resource, tutorial, initialization, compute,
                             notification, tokenizer, dataset_tokenization, dataset_pipeline,
                             tokenizer_tasks, training_service
    ops/backup.py            backup, verify, and restore CLI
    api/
      deps.py                get_db, current session, CSRF dependency
      router.py
      routes/                auth.py, projects.py, overview.py, models.py, datasets.py,
                             dataset_pipeline.py, tokenizers.py, training.py, platform.py,
                             tutorial.py, compute.py, notifications.py, health.py
  tests/                     pytest suite (incl. test_dataset_pipeline.py, test_postgres.py)
  pyproject.toml
frontend/
  src/
    components/ui/           design system primitives
    components/layout/       AppShell, Sidebar, Topbar (compute indicator, notification bell)
    components/projects/     shared project create/edit modal
    components/models/       model, import, version, and tokenizer link panels/modals
    components/datasets/     dataset, import-version, tokenization, and pipeline panels/modals
    components/tokenizers/   train/import/uNexus modals and text inspector
    components/training/     training job configuration modal and real loss chart
    components/tutorial/     contextual help links to lessons
    context/                 AuthContext, ToastContext
    features/auth/           first-run setup and sign-in
    features/settings/       Resources and Audit log panels
    lib/                     API client, shared types, formatting, model/dataset helpers,
                             tutorial catalog
    pages/                   Overview, Projects, ProjectDetail, Models, ModelDetail, Datasets,
                             DatasetDetail, Tokenizers, TokenizerDetail, Training, Compute (GPU
                             Watcher), Notifications, Tutorial, TutorialLesson, Settings,
                             UpcomingModule, NotFound
```

Planned module folders keep the same boundaries:

```text
backend/app/
  models/          add training.py, checkpoint.py, experiment.py (Phase 3+)
  services/        add training_service.py, checkpoint_service.py (Phase 3+)
  engine/          existing initialization and tokenizer code; add data/, train/, evaluate/,
                   checkpoint/, telemetry/ in later milestones; never executed by the API
                   process
  connectors/      provider interface and job execution implementations (Phase 4)
  worker/          job runner process and lease loop (Phase 3)
frontend/src/
  features/        add training and checkpoint features as modules grow
  pages/           route-level composition only
```

## 5. Technology decisions

### Frontend

- **React 18 + TypeScript + Vite.** Fast local development, strict typing, simple static build.
- **Tailwind CSS with a small component layer.** Tokens are centralized in
  `frontend/tailwind.config.js` and `src/index.css`. The result is a dense, dark engineering
  workspace with neutral charcoal surfaces, subtle borders, restrained periwinkle accent, Inter
  for UI text, and JetBrains Mono for identifiers and micro labels.
- **React Router.** Routes exist for all nine sections now. Unfinished sections show an explicit
  "not enabled in this build" page with planned capabilities.
- **Typed API client in `src/lib/api.ts`.** One request path handles credentials, CSRF headers,
  error envelopes, aborts, and 204 responses. Types mirror the Pydantic schemas.
- **Context providers.** `AuthProvider` owns sign-in state and bootstraps the CSRF token.
  `ToastProvider` owns transient notifications.
- **Charts** use a small custom SVG component fed only by real training metrics; no chart
  library is bundled for M4.
- **Monaco Editor** is optional and reserved for advanced configuration editing in Phase 2/3.
- No UI state is presented as training truth. The monitor will render only events received from the
  API or WebSocket.

### Backend

- **FastAPI + Pydantic v2.** Typed contracts, automatic OpenAPI, dependency injection.
- **SQLAlchemy 2 + Alembic.** One model layer for SQLite and PostgreSQL. Alembic uses batch mode
  for SQLite migrations and `compare_type=True`. `alembic check` reports no drift.
- **Hugging Face `tokenizers` (M2).** Optional worker dependency pinned to `>=0.20,<1.0` for the
  Python training API. It is loaded lazily by `app/engine/tokenizers/` adapters, never at API
  import. M2 runs tokenizer training and dataset token counting as FastAPI background tasks in
  the API process; a durable worker process remains a later milestone.
- **SQLite by default.** A zero-setup local file at `backend/data/genesis.db` with foreign keys,
  a busy timeout, and WAL mode. PostgreSQL is selected with `GENESIS_DATABASE_URL` and uses the
  same models, constraints, and queries.
- **Services own transactions.** Routes parse input, call a service, and shape responses. Services
  commit or roll back explicitly.
- **Consistent API errors.** Every error uses:

  ```json
  {
    "error": {
      "code": "project_identifier_taken",
      "message": "A project with this identifier already exists. Choose a different identifier.",
      "fields": [{ "field": "identifier", "message": "This identifier is already in use." }]
    }
  }
  ```

  Validation failures use code `validation_error` and 422. Unexpected failures return
  `internal_error` with the request ID in `X-Request-ID`; details stay in structured server logs.

### Configuration

All settings use the `GENESIS_` prefix (`pydantic-settings`). Production requires
`GENESIS_COOKIE_SECURE=true`; wildcard CORS origins are always rejected because the API uses
credentialed cookies.

## 6. Data model

```text
users
  id             string(36) PK (UUID)
  email          string(320) unique, lowercase, indexed
  name           string(80)
  password_hash  string(255)  Argon2id
  role           string(20)   "owner"
  created_at, updated_at  timestamptz

sessions
  id             string(36) PK
  user_id        FK users.id ON DELETE CASCADE, indexed with expires_at
  token_hash     string(64) unique   SHA-256 of the raw cookie token
  csrf_token     string(64)          per-session token returned only to its client
  created_at, expires_at, revoked_at  timestamptz

projects
  id             string(36) PK
  owner_id       FK users.id ON DELETE CASCADE, indexed with updated_at
  name           string(80)
  identifier     string(40) unique, indexed, lowercase slug
  description    text
  objective      pretraining | fine_tuning | continued_pretraining | experimental
  status         active | archived
  created_at, updated_at  timestamptz
```

Both `objective` and `status` have database check constraints. Every project read, update, and
delete filters by `owner_id`; a project owned by another user returns 404, not 403, to avoid
revealing that it exists.

### Phase 2 tables (implemented)

| Table | Key fields |
| --- | --- |
| `models` | id, owner_id FK, project_id FK, name, identifier, series (`U`, `D`, `N`, `custom`), description, status (`active`, `archived`), created_at, updated_at. Identifier unique per owner. |
| `model_versions` | id, model_id FK, version, config JSON, param_count, param_breakdown JSON, tokenizer_id FK nullable (M2, set when a tokenizer version is linked), created_at. Version unique per model; immutable. |
| `datasets` | id, owner_id FK, project_id FK, name, identifier, description, status (`active`, `archived`), created_at, updated_at. Identifier unique per owner. |
| `dataset_versions` | id, dataset_id FK, version, format (`txt`, `jsonl`, `csv`, `json`), source_filename, text_field, notes, artifact_id FK, byte_size, sha256, encoding, record_count, unique_count, duplicate_count, malformed_count, empty_count, char_count, token_count (nullable, always null), train_count, validation_count, test_count, issues JSON, split_manifest JSON, split_created_at, created_at. Version unique per dataset; immutable. |
| `dataset_records` | id, dataset_version_id FK, record_index, line_no, split (`train`, `validation`, `test`, or null), text, char_count, is_duplicate. Indexed by version + split and version + duplicate. |
| `artifacts` | id, owner_id FK, sha256, size_bytes, media_type, filename, kind (`dataset_source`, `model_config`, `checkpoint`, `export`, `other`, and `tokenizer` added in M2), storage_key, created_at. Unique `(owner_id, sha256)`. |
| `jobs` | id, owner_id FK, project_id FK, kind, title, state (`queued`, `running`, `completed`, `failed`, `cancelled`), params JSON, result JSON, error_code, error_message, created_at, started_at, finished_at. |
| `audit_events` | id, owner_id FK, actor_id FK, action, resource_type, resource_id, summary, details JSON, created_at. Indexed by owner + created_at. |

All Phase 2 tables store UTC timestamps through the `UTCDateTime` column type (aware UTC in
Python, naive UTC in SQLite for compatibility). Every query scopes by `owner_id`. Database
cascades remove dependent rows on delete; the artifact cleanup service removes stored files that
no longer have an artifact row. Deleting a project also cleans up its unreferenced artifacts.

### Phase 2.5 table (implemented)

| Table | Key fields |
| --- | --- |
| `tutorial_progress` | id, owner_id FK (cascade), lesson_id, completed_at. Unique `(owner_id, lesson_id)`. Stores completed lessons only. |

### Phase 3 tables (implemented in M1, GPU Watcher, and M2)

| Table | Key fields |
| --- | --- |
| `tokenizers` | id, owner_id FK, project_id FK, name, identifier, version, algorithm (`bpe`, `wordpiece`, `unigram`), vocab_size requested, actual_vocab_size nullable, special_tokens JSON, normalization JSON, pre_tokenization JSON, decoder JSON, training_config JSON, source (`trained`, `imported`), source_provenance JSON, artifact_id FK nullable, artifact_sha256 nullable, artifact_size_bytes nullable, status (`queued`, `training`, `ready`, `failed`), error_code, error_message, language_metadata JSON, notes, created_at, updated_at. Unique `(project_id, identifier, version)`. Immutable version records; artifact key derives from SHA-256. |
| `dataset_tokenizations` | id, owner_id FK, dataset_version_id FK, tokenizer_id FK, run_number, token_count nullable, document_count nullable, failed_document_count nullable, status (`queued`, `running`, `completed`, `failed`), processing_config JSON, result_metadata JSON, error_code, error_message, created_at, started_at, completed_at. Unique `(dataset_version_id, tokenizer_id, run_number)`. Never modifies `dataset_versions`. |
| `model_initializations` | id, owner_id FK, model_id FK, model_version_id FK, architecture_key, model_family, config JSON, estimated_param_count, actual_param_count, param_match, param_breakdown JSON, seed, device, dtype, config_hash, initialization_hash, provenance JSON, weights_persisted (false), created_at. Immutable provenance; no weights stored. |
| `compute_environments` | id, owner_id FK, name, provider (`colab`, `kaggle`, `runpod`, `vast_ai`, `lambda_labs`, `paperspace`, `lightning_ai`, `custom`, `local`, `remote_linux`), status (`pending`, `connected`, `disconnected`, `revoked`), runtime_status (`unknown`, `active`, `terminated`), workload_kind, workload_job_id, pairing_code_hash, pairing_expires_at, heartbeat timestamps, agent_version, connected_at, revoked_at, state_revision, created_at, updated_at. |
| `compute_agent_tokens` | id, environment_id FK, owner_id, token_hash, agent_version, expires_at, revoked_at, created_at. Only hashes stored. |
| `compute_gpu_devices` | id, environment_id FK, device_index, name, memory_total_mb, memory_used_mb, utilization_percent, present, last_status, last_seen_at, unique environment + device index. |
| `compute_events` | id, owner_id, environment_id FK, device_index nullable, event_type, summary, details JSON, created_at. |
| `notifications` | id, owner_id, environment_id nullable, event_type, category, title, body, severity, resource_type, resource_id, dedupe_key, read_at, created_at; unique owner + dedupe_key. |
| `notification_preferences` | owner_id PK/FK, eight boolean category toggles, updated_at. |

### Planned tables

These are designs, not migrations. Each arrives with its phase.

| Table | Key fields | Phase |
| --- | --- | --- |
| `experiments` | id, owner_id, project_id, name, notes, model_version_id, dataset_version_id, training_config JSON, created_at | 3 |
| `training_runs` | id, job_id FK `jobs`, experiment_id, compute_environment_id, config JSON, current_step, max_steps, lease_owner, lease_expires_at, heartbeat_at, error_code | 3-4 |
| `job_events` | id, job_id, seq, type, payload JSON, created_at | 3 |
| `metrics` | job_id, step, train_loss, val_loss, perplexity, lr, tokens_processed, tokens_per_second, gpu util/memory, cpu, ram, timestamp | 3 |
| `checkpoints` | id, job_id, owner_id, label (latest/best/step), step, artifact key or path, manifest JSON, sha256, size_bytes, created_at | 3 |
| `evaluation_runs` | id, experiment_id, dataset_id, metrics JSON, created_at | 3-5 |

The artifact store exists in Phase 2 for dataset source files (`artifacts` metadata + local
content-addressed files). Checkpoints, exported weights, and other large results will use the same
store in later phases. The relational database keeps only metadata and content hashes.

## 7. API conventions

- Prefix: `/api/v1`. JSON request and response bodies, except dataset import, which is
  `multipart/form-data`. UTF-8.
- Dates are UTC ISO 8601 with `Z`.
- IDs are UUID strings.
- Lists use `limit` and `offset` and return `{ items, total, limit, offset }` where collection
  sizes can grow. Phase 1 project listing follows this.
- Mutations use `POST` for creation, `PATCH` for partial updates, `DELETE` for removal.
- Status codes: 200/201/204 success; 400 domain rule; 401 no valid session; 403 CSRF or origin;
  404 missing or not owned; 409 conflict; 413 too large; 422 validation; 429 throttled; 500
  unexpected; 503 dependency unavailable.
- OpenAPI is generated at `/api/v1/openapi.json` and rendered at `/api/v1/docs` while
  `GENESIS_EXPOSE_DOCS=true`.

### Phase 1 endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | None | API and database health |
| GET | `/auth/state` | None | Setup required, authenticated user, CSRF token if signed in |
| POST | `/auth/setup` | None, only while no owner exists | Create owner and session |
| POST | `/auth/login` | None, throttled | Create session |
| POST | `/auth/logout` | Session + CSRF | Revoke current session |
| GET | `/auth/me` | Session | Current user and CSRF token |
| PATCH | `/auth/profile` | Session + CSRF | Update display name |
| POST | `/auth/change-password` | Session + CSRF | Change password, revoke other sessions |
| GET | `/projects` | Session | Search, filter, paginate owned projects |
| POST | `/projects` | Session + CSRF | Create project |
| GET | `/projects/{id}` | Session, owned | Read project |
| PATCH | `/projects/{id}` | Session + CSRF, owned | Update name, description, objective, status |
| DELETE | `/projects/{id}` | Session + CSRF, owned | Delete project |
| GET | `/overview` | Session | Dashboard counts, recent projects, empty typed module lists |

### Phase 2 endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/models` | Session | List models with project, search, series, and status filters |
| POST | `/models` | Session + CSRF | Register a model in a project |
| POST | `/models/import` | Session + CSRF | Import a `genesis.model.v1` configuration as a new model and version |
| GET | `/models/{id}` | Session, owned | Read a model and its immutable versions |
| PATCH | `/models/{id}` | Session + CSRF, owned | Update, archive, or restore a model |
| DELETE | `/models/{id}` | Session + CSRF, owned | Delete a model and its versions |
| POST | `/models/{id}/versions` | Session + CSRF, owned | Register an immutable version and compute its parameter count |
| GET | `/models/{id}/versions/{version_id}/export` | Session, owned | Export the version as `genesis.model.v1` JSON |
| GET | `/datasets` | Session | List datasets with project, search, and status filters |
| POST | `/datasets` | Session + CSRF | Create a dataset collection in a project |
| GET | `/datasets/{id}` | Session, owned | Read a dataset and its versions |
| PATCH | `/datasets/{id}` | Session + CSRF, owned | Update, archive, or restore a dataset |
| DELETE | `/datasets/{id}` | Session + CSRF, owned | Delete a dataset, its records, and unreferenced source files |
| POST | `/datasets/{id}/versions/import` | Session + CSRF, owned | Import a TXT, JSONL, CSV, or JSON file as an immutable version (multipart; upload limit) |
| GET | `/datasets/{id}/versions/{version_id}/records` | Session, owned | List records with split, duplicate, and text search filters |
| POST | `/datasets/{id}/versions/{version_id}/split` | Session + CSRF, owned | Create or replace a `sha256-bucket-v1` split manifest |
| GET | `/audit` | Session | List owned audit events, newest first, optional `resource_type` filter |
| GET | `/resources` | Session | Artifact storage use, enforced limits, and workspace counts |
| GET | `/jobs` | Session | List job records with optional kind and state filters |
| GET | `/jobs/{id}` | Session, owned | Read one job record |

### Phase 2.5 endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/tutorial/progress` | Session | Completed lesson ids and real workspace requirement state |
| PUT | `/tutorial/progress/{lesson_id}` | Session + CSRF | Mark an available lesson complete or incomplete; rejects planned lessons and unmet requirements |

### Phase 3 endpoints (M1 and GPU Watcher)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/models/{id}/versions/{version_id}/initializations` | Session, owned | List model initialization provenance for an immutable version |
| GET | `/compute/summary` | Session | Counts of environments, verified available GPUs, queued jobs, and eligible jobs |
| GET | `/compute/environments` | Session | List owned compute environments with derived status, GPUs, and pending-job eligibility |
| POST | `/compute/environments` | Session + CSRF | Create an environment and receive a one-time pairing code (shown once) |
| GET | `/compute/environments/{id}` | Session, owned | Read one environment |
| POST | `/compute/environments/{id}/pairing-code` | Session + CSRF, owned | Issue a new pairing code, disconnect the environment, and revoke previous agent tokens |
| POST | `/compute/environments/{id}/revoke` | Session + CSRF, owned | Revoke the environment, its pairing code, and agent tokens |
| GET | `/compute/events` | Session | List owned watcher transitions, newest first |
| POST | `/compute/agent/pair` | One-time pairing code | Exchange code for a temporary bearer token |
| POST | `/compute/agent/heartbeat` | Agent bearer token | Report runtime, workload, GPU metrics, and agent version |
| POST | `/compute/agent/disconnect` | Agent bearer token | Report that the agent or runtime is stopping |
| GET | `/notifications` | Session | List notifications, optional `unread_only`, total, and unread count |
| GET | `/notifications/preferences` | Session | Read per-category notification toggles |
| PUT | `/notifications/preferences` | Session + CSRF | Update one or more toggles; affects future notifications only |
| POST | `/notifications/{id}/read` | Session + CSRF, owned | Mark one notification read |
| POST | `/notifications/read-all` | Session + CSRF | Mark all owned notifications read |

### Phase 3 Tokenizer Manager endpoints (M2)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/tokenizers/capabilities` | Session | Supported algorithms, options, defaults, special token rules, and upload limit |
| GET | `/tokenizers` | Session | List owned tokenizer versions with project, search, algorithm, source, and status filters |
| POST | `/tokenizers` | Session + CSRF | Validate and queue real tokenizer training on a dataset version (202) |
| POST | `/tokenizers/import` | Session + CSRF | Validate multipart `tokenizer.json`, preserve bytes, record checksum, and import (201) |
| GET | `/tokenizers/unexus/compatibility` | Session | Inspect authorized read-only uNexus v0.1 source and report verified, incompatible, or unavailable |
| POST | `/tokenizers/import/unexus` | Session + CSRF | Import a verified compatible uNexus tokenizer without modifying originals |
| GET | `/tokenizers/{id}` | Session, owned | Detail, checksum status, version history, associated models and datasets, provenance |
| POST | `/tokenizers/{id}/inspect` | Session + CSRF, owned | Encode/decode a sample with the stored artifact; returns IDs, pieces, count, decoded text |
| GET | `/tokenizers/{id}/export` | Session, owned | Export `tokenizer.json` with SHA-256 header; blocked on checksum mismatch |
| DELETE | `/tokenizers/{id}?confirm=true` | Session + CSRF, owned | Delete an unreferenced tokenizer version and its stored artifact; blocked while in use |
| GET | `/datasets/{id}/versions/{version_id}/tokenizations` | Session, owned | List dataset tokenization runs and real counts per tokenizer version |
| POST | `/datasets/{id}/versions/{version_id}/tokenizations` | Session + CSRF, owned | Queue real token counting for a ready tokenizer version (202); guarded against duplicates |
| POST | `/models/{id}/versions/{version_id}/tokenizer` | Session + CSRF, owned | Link, replace (with `confirm_replace=true`), or unlink a tokenizer version after compatibility checks |

### Phase 3 uNexus Importer endpoints (M7, implemented)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/imports/source` | Session | Configured read-only source status (`GENESIS_UNEXUS_SOURCE_DIR`) |
| GET | `/imports/profile` | Session | Documented ON-U-001 profile and supported formats |
| POST | `/imports/scan` | Session + CSRF | Scan authorized directory/ZIP read-only, inventory files, store preview (201) |
| GET | `/imports` | Session, owned | List owner-scoped import scans/reports |
| GET | `/imports/{id}` | Session, owned | Stored inventory, preview, selection, report |
| POST | `/imports/{id}/import` | Session + CSRF, owned | Confirmed partial-capable staged import (`confirm=true` required) |
| POST | `/imports/{id}/verify` | Session + CSRF, owned | Re-hash imported artifacts and check source unchanged |
| GET | `/imports/{id}/resources` | Session, owned | Provenance links created by one import |
| GET | `/imports/provenance` | Session, owned | Filter provenance by import/project/type/resource |
| GET | `/imports/projects/{project_id}` | Session, owned | uNexus project view (architecture, resources, history, verification, warnings) |
| POST | `/imports/{id}/resume` | Session + CSRF, owned | Create a new queued Genesis job from a verified full resumable checkpoint (202) |

### WebSocket live event channel (M6, implemented)

`GET /api/v1/ws/events` (WebSocket) authenticates the session cookie and streams owner-scoped persistent
`job_events` from an integer cursor. Query parameters: `job_id`, `worker_id`, `evaluation_run_id`,
`after_id`. Client JSON messages: `subscribe`, `unsubscribe`, `resume`, `ping`. Server messages:
`connected`, `event`, `ready`, `subscribed`, `heartbeat`, `pong`, `error`. REST event endpoints remain
available when WebSockets are unavailable.

### Earlier planned real-time channel notes

Phase 3/4 adds `GET /api/v1/jobs/{job_id}/stream` as a WebSocket. Authentication uses the same
session cookie and validates the `Origin` header. Events are sequenced per job
(`seq`, `type`, `payload`). On reconnect, the client sends the last seen `seq` and the server
replays from `job_events` before resuming live delivery. Control commands stay on regular
authenticated, CSRF-protected HTTP endpoints (`pause`, `resume`, `stop`, `checkpoint`). A command
returns 409 when the compute provider cannot support it. Unsupported controls are disabled in the
UI instead of pretending to work.

## 8. Training engine design (Phase 3)

The detailed, milestone-based Phase 3 plan is in [PHASE3_PLAN.md](PHASE3_PLAN.md). Milestone 0
(`backend/app/engine/config.py`) is implemented: a strict `TrainingConfig`, model compatibility
rules, batch and token math, and a stable configuration hash. It has no PyTorch dependency and no
execution path. Milestone 1 (model initialization) is implemented in `app/engine/registry.py`,
`app/engine/architectures/decoder_transformer.py`, `app/engine/initialization.py`,
`app/engine/presets.py`, and `app/engine/init_cli.py`; see section 3.4. Milestone 2 (Tokenizer
Manager) is implemented in `app/engine/tokenizers/`, `app/services/tokenizer_service.py`,
`app/services/dataset_tokenization_service.py`, and `app/services/tokenizer_tasks.py`; see the
Tokenizer Manager section in 3.4. Milestone 3 (Dataset Pipeline), M4 (Training Engine), and M5
(Checkpoint Manager) are implemented in `app/engine/data/`, `app/engine/training/`,
`app/engine/checkpointing/`, their services, and the workers; see section 3.4. The sections below
describe the target engine design (evaluation/benchmarking, experiments, and job-event/WebSocket
monitoring remain future work; M2 tokenizer training and counting still run as FastAPI background
tasks, not in a separate worker process).

The engine lives in `backend/app/engine` and runs in a separate worker process. The API and worker
share only the database and artifact paths.

### Job lifecycle

```text
queued → leased → preparing → running → (paused) → running → finalizing → completed
                                                        ↘ stopping → stopped
                                                        ↘ failed
                                                        ↘ interrupted → queued (resume from checkpoint)
```

- The API validates a training configuration, creates an `experiment` and a `queued` job, then
  returns 202. It never trains inside the request.
- A worker leases one job with an atomic compare-and-set on `lease_expires_at` and writes periodic
  heartbeats. A job with an expired lease becomes `interrupted`, not silently duplicated.
- Only one active lease exists per job. Resume always loads a named checkpoint and continues at
  `checkpoint.step + 1`.
- Stop is cooperative: the worker finishes the current step, writes a final checkpoint when
  possible, then exits. Maximum execution time is enforced by the worker and by lease expiry.

### Modules

| Module | Responsibility |
| --- | --- |
| `engine/config.py` | Typed model, data, and optimizer configuration; identical to API schemas |
| `engine/model/` | Transformer blocks, embeddings, attention, normalization, positional encoding, LM head |
| `engine/data/` | Streaming dataset reader, deterministic shuffling, packing, train/validation splits |
| `engine/tokenizers/` | **Implemented (M2):** adapter interface, registry, Hugging Face BPE/WordPiece/Unigram training, import validation, inspection, encode/decode helpers, and export checks |
| `engine/train/` | Step loop, AMP (FP32/FP16/BF16), gradient accumulation, clipping, scheduler |
| `engine/evaluate/` | Validation loss, perplexity, task metrics, benchmark adapters |
| `engine/checkpoint/` | Atomic save/load of model, optimizer, scheduler, RNG, step, config, data cursor |
| `engine/telemetry/` | GPU/CPU/RAM sampling, throughput, structured logs, aggregated metric events |
| `engine/runtime/` | Worker loop, cancellation flags, heartbeat, timeout handling |

### Validation rules

Configuration errors name the field and the conflict. The platform does not silently change
values. Implemented in Phase 2 (`ModelConfig`, strict; errors use `config.<field>` paths):
`architecture` must be `decoder_only_transformer`; unknown fields are rejected;
`hidden_size` 8–16,384; `num_layers` 1–256; `attention_heads` 1–512 and must divide
`hidden_size`; `num_kv_heads` is empty or 1–512, must divide `attention_heads`, and cannot exceed
it; `feed_forward_size` 8–131,072; `context_length` 1–1,048,576; `vocab_size` 2–1,000,000;
`tokenizer.vocab_size` 2–1,000,000 and cannot exceed `vocab_size`; `dropout` 0–0.5; enums limited
to the options shown in Model Studio.

Further training-configuration rules for Phase 3:

Examples:

- `hidden_dim` must be divisible by `attention_heads`.
- `feed_forward_dim` must be positive; models may allow a non-multiple for experimental runs, but
  the engine must implement that choice explicitly.
- Context length must be positive and fit the positional encoding configuration.
- Vocabulary size must be at least 2 and match the selected tokenizer.
- Tokenizer vocabulary size must not exceed the model vocabulary size unless the embedding resize
  is explicit.
- Warmup steps cannot exceed maximum steps.
- Minimum learning rate cannot exceed the peak learning rate.
- FP16 is rejected on hardware or backends without support when the provider reports capabilities.
- Batch size, gradient accumulation, context length, and precision must fit reported device memory.
- Maximum execution time must be positive and within the provider's session limit.
- Dataset token count must exceed at least one context window for the selected batch settings.

### Parameter count

Implemented in `backend/app/services/model_params.py` for a decoder-only Transformer with
vocabulary `V`, hidden size `d`, layers `L`, feed-forward size `F`, context length `T`, attention
heads `H`, and effective KV heads `K` (`K = H` when `num_kv_heads` is empty):

- Token embeddings: `V * d`; learned absolute positions add `T * d`; RoPE adds no parameters.
- Attention per layer: `2 * d * d + 2 * d * kv_dim`, where `kv_dim = (d / H) * K`. Bias adds
  `2 * d + 2 * kv_dim` per layer when enabled.
- Feed-forward per layer: SwiGLU uses three matrices, `3 * d * F`, plus bias `2 * F + d` when
  enabled; GELU uses two matrices, `2 * d * F`, plus bias `F + d`.
- Normalization: `d` per RMSNorm block, `2 * d` per LayerNorm block (weight and bias). There are
  two blocks per layer plus one final block.
- Output head: `d * V` when embeddings are untied and zero when tied; the head has no bias.
- Dropout uses no parameters.

The count is a direct estimate computed from the stored configuration and shown with a component
breakdown in Model Studio. Importing a configuration recomputes the count; a number from an external
file is never trusted. No weights are created by this estimate.

### Checkpoint format

A checkpoint is a directory or archive with a manifest:

```text
checkpoint-0001200/
  manifest.json          format_version, job_id, step, config hash, created_at, files with sha256
  model.safetensors      or model.pt
  optimizer.pt           optimizer state
  scheduler.pt           scheduler state
  rng_state.json / .pt   Python, NumPy, Torch CPU and CUDA RNG states
  trainer_state.json     global step, tokens seen, best metric, data cursor, precision
```

Writes happen to a temporary path and are renamed only after hashing succeeds. A checkpoint is
never overwritten. `latest` and `best` are labels or pointers, not separate copies. Restore
validates format version, config compatibility, shard hashes, and step before loading. Export
creates a new artifact and leaves the checkpoint intact.

### Recovery after disconnect

1. The worker writes checkpoints at the configured interval and before a cooperative stop.
2. If the stream or compute session drops, the environment is marked `disconnected` after missed
   heartbeats. The job stays `interrupted` with its last acknowledged step.
3. When a runtime reconnects, the agent reports existing local checkpoints and hashes.
4. The user chooses a checkpoint or accepts the latest verified one. Genesis schedules a new lease
   with `resume_from`.
5. The worker verifies the checkpoint and continues. Metrics remain in the same job history, with
   an event marking the interruption and resume boundary.

## 9. GCG Compute Connector (Phase 4)

Google Colab has no official API for remote-controlling a user's notebook from another service.
Genesis does not automate Google sign-in, bypass Colab limits, or depend on unofficial
remote-control channels. The connection is always initiated and authorized by the user inside a
runtime they control.

### Components

- **Compute service (API):** registers environments, creates one-time pairing codes, issues
  short-lived agent tokens, exposes environment/job status, accepts revocations.
- **Agent gateway (API process or separate service in Phase 4):** accepts outbound WebSocket
  connections from agents, authenticates each frame's token scope, routes job events to the job
  stream, and records heartbeats.
- **Execution agent (`agent/`):** a small Python package the user starts in Colab. It opens an
  outbound connection, reports capabilities, receives signed job assignments, verifies them, runs
  the training engine, and streams events. It also supports local GPU and remote Linux runtimes.

### Provider-neutral connector interface

```python
class ComputeConnector(Protocol):
    provider: str

    def capabilities(self) -> ProviderCapabilities: ...
    async def submit(self, job: JobAssignment) -> None: ...
    async def cancel(self, job_id: str, mode: CancelMode) -> None: ...
    async def pause(self, job_id: str) -> None: ...        # optional
    async def resume(self, job_id: str) -> None: ...       # optional
    async def request_checkpoint(self, job_id: str) -> None: ...
    def supports(self, capability: str) -> bool: ...
```

Provider capabilities tell the UI which controls to enable. The training engine consumes the same
`JobAssignment` and emits the same event types regardless of provider. Adding a provider means
implementing this interface plus agent bootstrap; it does not change the engine or job schema.

### Pairing and authentication flow

```text
User                Genesis API                 Agent Gateway             Colab agent
 │  create env            │                           │                       │
 ├───────────────────────►│                           │                       │
 │  one-time code (5 min) │                           │                       │
 │◄───────────────────────┤                           │                       │
 │  paste bootstrap in Colab notebook                   │                       │
 ├──────────────────────────────────────────────────────┼──────────────────────►│
 │                        │                           │  exchange code        │
 │                        │                           │◄──────────────────────┤
 │                        │  verify code, issue agent │                       │
 │                        │  token (scoped, short TTL)│                       │
 │                        │                           ├──────────────────────►│
 │                        │                           │  outbound WSS connect │
 │                        │                           │◄──────────────────────┤
 │  see environment connected, submit authorized job   │                       │
 ├───────────────────────►│  validate, queue job      │                       │
 │                        ├──────────────────────────►│  signed assignment    │
 │                        │                           ├──────────────────────►│
 │  live metrics/logs     │                           │  events + heartbeats  │
 │◄───────────────────────┼───────────────────────────┤◄──────────────────────┤
```

Security rules:

- The pairing code is high-entropy, single-use, short-lived, stored only as a hash, and bound to
  one owner and provider.
- The agent token is scoped to one environment and allowed job types, expires quickly, can be
  rotated, and is revoked when the user disconnects or the environment is removed.
- The agent connects outbound. No inbound ports or tunnels are opened. No Google credentials are
  collected or stored.
- Job assignments are signed by Genesis and include owner, environment, job, experiment, config
  hash, expiry, and nonce. The agent verifies the signature and refuses expired or replayed jobs.
- The agent supports a fixed set of operations: start an engine job, stop it, save a checkpoint,
  resume it, and upload artifacts. It does not run arbitrary shell commands, open arbitrary files,
  or install arbitrary packages on request.
- The API never accepts code from the browser for execution on the agent.
- Logs and metrics are treated as untrusted data: length-limited, parsed as JSON, stored
  append-only, and rendered as text, never HTML.
- Disconnect handling: missed heartbeats mark an environment `disconnected`; the UI shows that
  state, keeps the job record, and offers checkpoint recovery. Reconnect does not auto-run a new
  job without a fresh authorized assignment.

### Data movement

- Datasets and checkpoints are transferred through short-lived scoped URLs from the artifact store
  or streamed in chunks through the gateway. The Colab runtime never receives database
  credentials.
- Checkpoints are uploaded with a manifest and verified hashes. Partial uploads are discarded.
- The browser receives only normalized events, never raw agent tokens or provider credentials.

## 10. Security model

### Implemented controls (Phases 1 and 2)

- **Password storage:** Argon2id (19 MiB, time cost 2, parallelism 1), 32-byte hash, random salt.
- **Sessions:** 256-bit random token, SHA-256 hash stored in `sessions`, 7-day default lifetime.
  Cookie is HttpOnly, SameSite=Lax, Secure in production, path `/`. Logout revokes the row.
- **CSRF:** each session has a random CSRF token. Every unsafe authenticated request must send it
  in `X-CSRF-Token`; comparison uses `hmac.compare_digest`.
- **Origin checks:** unsafe requests with an `Origin` header outside `GENESIS_ALLOWED_ORIGINS` are
  rejected before reaching a route. CORS allows credentials only for exact configured origins and
  never `*`.
- **Login throttling:** eight failed attempts per IP and email in a 15-minute in-memory window,
  returning 429 with `Retry-After`. Unknown emails run a dummy Argon2 verification to reduce
  timing differences.
- **Authorization:** project queries always include `owner_id`. Future resources use the same
  pattern plus explicit role checks. 404 hides other owners' objects.
- **Setup gate:** `/auth/setup` works only while there is no user. The owner account cannot be
  created again through the API.
- **Input validation:** Pydantic schemas and custom validators; length limits on all fields;
  status and objective enums; check constraints in the database.
- **Request limits:** JSON content length is limited (1 MB default) and filled-out bodies are
  bounded by field validators. `BodyLimitMiddleware` enforces the limit on declared
  `Content-Length` and on streamed or chunked bodies. The dataset import route is the only upload
  path; it accepts multipart bodies up to `GENESIS_MAX_UPLOAD_BYTES` (25 MB default). There is no
  resumable upload yet.
- **Upload and dataset limits (Phase 2):** only `.txt`, `.jsonl`/`.ndjson`, `.csv`, and `.json`
  files decoded as UTF-8 (BOM accepted); at most `GENESIS_MAX_DATASET_RECORDS` (50,000) records and
  `GENESIS_MAX_RECORD_CHARS` (100,000) characters per record; total artifact storage capped at
  `GENESIS_MAX_STORAGE_BYTES` (500 MB default); upload limit cannot exceed the storage limit.
- **Artifact storage (Phase 2):** files are content-addressed by SHA-256 under
  `ARTIFACT_ROOT/sha256/<prefix>/<hash>`; paths never include client input. Writes are atomic.
  A file is removed only when no artifact row references its key. Sanitized client file names are
  metadata only.
- **Audit (Phase 2):** append-only `audit_events` for project, model, version, dataset, version,
  job, and artifact actions, owner-scoped. Authentication events are not recorded yet.
- **PostgreSQL timezone handling (Phase 2):** all tables use an aware-UTC `UTCDateTime` column
  type, verified against real PostgreSQL 16.
- **Production docs default (Phase 2):** in production, `/api/v1/docs` and
  `/api/v1/openapi.json` are disabled unless `GENESIS_EXPOSE_DOCS=true` is set explicitly.
- **Headers:** `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  restrictive `Permissions-Policy`, API `Content-Security-Policy: default-src 'none'`,
  `Cache-Control: no-store`, `Cross-Origin-Resource-Policy`, and HSTS in production.
- **Host validation:** `TrustedHostMiddleware` uses `GENESIS_ALLOWED_HOSTS`.
- **Logging:** JSON logs include timestamp, level, logger, message, request ID, method, path,
  status, and duration. Passwords, cookies, CSRF tokens, and request bodies are never logged.
- **Error handling:** expected errors return safe messages and stable codes. Unexpected errors
  return a generic message plus request ID; stack traces stay in server logs.
- **No arbitrary execution:** no code execution or shell endpoint exists. The only upload is the
  validated dataset text import added in Phase 2; client file names are never used as paths.

### Production hardening required before public deployment

The Phase 2 deployment security review in [SECURITY.md](SECURITY.md) records the controls, issues
fixed, residual risks, a production checklist, and a Caddy example with a SPA Content-Security-Policy.
The main required steps:

- Serve the SPA and API behind TLS with Caddy (the supported reverse proxy; Genesis does not use Nginx), and set
  `GENESIS_ENVIRONMENT=production`, `GENESIS_COOKIE_SECURE=true`, real `GENESIS_ALLOWED_ORIGINS`
  and `GENESIS_ALLOWED_HOSTS`, and leave `GENESIS_EXPOSE_DOCS` unset or `false` unless docs are
  intentionally public.
- Use PostgreSQL and migrations as a release step (`GENESIS_AUTO_MIGRATE=false`), with
  `pg_dump`/`pg_restore` on `PATH` for the backup CLI.
- Move login throttling to Redis or PostgreSQL for multiple API workers. Trust proxy headers only
  from the known proxy. Add proxy-level rate limits.
- A Content-Security-Policy is now sent by the API for the served SPA (F4, added 2026-12-27).
- Schedule `app.ops.backup backup`, run `verify`, and test `restore`. Backups are not encrypted;
  store them on protected encrypted storage.
- Extend audit records to authentication, job control, checkpoint deletion, and token issuance;
  restrict database permissions for append-only enforcement.
- Rotate signing keys and agent token secrets through a secret manager.
- Add retention limits for logs, events, metrics, and agent tokens.
- Add MFA and a verified account recovery process before multi-user exposure.
- Move large dataset parsing to a background worker and enforce request timeouts.

### Planned authorization model

Phases 1 and 2 have one `owner` (the single workspace owner). The platform ownership structure
(GCG Company → Genesis → studios/projects) is documented in section 1.1 as a conceptual layer.
Multi-user workspaces add `workspace_members` with roles `owner`, `maintainer`, and `viewer`.
Every resource keeps `owner_id` (workspace scope) and a project link where applicable. Policy
checks move into one service so routes, WebSockets, and agents use the same rules. Agent tokens are
narrower than user sessions: one environment, allow-listed job actions, and one active job lease.

## 11. Frontend architecture

- **Route shell:** `AppShell` provides a fixed sidebar on desktop and an off-canvas drawer on
  smaller screens, a sticky top bar with breadcrumbs and an account menu, a skip link, and one
  `<main>` region.
- **Auth gate:** `AuthProvider` loads `/auth/state` at startup. Loading shows a boot screen;
  network failure shows a retry screen; an unauthenticated state shows the setup or sign-in page.
  A 401 from any protected call broadcasts an event, clears the session, and shows a notice.
- **API boundary:** all network calls go through `src/lib/api.ts`. It attaches cookies and CSRF,
  converts error envelopes to `ApiError`, maps field errors, preserves abort errors, and never
  stores secrets in local storage.
- **UI kit:** `Button`, `Badge`, `Alert`, `Field`, inputs, `Modal`, `ConfirmDialog`, `EmptyState`,
  `ErrorState`, `PageHeader`, `Skeleton`, and `Logo`. Modal handles focus trap, Escape, backdrop
  click, body scroll lock, and focus return.
- **Design language:** charcoal `#0b0d10` canvas, `#12151a` panels, 1 px `#232832` borders, compact
  6–8 px radii, Inter UI text, JetBrains Mono metadata, a single periwinkle accent, and semantic
  success/warning/danger colors. There are no decorative AI images, neon glows, or oversized
  cards. Phase status uses small `P3`–`P5` labels for modules not yet enabled.
- **Phase 2 pages:** Model Studio (`/model-studio`, `/model-studio/:id`) and Dataset Manager
  (`/datasets`, `/datasets/:id`) use the same primitives. Lists support search, project, and status
  filters (plus series for models). Detail pages show immutable versions, the parameter breakdown
  or import diagnostics, record browsing, split controls, JSON export, and typed-confirmation
  delete. Project detail pipeline links pass `?project=` to pre-filter both modules.
- **Settings panels:** Resources shows the artifact storage bar, workspace counts, and enforced
  limits. Audit log lists the newest 25 events with Load more. Both read from the platform API.
- **Tutorial pages:** `/tutorial` shows the Start from the beginning onboarding hero, saved
  progress, the 16-step beginner learning path, search, category, difficulty, and status
  filters, and lesson cards grouped by category. `/tutorial/:lessonId` renders the interactive
  guide with validated practice fields, pulsing click targets, page visuals, lesson sections,
  requirement state, links to the matching module, and previous/next navigation. Passing
  `?guide=1` (or opening the onboarding lesson) starts the guide immediately. Auto-completion
  runs only for lessons whose requirement is satisfied by real workspace rows; any future id
  in `PLANNED_LESSON_IDS` stays locked.
- **Contextual help:** `ContextHelp` renders compact lesson links under the header of Overview,
  Projects, project detail, Model Studio, model detail, Dataset Manager, dataset detail,
  Settings, and planned module pages.
- **Honest states:** every disabled module has its own explanation and planned capability list.
  Unavailable token counts display as `Unavailable` with the reason. Dashboard collections without
  data show zero counts and the module phase, never placeholder charts.

### Live Training Monitor design (Phase 3 UI)

- Header: job name, experiment, provider, state badge, and elapsed time.
- Metric strip: step/max steps, progress, train loss, validation loss, perplexity, tokens processed,
  tokens per second, elapsed time, ETA, GPU utilization, GPU memory, CPU, RAM, checkpoint status.
- Charts (Recharts): training loss, validation loss, learning rate, GPU memory, throughput. Points
  are appended only from received events; gaps are gaps.
- Unavailable metrics display `Unavailable` with a short reason (for example "Provider does not
  report CPU utilization") instead of zero.
- Controls map to API commands and provider capabilities: Pause, Resume, Stop safely, Save
  checkpoint, View logs. A control the provider cannot support is disabled with an explanation.
- Reconnect uses the WebSocket sequence cursor and shows "Reconnecting" until replay completes.
  No fake progress animation bridges a gap.

## 12. Testing strategy

Phase 2.5 includes 60 pytest tests. On SQLite, 58 pass and 2 PostgreSQL tests skip unless
`GENESIS_TEST_POSTGRES_URL` is set. The PostgreSQL tests were run separately against a real
PostgreSQL 16 server during Phase 2 and both passed; they were not re-run for the Phase 2.5
tables.

- Auth: first-run state, setup, duplicate setup, validation, login, logout, CSRF, profile update,
  password change and session revocation, protected routes.
- Projects: CRUD, duplicate identifiers, invalid field cases, filters, search wildcard escaping,
  pagination, unauthenticated/CSRF rejection, and cross-owner access returning 404.
- Overview: auth requirement, real zero state, counts and ordering after real projects, model and
  dataset counts, storage bytes.
- Models: registry CRUD, identifier and version conflicts, strict config validation field paths,
  parameter count for several architectures (embeddings, learned positions, GQA, SwiGLU/GELU,
  RMSNorm/LayerNorm bias, tied and untied heads), archive blocking new versions, export/import
  round-trip, ownership isolation.
- Datasets: TXT, JSONL, CSV, and JSON imports, UTF-8 and BOM handling, empty and malformed rows,
  duplicate flags and exclusion from splits, deterministic split reproducibility, archive
  blocking imports and splits, artifact deduplication and cleanup on delete, record filters and
  pagination, upload and limit enforcement, ownership isolation.
- Platform services: audit events survive deletion and are owner-scoped, resources report storage,
  counts, and limits, job list and detail endpoints, job state transitions for imports.
- Backups: SQLite backup/verify, tamper detection, restore with `--force`, dialect mismatch
  refusal, artifact restore with hash checks.
- PostgreSQL: end-to-end API flow on real PostgreSQL 16, and `pg_dump`/`pg_restore` backup and
  restore through the backup CLI (requires `GENESIS_TEST_POSTGRES_URL`).
- Security: health, API docs availability and production default, headers, CORS allow/deny,
  origin blocking, oversized bodies (including streamed and chunked), login throttling, error
  envelope, server field names only.
- Tutorial (Phase 2.5): authentication required, strict boolean payload, CSRF on changes,
  idempotent completion, reversible manual progress, requirement gating against real project,
  model, version, dataset, import, and split rows, planned lessons rejected, unknown lessons
  rejected, no audit noise or resource count changes.
- Training config foundation (Phase 2.5): uNexus batch math (49,152 tokens per step), strict field
  rejection, numeric bounds, schedule rules, context-length compatibility, and stable hash.

Frontend verification: strict TypeScript check and production Vite build. The Phase 2 pages were
also exercised against the running local API in a browser during development; that walkthrough is
not an automated browser test.

Later phases add:

- Engine unit tests: parameter counts, shape checks, deterministic batches, checkpoint round-trip,
  resume equivalence for a short run, validation rules.
- Connector contract tests with a local fake agent for pairing, token expiry, replay, disconnect,
  and checkpoint recovery.
- WebSocket reconnect tests with sequence replay.
- End-to-end browser tests for setup, projects, and a short real training run on CPU.
- Model/dataset property tests and golden-file tests for config validation messages.

## 13. First practical demonstration path

The target demonstration is: import an existing uNexus v0.1 project, inspect its architecture and
datasets, connect a user-authorized Google Colab runtime, resume its checkpoint, and monitor real
training in Genesis.

That requires work beyond Phase 1 and the Phase 2 modules:

1. **Phase 2 (partly complete):** `genesis.model.v1` JSON round-trips model configurations through
   Model Studio export and import. Dataset Manager stores source files unchanged and reports real
   parsing diagnostics, samples, and split manifests. A full project bundle
   (`genesis.project.json`) that imports model, tokenizer metadata, dataset manifests, and
   checkpoint references across projects is still pending.
2. **Phase 3:** a checkpoint inspector and engine-compatible loader for the uNexus checkpoint
   format, plus a resume API and worker lease.
3. **Phase 4:** the Colab agent bootstrap, pairing, signed assignment delivery, outbound event
   stream, and checkpoint upload/recovery.
4. **UI:** Model Studio import view, dataset preview, Compute environment page, Training Center
   resume flow, and Live Training Monitor.

No uNexus v0.1 files are present in this repository, so the path is specified here and not
simulated in Phase 1.

## 14. Phase acceptance criteria

### Phase 1 (complete)

- Backend starts, migrates an empty database, and serves authenticated APIs.
- Frontend builds with strict TypeScript and works at desktop and smaller widths.
- First-run owner setup and sign-in work against the real API.
- Projects persist across reloads and are scoped to the owner.
- All nine sections are reachable; unfinished sections explain their status.
- Automated security and CRUD tests pass.

### Phase 2 (complete, with stated limits)

- Model configurations validate with precise messages (`config.<field>` paths) and persist per
  project with immutable versions. Covered by tests.
- Parameter estimate matches direct calculation tests for several architectures, including GQA,
  SwiGLU/GELU, learned positions, normalization variants, and tied/untied heads.
- Dataset import never mutates source files; statistics and malformed/empty/duplicate reports are
  real. Source files are stored content-addressed and cleaned when unreferenced.
- Train/validation/test splits are reproducible from a saved seed, ratios, and manifest
  (`sha256-bucket-v1`); duplicates are excluded.
- `genesis.model.v1` JSON export round-trips through Model Studio import.
- Shared model registry, artifact storage, job records, audit log, and resource reporting exist and
  are covered by tests.
- Real PostgreSQL 16 verification and database/artifact backup and restore pass, including
  `pg_dump`/`pg_restore`.
- Security review is documented in [SECURITY.md](SECURITY.md).
- Deliberately not in Phase 2: tokenizer training, tokenizer files, token counts (always shown as
  unavailable), standalone tokenizer registry, training jobs, background worker, jobs UI, and
  model/dataset/tokenizer links for training.

### Phase 2.5 (complete)

- Tutorial is a permanent navigation section with 56 available lessons across seven categories,
  including the onboarding lesson, search, difficulty levels, reading time, step lists,
  interactive guides with validated practice fields, pulsing click targets, and page visuals.
- Progress persists per owner. Requirement lessons cannot complete until the real workspace
  state meets the requirement; any future planned lesson ids cannot complete.
- Contextual help links open the related lesson from the relevant module pages.
- The Phase 3 plan is written in [PHASE3_PLAN.md](PHASE3_PLAN.md) and Milestone 0 (training
  configuration contract) is implemented with tests.

### Phase 3

- Milestones M0 (training configuration contract), M1 (model initialization), and M2 (Tokenizer
  Manager) are done; GPU Watcher monitoring and notifications are implemented ahead of Phase 4.
  Remaining milestones M3–M8 are tracked in [PHASE3_PLAN.md](PHASE3_PLAN.md).
- A real CPU and GPU training run starts from a queued job, writes metrics, and can be stopped
  safely.
- Checkpoint restore reproduces the next-step loss within a stated tolerance.
- Interrupted jobs resume from a verified checkpoint without duplicate optimizer steps.
- Live monitor shows unavailable metrics as unavailable.
- Job control and status survive an API or worker restart without duplicate execution.

### Phase 4

- An agent started in a Colab notebook pairs with a one-time code, connects outbound, receives an
  authorized job, and streams metrics into Genesis.
- Expired, replayed, revoked, or wrong-scope agent tokens are rejected.
- Dropped connections move the environment to disconnected and allow checkpoint-based resume.
- The training engine runs unchanged through a second provider implementation.

### Phase 5

- Experiments compare runs side by side with provenance.
- Exports produce verified artifacts without modifying checkpoints.
- Additional providers implement the connector protocol without engine changes.
- Outnode AI integration uses documented API contracts and scoped tokens.

## Owner admin console and Production Readiness (v0.9.1)

- The private owner console lives at `/admin` (SPA route) and `/api/v1/admin/console/*` (API).
  It uses independent tables: `admin_accounts` (Argon2id password hash, Fernet-encrypted TOTP
  secret, hashed single-use recovery codes, persistent lockout counters), `admin_sessions`
  (separate `gcg_admin_session` cookie with SameSite=Strict, CSRF token, idle expiry) and
  `admin_security_events` (append-only administrative audit log). Migration:
  `0015_admin_console` (also adds `users.suspended_at` / `users.suspended_reason`).
- Authentication is backend-only: password + mandatory TOTP (replay-protected) or one recovery
  code. HTTPS is enforced for admin endpoints in production/secure-cookie mode. Sessions expire
  after inactivity and can be revoked. Suspended workspace users lose active sessions and cannot
  sign in.
- `readiness_service.py` computes Production Readiness checks (domain, HTTPS, live TLS/HTTPS
  probe, cookies, CORS, hosts, PostgreSQL, Alembic head, API, systemd services, workers, agents,
  SMTP, Google OAuth/Drive, backups, storage, permissions, environment, admin console, session
  security, rate limiting, file integrity, production config) and setup guides with exact
  commands.
- HTTPS in production: Caddy terminates TLS for `genesis-gcg.duckdns.org` and proxies to
  `127.0.0.1:8090`; uvicorn trusts proxy headers only from `127.0.0.1`.
