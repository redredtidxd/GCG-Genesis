# GCG Genesis Phase 3 Plan: Real Training Engine

**Status:** Version **v0.7.0**. Milestones 0 (training configuration contract), 1 (model
initialization), 2 (Tokenizer Manager), 3 (Dataset Pipeline), 4 (Training Engine), 5
(Checkpoint Manager), 6 (Worker System & Compute Orchestration), and 7 (uNexus Importer) are
implemented. PyTorch remains an optional worker-only dependency. Real tokenizers can be
trained, imported, versioned, inspected, exported, linked to model versions, and used for
actual dataset counts and batch tokenization. Dataset versions are streamed into versioned
training-ready sequence artifacts with deterministic splits/shuffling, cursor resume, leases,
and cancellation through `python -m app.worker`. M4 executes real PyTorch training with a
lease-based worker (`python -m app.worker.training_worker`) and Training Center UI; M5 persists
verified full and weights-only `.gckpt` checkpoints, enforces integrity and retention, resumes
compatible full checkpoints, loads weights only without claiming progress restoration, and
exposes owner-scoped checkpoint API/UI. GPU Watcher monitoring (protocol, notifications,
official Colab agent, UI) was implemented ahead of Phase 4 and remains monitoring-only.
M6 Worker System & Compute Orchestration (enrollment/auth, scheduler, fenced leases, resource
reservations, runtime limits, recovery, maintenance, experiments, independent evaluations,
persistent job events, WebSocket live monitor with REST fallback, and UI pages) is implemented.
M7 uNexus Importer (read-only source scan, architecture/tokenizer/dataset/weights/checkpoint
import into existing M1–M6 registries, historical runs, provenance, verification, `/imports` and
`/unexus`) is implemented in v0.7.0. Real ON-U-001 source artifacts are not present in this
environment; that real-source import remains pending. Remaining: M8 (training UI polish,
monitoring and real validation), not started.
**Date:** December 2026.
**Related documents:** [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md),
[README.md](../README.md).

## 1. Objective and boundaries

Phase 3 changes Genesis from a metadata platform into a system that develops real models. The
milestone is complete when a user can queue a real training job from a stored model version and
dataset split, watch real metrics, stop it safely, resume from a verified full checkpoint, and
inspect the results.

Phase 3 covers:

- Model initialization from the stored `ModelConfig`.
- Tokenizer training, import, storage, and association with models and datasets.
- A dataset pipeline that tokenizes stored records and produces reproducible batches.
- Pretraining, continued pretraining, supervised fine-tuning, and experimental training.
- A checkpoint system with weights, optimizer, scheduler, RNG, and trainer state.
- Real evaluation: training loss, validation loss, perplexity where applicable, tokens processed,
  throughput, and evaluation history.
- A separate worker process with job leases, heartbeats, safe stop, and recovery.
- Read-only import and validation of the existing uNexus v0.1 (ON-U-001) project.

Phase 3 does not cover:

- Remote job execution on Google Colab or other external compute. A local CPU/GPU worker on the
  same host is the first target. Monitoring of explicitly authorized sessions through GPU Watcher
  is implemented, but remote job execution belongs to the Phase 4 GCG Compute Connector.
- Experiment comparison views, advanced benchmarking, billing, or multi-user permissions.
- Editing the uNexus original artifacts. The import never modifies source files.

## 2. What Phase 2 provides

| Existing piece | Relevant detail for Phase 3 | Gap |
| --- | --- | --- |
| Model Registry | `model_versions.config` is a strict, immutable `ModelConfig`; only `decoder_only_transformer` is accepted | No tensors or weight initialization |
| Parameter estimate | `app/services/model_params.py` counts embeddings, positions, GQA attention, SwiGLU/GELU, RMSNorm/LayerNorm, and untied heads directly from config | No PyTorch module to compare against |
| Dataset Manager | Source files are stored unchanged by SHA-256; parsed records live in `dataset_records`; splits use `sha256-bucket-v1` with a saved manifest; duplicates are excluded from splits; M2 adds real per-tokenizer counts in `dataset_tokenizations` without changing versions | No tokenized batches, packing, sequence cursor, or training data loader (M3) |
| Artifact Storage | Content-addressed files under `sha256/<prefix>/<hash>`, owner-deduplicated, cleanup when unreferenced | File-only; tokens and checkpoint bundles are not stored yet |
| Job System | `jobs` table with `queued`, `running`, `completed`, `failed`, `cancelled`, params, result, and error fields | Imports run inline; M2 tokenizer training/counting run as FastAPI background tasks; no lease, heartbeat, durable worker, or job events |
| Audit Log | Append-only owner-scoped events for resource actions; M2 records tokenizer training/import/export/deletion, dataset tokenization, and model tokenizer links | Training, checkpoint, and job control actions are not recorded yet |
| Resource Manager | Artifact storage cap and upload, record, and character limits | No checkpoint storage quota or GPU limits |
| Frontend | GPU Watcher, Notifications, and Overview compute views are implemented; Training Center, Checkpoints, and Experiments remain explanatory planned pages; Recharts is not installed | No training job, checkpoint, or live monitor UI |
| Runtime | FastAPI + SQLAlchemy on SQLite or PostgreSQL; backup CLI for database and artifacts | SQLite serializes writers; the worker needs PostgreSQL for concurrent production use |

Phase 2 verification before this change: 55 backend tests (53 passed on SQLite, 2 PostgreSQL tests
skipped without a server), separate PostgreSQL 16 verification, and no schema drift. Phase 2.5
added 4 tutorial tests and 5 engine-config tests. Phase 3 M1 and GPU Watcher add dedicated model
initialization and compute watcher suites; see README.md for current test instructions. The
PostgreSQL tests were not re-run for the new Phase 2.5 or Phase 3 tables; those were verified on
SQLite with Alembic upgrade and drift checks.

## 3. Proposed architecture

### 3.1 Process and package boundaries

```text
┌────────────────────┐        ┌────────────────────┐        ┌────────────────────┐
│ Browser (React)    │  HTTP  │ Genesis API        │  SQL   │ Database           │
│ Training Center    ├───────►│ FastAPI routes     ├───────►│ jobs, runs,        │
│ Checkpoints        │  /api  │ validation, auth,  │        │ metrics, events,   │
│ Live monitor       │        │ CSRF, permissions  │        │ checkpoints,       │
└────────────────────┘        └──────────┬─────────┘        │ experiments        │
                                         │ artifacts       └─────────┬──────────┘
                                         ▼                           │ leases
                              ┌────────────────────┐                 │
                              │ Artifact Store     │        ┌────────▼───────────┐
                              │ sha256 files and   │        │ Worker process     │
                              │ checkpoint bundles │◄───────┤ lease, heartbeat,  │
                              └────────────────────┘        │ stop flags, events │
                                         ▲                  └────────┬───────────┘
                                         │ checkpoints               │ calls
                              ┌──────────┴─────────┐                 │
                              │ app/engine/        │◄────────────────┘
                              │ pure PyTorch code  │
                              │ model, tokenizer,  │
                              │ data, train, eval, │
                              │ checkpoint         │
                              └────────────────────┘
```

Boundaries:

- **API process:** never imports PyTorch and never trains. It validates requests, writes a
  `queued` job, and returns `202`. It reads job state, metrics, events, and checkpoints from the
  database.
- **Worker process (`python -m app.worker`):** the only process that runs the engine. It leases
  one job at a time with an atomic compare-and-set, writes heartbeats, and records real events.
- **Engine (`app/engine`):** pure training code. It receives plain configuration models, dataset
  records, tokenizer artifacts, and callbacks for metrics/events. It has no HTTP, session, or
  permission logic.
- **Artifact store:** unchanged content-addressed file store plus a checkpoint bundle layout
  (`checkpoints/<manifest_sha256>/...`) so large state is never stored in the database.

### 3.2 Proposed engine module map

| Module | Responsibility | Milestone |
| --- | --- | --- |
| `app/engine/config.py` | Strict `TrainingConfig`, model compatibility rules, config hash | **Implemented (M0)** |
| `app/engine/registry.py`, `app/engine/architectures/decoder_transformer.py`, `app/engine/initialization.py`, `app/engine/presets.py`, `app/engine/init_cli.py` | Architecture registry and families, decoder-only Transformer builder, deterministic initialization, provenance, CLI | **Implemented (M1)** |
| `app/engine/tokenizers/` | Adapter registry, BPE/WordPiece/Unigram training, import validation, inspection, encode/decode, artifact serialization helpers | **Implemented (M2)** |
| `app/engine/data/` | Record reader, validation/normalization, duplicate policy, deterministic splits/shuffling, packing, sequence preparation, data cursor | **Implemented (M3)** |
| `app/engine/train/` | Step loop, gradient accumulation, clipping, optimizer, scheduler, AMP where supported, stop/resume hooks | M4 |
| `app/engine/evaluate/` | Validation loss, perplexity per token, token and throughput accounting, evaluation history records | M4 |
| `app/engine/checkpoint/` | Atomic bundle write/read, manifest and file hashes, config hash check, optimizer/scheduler/RNG/trainer state, resume | M5 |
| `app/engine/telemetry/` | Structured metric and event payloads; no invented values | M5 |
| `app/worker/` | Lease loop, heartbeat, cooperative stop, cancellation, timeout, crash recovery, resume | **Lease/cancel/recovery foundation implemented for dataset pipeline (M3)**; training worker in M6 |

### 3.3 Data model additions (planned)

Existing tables stay. The `tokenizers` and `dataset_tokenizations` rows below were implemented
with richer fields in migration `0006_tokenizer_manager` (unique identifier/version, statuses,
checksums, run numbers, timestamps, and error fields). The remaining tables are planned.

| Table | Key fields | Notes |
| --- | --- | --- |
| `tokenizers` | **Implemented (0006):** id, owner_id, project_id, name, identifier, version, algorithm, requested/actual vocab, special tokens, normalization/pre-tokenization/decoder JSON, training config, source, provenance, artifact FK/checksum/size, status, error fields, timestamps | Artifact is the serialized tokenizer.json; hash verified before export/inspection |
| `dataset_tokenizations` | **Implemented (0006):** id, owner_id, dataset_version_id FK, tokenizer_id FK, run_number, token_count, document_count, failed_document_count, status, processing_config JSON, result_metadata JSON, error fields, timestamps | Keeps `dataset_versions` immutable; the same version gets separate counts per tokenizer; duplicate pairs need explicit forced rerun |
| `experiments` | id, owner_id, project_id, name, notes, source (`genesis` or imported), created_at | Reuse the Phase 2 design |
| `training_runs` | id, owner_id, project_id, job_id unique FK, experiment_id FK, model_version_id FK, dataset_version_id FK, tokenizer_id FK, training_config JSON, config_hash, current_step, max_steps, status, resume_from_checkpoint_id, lease_owner, lease_expires_at, heartbeat_at, error_code, error_message, started_at, finished_at | Detailed run state; richer than `jobs.state` |
| `job_events` | id, job_id FK, seq, type, payload JSON, created_at; unique `(job_id, seq)` | Replay source for the live monitor and reconnect |
| `metrics` | id, job_id FK, step, kind (`train`, `validation`, `system`), payload JSON, config_hash, created_at | Only values actually measured by the worker |
| `checkpoints` | id, owner_id, project_id, job_id nullable, label (`latest`, `best`, `imported`), step, manifest_sha256, size_bytes, has_optimizer, has_scheduler, has_rng, has_trainer_state, best_metric JSON, config_hash, source, created_at | `latest` and `best` are rows pointing to stored bundles, not copies |
| `evaluation_runs` | id, job_id FK, dataset_version_id FK, tokenizer_id FK, split, evaluation_config JSON, metrics JSON, created_at | Reproducible evaluation context |

`jobs.state` gained `interrupted` in migration `0007_dataset_pipeline`, so dataset pipeline and
future training workers share one honest state vocabulary. `dataset_pipeline_runs` (M3) stores
run status, config hash, processing snapshot, cursor/packing state, counters, artifact metadata,
lease owner/expiry, heartbeat, attempts/resumes, cancellation flags, and error fields.

Checkpoint bundle layout (one directory per checkpoint, immutable):

```text
checkpoints/<manifest_sha256>/checkpoint-0002000/
  manifest.json          format_version, job_id, step, config_hash, created_at, files[{name, sha256, size_bytes}]
  model.safetensors      weights
  optimizer.pt           optimizer state
  scheduler.pt           scheduler state
  rng_state.json / .pt   Python, NumPy, CPU, and CUDA RNG states
  trainer_state.json     step, tokens_seen, best_metric, data_cursor, precision
```

## 4. Milestones

Each milestone is independently testable and leaves the platform usable.

### M0 — Training configuration contract (done in this change)

- `app/engine/config.py`: strict `TrainingConfig` (extra fields rejected), bounds and schedule
  rules, `effective_batch_size`, `tokens_per_step`, model compatibility check, stable
  `config_hash`.
- No API endpoint, UI, PyTorch import, or database change. Nothing can execute training.
- Tests: `backend/tests/test_engine_config.py` (uNexus batch math 49,152 tokens per step, strict
  validation, cross-field rules, context-length compatibility, hash stability and sensitivity).

### M1 — Model initialization and compatibility (done in this change)

Depends on: M0. PyTorch is in the optional `worker` extra only; the API imports without torch or
CUDA.

Implemented:

- `app/engine/registry.py`: `ArchitectureRegistry`, `ArchitectureSpec`, families `U`, `D`, `N`,
  and `custom`; lazy builder lookup; `decoder_only_transformer` registered for every family.
- `app/engine/architectures/decoder_transformer.py`: embeddings, RoPE or learned positions,
  RMSNorm/LayerNorm, causal GQA attention, SwiGLU/GELU feed-forward, optional bias, tied/untied
  head, real `parameter_breakdown()`, input/sequence validation, causal forward.
- `app/engine/initialization.py`: validated seed/device/dtype, RNG fork and manual seed, real
  parameter counting, exact comparison with `model_params.py`, and provenance recording
  (`weights_persisted=false`).
- `app/engine/presets.py` and `app/engine/init_cli.py`: uNexus v0.1 equivalent preset (synthetic;
  original files absent) and CLI for creating provenance rows from a preset or version id.
- `model_initializations` table (migration 0004), service, schemas, and a GET-only ownership-scoped
  API route for initialization provenance.

Verified for the uNexus-equivalent configuration: 33,890,816 parameters, matching the Model
Studio estimate exactly (embedding 8,192,000; attention 8,388,608; feed-forward 17,301,504; norm
8,704; output head 0). Tests cover valid/invalid configs and variants, deterministic seeds,
forward shape and causality, actual vs estimate equality, provenance, API behavior, CLI preset,
and no-torch API import isolation.

Remaining for later milestones: checkpoint-safe weight storage, tokenizer linkage, dataset
pipeline, optimizer, and training loop. No training is started by M1.

### M2 — Tokenizer management (done in this change)

Depends on: M1 (vocabulary size must fit the model).

Implemented:

- Migration `0006_tokenizer_manager`: `tokenizers`, `dataset_tokenizations`, artifact kind
  `tokenizer`, and `model_versions.tokenizer_id` FK/index.
- `app/engine/tokenizers/`: lazy Hugging Face adapter registry for BPE, WordPiece, and Unigram;
  real training, import validation, inspection, and document encoding; `tokenizers>=0.20,<1.0`.
- Immutable tokenizer versions with unique identifier + version per project, version history,
  requested vs actual vocabulary, special tokens, component summaries, provenance, artifact
  checksum, and source (`trained` or `imported`). Imported bytes are preserved unchanged.
- Real training queued from a dataset version (vocabulary, minimum frequency, special tokens,
  normalizer, pre-tokenizer, decoder, corpus, language metadata); configuration is never changed
  silently. Real background token counting of stored records without modifying dataset versions.
- Dedicated uNexus v0.1 compatibility path: read-only inspection of an authorized configurable
  source, unavailable/unverified by default because originals are absent, no fabrication from
  vocabulary size.
- Model Studio link with algorithm/vocabulary compatibility validation and explicit confirmation
  before replacing or unlinking; Dataset Manager panel with tokenizer selection, status, actual
  counts, and comparison across tokenizers. No M3 batching.
- UI: Tokenizers list/detail, training/import/uNexus modals, text inspector, export, delete
  confirmation, version history, associations; ownership-scoped APIs, upload limits, path
  safety, audit actions, and explicit artifact deletion confirmation.
- Tests: `backend/tests/test_tokenizers.py` covers BPE/WordPiece/Unigram training, special
  tokens, encode/decode, import/export and checksums, corrupted/invalid artifacts, path
  sanitization, uNexus states, actual token counts, multiple tokenizers, duplicate prevention
  and forced reruns, model link compatibility/confirmation, deletion in-use/cleanup, and
  ownership isolation.

Remaining after M2: training integration and execution in M4+.

### M3 — Dataset pipeline (done in this change)

Depends on: M2.

Implemented:

- Migration `0007_dataset_pipeline`: `dataset_pipeline_runs` table with status checks, unique
  run number per version, partial unique active configuration index, artifact FK, job FK, lease
  fields, cursor/counters/JSON snapshots, artifact kind `dataset_pipeline`, and `jobs.state`
  value `interrupted`.
- `app/engine/data/pipeline.py`: document normalization, invalid/empty handling, deterministic
  `sha256-bucket-v1` split assignment, seeded affine-permutation shuffle, truncation/skip/fail
  policies, padding and attention masks, BOS/EOS/pad policies, greedy packing with serializable
  pending state, document boundaries, and split separation. `TokenizerAdapter.open_batch_encoder`
  lets the worker load the verified tokenizer artifact once and encode real batches.
- `app/worker/pipeline_worker.py` and `python -m app.worker`: atomic lease claim, heartbeat and
  ownership guard each batch, persisted cursor/data offset, replay-safe batch writes,
  cancellation at batch boundaries, expired-lease reconciliation to `interrupted` (or `cancelled`),
  resume, and recovery by the standalone worker. Optional inline execution is controlled by
  `GENESIS_PIPELINE_INLINE_EXECUTION`.
- Versioned streaming JSONL artifacts (`genesis.dataset.v1.jsonl`) with dataset version/source
  hash, tokenizer version/hash, configuration snapshot/hash, split stats, sequence length,
  sequence count, actual and padded token totals, document counts, artifact SHA-256/size/format,
  and timestamps. Artifacts are content-addressed and never overwritten.
- API routes under `/datasets/{dataset_id}/versions/{version_id}/pipeline-runs` (list, create,
  detail, cancel, resume, paginated/filterable sequence inspection with SHA-256 verification),
  plus Dataset Manager UI for configuration, history, progress, split statistics, artifact
  inspection, sequence inspection, cancel, and resume.
- Tests: `backend/tests/test_dataset_pipeline.py` covers normalization/splits/shuffle/sequences,
  real token IDs, deterministic reproducible artifacts, duplicate policies, original dataset
  immutability, packing/padding/masks/boundaries, empty/invalid/truncation policies, lease
  recovery, single-claim duplicate prevention, cancel/resume without repeats or skips, packing
  state across resume, ownership isolation, CSRF/auth, archived datasets, path traversal,
  checksum corruption, deletion cleanup, and tokenizer in-use protection.

Exit criteria met: identical version/tokenizer/config produce identical artifact bytes; split
membership is deterministic and never mixes inside a packed sequence; sequences respect length,
masks, padding, and special-token policies; resume continues from the saved cursor without
repeating or skipping documents; stored token totals come from actual token IDs.

### M4 — Training Engine (done in v0.4.0)

Depends on: M1, M2, M3.

Implemented:

- **Modular worker-side engine** (`app/engine/training/`): `TrainingEngine`, `TrainerRegistry`,
  `TrainingConfig` (extended M0 config), `TrainingContext`, `ModelAdapter`, `DatasetAdapter`,
  `OptimizerRegistry`, `SchedulerRegistry`, `PrecisionManager`, `MetricsTracker`,
  `TrainingValidator`, `DeviceManager`, checkpoint contract types, and hardware detection. PyTorch
  is imported only inside worker/engine execution; `app.main` startup does not import `torch`.
- **Real execution**: M1 model initialization with seeded reproducibility, verified M3 JSONL
  artifact loading, input IDs and attention masks, forward pass, token-weighted cross-entropy,
  backward pass, gradient accumulation normalized by real target tokens across the window,
  global-norm clipping, AdamW, warmup plus cosine/linear/constant LR schedules, training and
  validation loops, step/epoch tracking, token/throughput/loss metrics, and cooperative
  termination at step or microbatch boundaries. Validation runs under `torch.no_grad()` with
  the model in eval mode and restores training mode without weight updates.
- **Strategies**: registered `causal_lm` (training type `pretraining`; labels shifted by one,
  padding and attention-mask-zero positions ignored) and `sft` (training type
  `supervised_fine_tuning`; aligned `labels` with `-100` ignored or explicit `prompt_length`;
  completion-only mode requires labels or prompt_length and never silently trains prompt tokens;
  plain M3 artifacts without labels fail with `training_sft_labels_missing`). The registry accepts
  future strategy adapters without rewriting the engine.
- **Devices and precision**: CPU, CUDA, and `auto` selection; FP32, BF16 autocast, and FP16
  autocast with CUDA `GradScaler` on FP32 master weights. Preflight checks CUDA availability,
  precision support, and estimated VRAM. Failures are explicit (`training_cuda_unavailable`,
  `training_device_unavailable`, `training_device_init_failed`, `training_insufficient_vram`,
  `training_precision_unsupported`, `training_out_of_memory`). There is no silent device switch;
  explicit `allow_cpu_fallback` records `cpu_fallback_used` and `fallback_reason`. The worker
  reports `assigned_device` at preflight and sets `device_used` / `precision_used` only after the
  training loop starts. The Training Center UI separates hardware detected, available, assigned,
  and actually used.
- **Lifecycle, persistence, and worker**: migration `0008_training_engine` adds `training_jobs`,
  `training_metrics`, expands `jobs.state` for the training lifecycle, and adds a partial unique
  index preventing duplicate active jobs for the same model version, pipeline run, strategy, and
  config hash. Each job mirrors a `jobs` row (`kind="training.run"`). Jobs are created `queued`
  with `dispatch_requested=false`; `POST /training/jobs/{id}/start` explicitly dispatches.
  `app/worker/training_worker.py` claims queued dispatched jobs with an atomic conditional
  update, holds a persistent lease with heartbeat renewal, updates state under ownership guards,
  reconciles stale leases to `interrupted` (or `cancelled` with a cancel request), and finalizes
  cancellation at the next safe step. The same code runs inline through FastAPI background tasks
  by default (`GENESIS_TRAINING_INLINE_EXECUTION=true`) or standalone with
  `python -m app.worker.training_worker` after setting it to `false`.
- **Checkpoint interface**: `genesis.training_state.v1` serializes step, epoch, tokens,
  model/optimizer/scheduler/scaler state, RNG state, progress, and metadata to a handler
  interface. M4 originally used a non-durable in-memory handler; M5 implements the durable
  handler, verification, storage, and recovery on the same contract without rewriting the
  training engine. Model and dataset artifacts are never overwritten.
- **API and UI**: owner-scoped `/api/v1/training/capabilities`, `/training/jobs` (list, create),
  job detail, `/start`, `/cancel`, `/metrics`, `/config`, and `/errors`. Mutations require CSRF;
  Pydantic rejects unknown fields; references to model versions, pipeline artifacts, and tokenizer
  versions are validated before queueing; audit events record queue, start/dispatch, cancel,
  completion, failure, interrupt, and cancellation. The Training Center provides real job list,
  progress, step/epoch, loss chart, metric history, configuration snapshot, errors, hardware
  reality cards, start/cancel controls, and a New Training Job form. No path, metric, or GPU
  usage is fabricated.
- **Tests**: `backend/tests/test_training_engine.py` and `backend/tests/test_training_api.py`
  cover real forward/backward and optimizer steps, exact loss masking, accumulation equivalence,
  clipping, scheduler factors, seeded reproducibility, validation isolation, dataset adapter checks,
  hardware/precision/device selection and validation, real end-to-end CPU API + inline-worker
  training on a tiny model and artifact, duplicate prevention, ownership/CSRF/path rejection,
  worker claim exclusivity, cancellation, stale lease reconciliation, CUDA unavailable failure,
  visible CPU fallback, corrupted artifact failure, and cleanup. The CUDA smoke test is skipped
  when no GPU is available; CPU training was genuinely executed.

Exit criteria met: real PyTorch training steps execute on CPU with real metrics; causal LM and
SFT masking are enforced; invalid configs and incompatible references fail before execution;
owner isolation and CSRF hold; queued jobs never run without an explicit start; job state and
metrics persist; M4 alone does not claim checkpoint durability or resume (added by M5).

Note: M4 delivered the training API, worker lease/lifecycle, and Training Center UI ahead of the
original M6 outline. The remaining M6 items (experiments, evaluation runs, job events, WebSocket
monitor, and full orchestration) were completed by M6 in v0.6.0.

### M5 — Checkpoint system and recovery (done in v0.5.0)

Depends on: M4.

Implemented:

- **Modular manager** (`app/engine/checkpointing/`): `CheckpointManager`,
  `CheckpointSerializer`, `CheckpointManifest`, `CheckpointValidator`, `CheckpointStorage`,
  `CheckpointRegistry`, `RetentionManager`, `ResumeManager`, and `DurableCheckpointHandler`
  integrated through the existing M4 checkpoint handler interface.
- **Durable format**: one `.gckpt` ZIP archive per checkpoint, stored via the content-addressed
  Artifact Store (kind `checkpoint`), format `genesis.checkpoint.v1`, contract
  `genesis.training_state.v1`. Members: `manifest.json`, `model.safetensors`, `state.json`, and
  full-only `state_tensors.safetensors`. No pickle. Full state includes model weights, optimizer,
  scheduler, gradient scaler, step/epoch, accumulation position, dataset cursor/ordering, Python,
  NumPy, PyTorch CPU RNG, CUDA RNG when applicable, training/model snapshots, dataset/pipeline/
  tokenizer references, strategy, precision/device metadata, and metrics.
- **Atomic safe writes**: staging under `ARTIFACT_ROOT/staging/checkpoints/<uuid>/`, member and
  archive SHA-256/size generation, serialized bundle validation, manifest write, then atomic
  finalization into Artifact Storage and the database. Existing checkpoint IDs are rejected;
  failed writes preserve prior valid checkpoints and incomplete staging is never listed.
- **Types**: full resumable, weights-only, best-validation, latest, and manually requested
  checkpoints (type/trigger). Weights-only files never claim optimizer, scheduler, RNG, cursor,
  accumulation, or progress restoration.
- **Integrity and security**: SHA-256 verification, manifest/schema checks, file-size and
  missing-member checks, ZIP CRC/corruption checks, member allow-list, traversal/duplicate/limit
  rejection, owner/model/job isolation, CSRF on mutations, explicit delete confirmation, audit
  events, and no code execution from checkpoint contents.
- **Retention and reporting**: keep-latest, keep-best, keep-manual, pin, in-use resume protection,
  and only-valid-resumable protection. Pinned/in-use checkpoints cannot be deleted; automatic
  cleanup is audited and unreferenced artifacts are removed. Storage usage is reported through
  `GET /api/v1/training/checkpoints/storage`.
- **Resume and compatibility**: full resume creates a new queued job only for a verified full
  checkpoint from a terminal source job with matching architecture, model config, dataset
  pipeline artifact, tokenizer version, strategy, optimizer/scheduler, precision, device,
  configuration hash, and remaining steps. Blockers are explicit. Weights-only loading creates a
  step-0 queued job and reports that it does not restore progress.
- **API and UI**: authenticated owner-scoped list/detail/verify/pin/delete/resume/storage/manual
  request endpoints under `/api/v1/training`; Training Center checkpoint panel with history,
  latest/best/pinned/in-use/type badges, step/epoch/tokens/losses/timestamps/sizes/integrity/
  blockers, manifest details, storage, and verify/pin/unpin/resume/load-weights/delete-confirm/
  manual controls.
- **Migration**: `0009_checkpoint_manager` adds `checkpoints` and training-job resume/manual
  columns and indexes.
- **Verification in this build**: `tests/test_checkpointing.py` (6 passed) and
  `tests/test_checkpoint_api.py` (7 passed, 1 conditional CUDA test skipped) cover serializer
  round-trip without
  pickle, optimizer/scheduler/scaler/RNG/dataset cursor restoration, exact mid-epoch resume
  equivalence, exact CPU end-to-end stop/restore/continue, no repeated/skipped sequences, atomic
  and interrupted writes, corrupted/missing files, checksum mismatch, weights-only loading,
  incompatible architecture/tokenizer, retention, pinned/in-use/manual protection, owner
  isolation, path traversal, concurrent creation, stale lease recovery, and audit. Browser
  verification exercised job creation, real worker execution, cancellation at a safe boundary,
  checkpoint list/detail/verify/pin/unpin/resume/weights-only/delete confirmation, in-use
  protection, and storage reporting on CPU. CUDA checkpoint restore was compiled as a conditional
  test but skipped because the host had `torch 2.16.0+cpu`; PostgreSQL tests were prepared,
  including the M5 constraints/lifecycle/resume test, but skipped because no PostgreSQL server or
  binaries were available.

Exit criteria met on CPU: verified full checkpoint save/restore preserves optimizer, scheduler,
scaler, RNG, dataset cursor, and exact step continuity; tampered/missing files are rejected;
overwrite attempts are refused; weights-only cannot resume; failed/interrupted writes are hidden
and do not corrupt prior checkpoints; retention protects required state. CUDA and PostgreSQL
verification remain pending on an environment that provides PyTorch CUDA and PostgreSQL.

### M6 — Worker System & Compute Orchestration (done in v0.6.0)

Depends on: M4, M5.

Already delivered ahead of the original outline: M4 provides the persistent training job API,
worker leases/heartbeats, atomic claiming, stale-lease recovery, safe cancellation, mirrored
`jobs` rows, and Training Center UI. M5 provides durable checkpoints, verification, retention,
resume, weights-only loading, and checkpoint API/UI. Migration `0008_training_engine` and
`0009_checkpoint_manager` already cover training jobs, metrics, and checkpoints.

Delivered in v0.6.0:

- Migration `0010_worker_orchestration`: workers, worker tokens/events, resource reservations,
  job events, experiments, evaluation runs, and training job orchestration columns/indexes.
- WorkerManager/Registry/Executor/Scheduler/Heartbeat/LeaseManager/Capabilities/ResourceMonitor/
  RecoveryManager/EventManager/PolicyManager in `backend/app/worker/` plus `python -m app.worker.worker`.
- One-time hashed enrollment tokens, hashed bearer worker tokens (rotation/revocation/expiry),
  owner scoping, rate limits, audit and worker event history, capability validation, and real
  heartbeat utilization (unavailable measurements stay null).
- Deterministic scheduler with reasons, priority/fairness limits, compatibility and capacity
  checks, conditional assignment + worker lock for concurrent passes, reservations (CPU/RAM/GPU/
  VRAM) with release/expiry, atomic fenced claiming, lease expiry, and stale-worker write guards.
- Runtime limit enforcement at safe boundaries with final durable checkpoint and stop reason;
  supervised worker grace termination; maintenance enable/disable/drain/revoke/remove.
- Auto-recovery only from verified full resumable checkpoints via M5; weights-only/unverified
  checkpoints are refused.
- Experiments with run association/comparison/detach-on-delete; independent evaluation runs using
  real CPU FP32 forward passes over M3 artifacts and optional M5 weights; metrics and comparisons.
- Persistent owner-scoped `job_events` with cursor pagination and WebSocket `/api/v1/ws/events`
  (auth, owner filters, cursor replay, reconnect/resume, heartbeat, rate limit, cleanup); REST is
  the persistent source of truth and fallback.
- Frontend Workers, Scheduler, Experiments, Evaluations pages and live Training Center panel;
  v0.6.0 labels.
- Tests: M6 worker/security/scheduler/runtime/recovery/concurrency/E2E, experiments/evaluations,
  events/WebSocket, prepared PostgreSQL M6 test; M1-M5 regressions pass. CPU E2E verified; CUDA
  and PostgreSQL remain pending on an environment that provides them.

Exit tests met for M6: experiment/evaluation CRUD with owner isolation and CSRF;
job events paginated and owner-scoped; runtime limit stops a job safely with a durable checkpoint
when possible; WebSocket/cursor replay does not miss or duplicate events; two workers cannot
lease the same job; expired lease becomes interrupted and can be resumed; stop/resume return
`409` for unsupported states; other owners get `404`.

### M7 — uNexus v0.1 (ON-U-001) import (done in v0.7.0)

Delivered in v0.7.0:

- **Provider-generic importer**: `backend/app/importer/` (scan/inventory, architecture,
  tokenizer metadata inspection, streaming dataset parsing/compatibility, safetensors and
  PyTorch structural inspection, checkpoint descriptors/state encoder, preview). Provider
  `unexus` selects the documented ON-U-001 profile (8 layers, hidden 512, 8 heads, FF 1408,
  SwiGLU, RoPE, RMSNorm, context 2048, vocabulary 16,000, tied embeddings, no bias, 33,890,816
  parameters); it is a reference only and never replaces source values.
- **Read-only source scanning**: configurable `GENESIS_UNEXUS_SOURCE_DIR` directory or ZIP, or
  owner-supplied authorized `source_path`; bounded by file/total/count/archive/ratio limits;
  symlink/traversal/absolute/encrypted/duplicate/oversized archive rejection; SHA-256 inventory;
  source-change detection before import and during verification.
- **Existing registries**: architecture configs become M1 ModelConfig/Model Studio versions
  with original config artifact and field provenance; tokenizer files are verified by real encode/
  decode through the M2 adapter and registered immutably; dataset files stream into M3 versions/
  records with original bytes preserved, checksum, real token counts with a verified tokenizer,
  kept/counted duplicates, malformed/empty counts, source splits preserved, and explicit
  compatibility; safetensors validate tensor names/shapes against the architecture before being
  registered as artifacts. No parallel registry was added.
- **Safe checkpoint handling**: no pickle deserialization or code execution. Legacy pickle is
  rejected; genuine PyTorch ZIP archives are structurally inspected (`pickletools` allow-list)
  and reported inspection-only. Safe JSON descriptors + safetensors weights + typed state JSON
  + optional state-tensors safetensors convert into native M5 `.gckpt` bundles, validated with
  the M5 validator before verification. Full resumability requires complete safe optimizer/
  scheduler/scaler/RNG/dataset-cursor/gradient-accumulation state; missing state becomes an
  explicit non-resumable `weights_only_fallback`. Existing checkpoints are never overwritten and
  missing state/progress is never invented.
- **Historical training runs**: source JSON/JSONL history is preserved as source-reported
  metrics with original timestamps; imported jobs are marked `imported_historical=true`,
  `genesis_executed=false`, `execution_origin=imported_historical`, `metrics_origin=source_reported`
  and shown distinctly in Training Center. Only a verified full resumable checkpoint can create
  a controlled new Genesis job (`POST /imports/{id}/resume`); weights-only returns `409`.
- **Provenance, verification and UI**: `source_imports` and `imported_resources` (migration
  `0011_source_imports`) retain original project identifier, source directory id, relative path,
  original SHA-256, importer version, resource id, verification status and warnings. Staged
  `/imports` Import Manager (nine steps, explicit confirmation, partial imports, failed-item
  reporting, artifact verification, provenance, controlled resume) and `/unexus` project view
  (model identity, architecture, parameters, tokenizer, datasets, weights, checkpoints, training
  history, validation metrics, provenance, verification, warnings, limitations) link to existing
  Genesis pages. Owner isolation, CSRF, audit events and artifact cleanup on failed savepoints
  are covered by tests.
- **Tests**: `backend/tests/test_m7_imports.py` (18 tests) covers source discovery/missing source,
  inventory/checksums/source-change, path traversal/symlink/archive rejection, documented profile
  parameter count, mismatch/missing fields, tokenizer import/encode-decode/malformed/missing,
  datasets (checksum, duplicates, splits, compatibility, large streaming), safetensors and tensor
  shape validation/missing weights, unsafe PyTorch rejection and safe structural inspection,
  weights-only fallback, historical timestamps/missing metrics, provenance and owner isolation,
  failed-savepoint artifact cleanup, artifact tamper verification, archive source scan, and a
  genuine fixture E2E (`ON-U-FIXTURE-001`) with full checkpoint conversion, Model Studio model,
  historical job metrics, resume job creation, and originals unchanged. `test_backup.py` was
  re-run in the full M1–M7 regression suite.
- **Remaining**: real uNexus v0.1 (ON-U-001) files are absent in this environment and
  `GENESIS_UNEXUS_SOURCE_DIR` is unset, so the real-source import remains pending. The fixture
  E2E uses genuine small serialized artifacts and never claims ON-U-001 was imported. Parquet
  requires optional `pyarrow` (absent); CUDA and PostgreSQL verification remain pending on an
  environment that provides them. M8 has not been started.

### M8 — Training UI, monitoring, and real validation

Depends on: M6, M7 (for the uNexus demonstration).

- Training Center: run setup form with validation rules from M0, list/detail pages with real
  state, safe stop, and resume controls enabled only when supported.
- Checkpoints page: list latest, best, and imported checkpoints; show which state components are
  present; verify; start a resume. No delete without explicit confirmation.
- Live monitor with Recharts: points only from worker events, gaps stay gaps, unavailable metrics
  shown as `Unavailable`.
- Experiments: basic run history lists; comparison stays Phase 5.
- Tutorial: change the Phase 3 lessons from Planned to Available only when their features are
  implemented, and update the backend lesson allowlist in the same change.
- Validate a real short pretraining run and a real fine-tuning run on a local CPU or GPU. Report
  observed results only.

## 5. Dependency order

```text
M0 (done) ─► M1 (done) ─► M2 (done) ─► M3 (done) ─► M4 (done) ─► M5 (done) ─► M6 (done) ─► M7 (done) ─► M8 (next, not started)
```

M0 through M7 are complete. M7 can perform the real ON-U-001 commit step only when authorized
original uNexus files are supplied; the fixture E2E proves the pipeline with genuine artifacts
without claiming real ON-U-001 import. M8 remains pending and has not been started.
Phase 4 job execution starts after M6; it reuses M4–M6 contracts unchanged. GPU Watcher monitoring
is already implemented and does not execute jobs.

## 6. Security and operations for Phase 3

- The API never executes engine code in a request. Training runs only in the worker.
- Worker writes are owner-scoped through the job's `training_runs` row; the worker takes an owner
  from the job record and never from browser input.
- Configuration and model data are immutable inputs. The worker reads stored rows and artifacts;
  it does not change `model_versions`, `dataset_versions`, or split manifests.
- Checkpoint files are derived paths from hashes, never from user file names. Manifests and
  hashes are verified before load.
- Metrics, logs, and event payloads are data. They are length-limited, stored as JSON, and
  rendered as text.
- Checkpoint and tokenizer storage count against the shared artifact limit; tokenizer artifacts
  have a per-file 10 MB default limit (`GENESIS_MAX_TOKENIZER_FILE_BYTES`) and `tokenizers`
  artifacts are stored through Artifact Storage. The default 500 MB artifact limit is too small
  for real checkpoints; the operator must set a separate checkpoint root or a larger limit before
  M5 is enabled.
- Training actions extend the audit log: run created, run stopped, run resumed, checkpoint
  imported, checkpoint removed.
- Backups must include checkpoints and tokenizer artifacts; the existing backup CLI already
  copies the artifact root recursively, so the new bundles are covered when they live there.
- Job leases, heartbeats, and timeouts are enforced in the database, not in process memory.

## 7. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Long training blocks or crashes the API | Separate worker; API stays request-scoped |
| SQLite concurrent writer failure with a worker | Single worker in development; recommend PostgreSQL for production Phase 3 |
| GPU out of memory | Capability-aware validation, clear error codes, resume from checkpoint |
| Disk exhaustion from checkpoints | Dedicated checkpoint quota, retention rule, cleanup events, preflight check |
| Corrupt or partial checkpoint | Atomic write, manifest with SHA-256, verification before resume |
| Nondeterminism on GPUs | Fixed seeds, documented tolerances, CPU determinism tests, no promise of bit-identical GPU results |
| Fake or missing metrics | Only worker-measured rows; `Unavailable` otherwise; tests check metric integrity |
| Original uNexus files damaged | Read-only inspect first, copy into artifact store, verify original hashes after import |
| PyTorch dependency weight and CVEs | Isolate to worker install, pin versions, scan dependencies, document CPU/CUDA choices |

## 8. Decisions requiring owner approval

1. **PyTorch packaging.** Add PyTorch, `tokenizers` (HuggingFace), and `safetensors` as a
   separate backend extra used by the worker, or a dedicated worker environment? Recommended:
   separate extra (`.[engine]`) with CPU wheels by default and CUDA wheels installed explicitly on
   GPU hosts.
2. **Tokenizer library and formats.** Confirmed for M2: HuggingFace `tokenizers` (`>=0.20,<1.0`)
   with BPE, WordPiece, and Unigram; `byte` remains a declared model metadata kind and is rejected
   by Tokenizer Manager. The original uNexus tokenizer file is still needed to verify real uNexus
   v0.1 compatibility; the importer is ready and reports unavailable/unverified while absent.
3. **Checkpoint weight format and uNexus compatibility.** Recommended: `safetensors` for Genesis
   checkpoints, with a converter for imported uNexus `.pt` files. Provide the uNexus checkpoint
   layout and one sample checkpoint/state file (or its structure) so the importer can be written
   against the real format.
4. **Worker deployment for the internal stage.** Recommended: one worker process on the same
   host, started separately from the API, with PostgreSQL for production and SQLite allowed for
   single-worker development. Confirm whether to add a systemd unit or start command now.
5. **Checkpoint storage.** Recommended: keep checkpoint bundles in a dedicated
   `GENESIS_CHECKPOINT_ROOT` with its own quota, separate from the 500 MB artifact store. Confirm
   the disk budget for uNexus checkpoints and the retention rule (latest + best + every N steps).
6. **Token count storage.** Confirmed and implemented in M2: `dataset_versions` stays immutable
   and real per-tokenizer counts live in `dataset_tokenizations`, shown in Tokenization on the
   dataset detail page with duplicate-run protection and explicit forced reruns.
7. **Supervised fine-tuning data format.** Recommended: a documented JSONL pair format
   (`{"prompt": "...", "response": "..."}`) with an optional chat template. Confirm the format
   needed for RedAI-HQ or uNexus before implementing SFT.
8. **uNexus v0.1 project scope.** Confirm where the existing uNexus files live, which dataset
   versions and history to import, and whether the original directory must stay untouched in
   place (recommended: yes, copy into the artifact store).
9. **Default training precision and optimizer.** Recommended: AdamW, cosine schedule with warmup,
   BF16 where supported and FP32 otherwise. Confirm before M4.

## 9. Phase 3 acceptance criteria

- A real CPU and GPU training run starts from a queued job, writes real metrics, and can be
  stopped safely.
- Checkpoint restore reproduces the next-step loss within a stated tolerance.
- Interrupted jobs resume from a verified checkpoint without duplicate optimizer steps.
- Model parameter count from PyTorch equals the Model Studio estimate for every supported config.
- Token counts come from a stored tokenizer and actual records; they are never estimated.
- The uNexus v0.1 import reports missing or incompatible components before accepting anything and
  never modifies original artifacts.
- The live monitor shows unavailable metrics as unavailable.
- Job control and status survive an API or worker restart without duplicate execution.
- README, ARCHITECTURE, SECURITY, and the Tutorial status reflect exactly what is implemented.
