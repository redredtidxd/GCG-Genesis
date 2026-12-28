# GCG Genesis Security Review

> **M5 update (2026-12-26).** Server hardware, diagnostics and the new security audit require an
> admin or owner role in the backend (anonymous 401, regular user 403); user/role management is
> owner-only. The public `/health` payload no longer exposes the database dialect and `/status`
> returns only availability, service and public version. `/system/security` diagnoses HTTPS, Secure
> cookies, docs exposure, admin endpoint protection, sensitive exposure and production settings; an
> HTTP deployment is never reported as fully secure. Google Drive uses OAuth 2.0 with the read-only
> `drive.readonly` scope, PKCE S256, hashed single-use state and Fernet-encrypted tokens at rest. See
> `docs/SECURITY_AUDIT.md` for the repository secret audit and `docs/DEPLOYMENT.md` for HTTP/HTTPS
> and Google Drive setup.


> **v0.9.1 update (2026-12-27).** A private owner admin console is available at `/admin` with
> independent backend authentication: Argon2id admin password, mandatory TOTP with replay
> protection, 10 hashed single-use recovery codes, Fernet-encrypted TOTP secret in a 0600 key
> file, separate `gcg_admin_session` cookie, CSRF, HTTPS enforcement, persistent lockout, idle
> session expiry, session revocation and an append-only administrative audit log. Admin access
> cannot be obtained with a normal workspace account. See `docs/ADMIN_CONSOLE.md`. Production runs
> behind Caddy at `https://genesis-gcg.duckdns.org`; Genesis does not use Nginx. Production
> Readiness diagnostics and setup guides are documented in `docs/PRODUCTION_READINESS.md`.
> Workspace-user MFA, shared multi-process rate limiting, and real SMTP/Google Drive verification
> remain pending.

> **v0.9.0 update (2026-12-26).** Accounts now add open registration (configurable),
> password recovery and email verification with one-time hashed tokens, SMTP delivery
> (production rejects console mode), active-session listing/revocation, JSON data export,
> and password-confirmed account deletion with artifact cleanup. Auth events are audited.
> `/system/hardware` and `/system/diagnostics` are session-protected and owner-scoped.
> The pytest suite result for v0.9.0 in this delivery is **188 passed, 2 skipped** with the
> PostgreSQL tests enabled (4 passed against PostgreSQL 16.2; skips are conditional CUDA checks).
> Production rejects SQLite and requires an explicit `GENESIS_ALLOW_INSECURE_HTTP=true` opt-in for
> plain HTTP deployments without domain/TLS (the default one-command install by IP on port 8090).
> See `docs/PRIVACY.md` for data handling and `docs/DEPLOYMENT.md` for PostgreSQL, HTTP/HTTPS,
> cookies, CORS, proxy, backup, and worker network guidance. No legal compliance or certification
> is claimed.

**Scope:** GCG Genesis v0.7.0 (Phases 1, 2, 2.5, and Phase 3 through M7: training config,
model initialization M1, Tokenizer Manager M2, Dataset Pipeline M3, Training Engine M4,
Checkpoint Manager M5, Worker System & Compute Orchestration M6, uNexus Importer M7, GPU Watcher,
notifications, and the official agent) — backend API, frontend client, artifact storage, tokenizer
and pipeline artifacts, training jobs and metrics, durable checkpoints, worker enrollment/
credentials and leases, experiments, evaluations, persistent job events, WebSocket stream,
source import scanning/archives/untrusted files, provenance, agent, and backup tooling.
**Date:** December 2026.
**Status:** Local deployment review. `http://127.0.0.1:5173` and `http://127.0.0.1:8000` are local
addresses. Nothing in this review proves that an instance is safe to expose to the Internet. Use
the deployment checklist before public exposure.

## 1. Method

The review combined manual code review with dynamic checks:

- Reviewed authentication, session handling, CSRF and origin checks, ownership scoping, request
  validation, upload handling, artifact path handling, error envelopes, logging, HTTP headers, and
  backup/restore code.
- Ran the backend pytest suite on SQLite (PostgreSQL tests skip without a server). The v0.7.0
  run result was **175 passed, 6 skipped**. Phase 3 coverage includes model initialization, GPU
  Watcher, tutorial, M2 tokenizer, M3 dataset pipeline, M4 training engine/API/worker, M5
  checkpointing/API tests (including a CPU end-to-end stop/restore/continue exact-continuity
  test), M6 worker/orchestration, and M7 source import tests (source traversal/symlink/archive
  rejection, unsafe pickle rejection without execution, artifact tamper verification, owner
  isolation, partial imports and failed-savepoint cleanup, plus a genuine fixture E2E import).
  The PostgreSQL tests, including the prepared M5 constraints/lifecycle/resume test, were
  skipped because no PostgreSQL server or client binaries were available; the Phase 2.5 and
  Phase 3 tables were verified on SQLite only in this environment. The CUDA checkpoint test was
  skipped because the installed PyTorch was `torch 2.16.0+cpu` (a GPU was visible via nvidia-smi
  but PyTorch CUDA was unavailable).
- In Phase 2, ran the two PostgreSQL tests against a temporary **PostgreSQL 16** server (API flow
  with migrations, and `pg_dump`/`pg_restore` backup and restore). Both passed.
- Ran Alembic `upgrade head`, `alembic check`, downgrade to `0010_worker_orchestration`, and
  upgrade head again against a temporary SQLite database; no schema drift reported with
  `0011_source_imports`.
- Ran actual browser verification of the Training Center v0.5.0 on CPU: job creation, start,
  external worker execution, real metrics/loss charts, configuration snapshots, hardware
  assignment/use, safe-boundary cancellation, stale-job non-continuation, checkpoint list/detail/
  verify/pin/unpin/resume/load-weights/delete confirmation, in-use protection, and storage
  reporting. No page console errors were recorded; the one 422 response was a deliberate invalid
  precision form check.
- Ran the strict TypeScript check and production Vite build for the frontend.
- This was not a third-party penetration test, load test, or review of a production host,
  reverse proxy, or cloud account.

## 2. Controls implemented

### Identity and sessions

- Passwords hashed with Argon2id (19 MiB, time cost 2, parallelism 1), random salt.
- Session token is 256-bit random, stored only as a SHA-256 hash. Cookie is `HttpOnly`,
  `SameSite=Lax`, `Secure` in production, path `/`.
- Every unsafe authenticated request needs `X-CSRF-Token`, compared in constant time.
- Unsafe requests with a foreign `Origin` are rejected; CORS allows credentials only for exact
  configured origins and rejects `*`.
- `Host` header validation through `GENESIS_ALLOWED_HOSTS`.
- First-run setup works only while no user exists; there is no public sign-up.
- Password change revokes every other session of the user.
- Sign-in throttling: 8 failed attempts per IP and email in a 15-minute in-memory window, with
  `Retry-After`. Unknown emails run a dummy Argon2 verification.

### Authorization and data isolation

- Every project, model, dataset, version, record, job, audit, and resource query filters by
  `owner_id` from the session. Another owner's object returns 404, not 403.
- Model versions and dataset versions are immutable. Archived models and datasets reject new
  versions and splits with 409 (`model_archived`, `dataset_archived`).
- Destructive deletes require typing the resource identifier in the client; this is a safeguard
  against mistakes, not an authorization control. The server still enforces ownership.

### Uploads, parsing, and storage

- Dataset imports accept only `.txt`, `.jsonl`, `.ndjson`, `.csv`, `.json`, decoded as UTF-8 or
  UTF-8 with BOM. Binary or non-UTF-8 content is rejected with 422.
- Uploads are read in 1 MB chunks and aborted with 413 once they exceed
  `GENESIS_MAX_UPLOAD_BYTES` (default 25 MB decimal). `BodyLimitMiddleware` also enforces this
  for declared `Content-Length` and for streamed/chunked bodies, including multipart framing
  overhead; only the dataset import route gets the larger limit (JSON routes stay at 1 MB).
- Parsed data is bounded by `GENESIS_MAX_DATASET_RECORDS` (50,000), `GENESIS_MAX_RECORD_CHARS`
  (100,000 characters), and `GENESIS_MAX_STORAGE_BYTES` (500 MB total artifact store). Uploads
  larger than the storage limit are rejected at configuration load time.
- Stored file paths are derived **only** from the SHA-256 of the content
  (`sha256/<prefix>/<hash>`). Client file names are sanitized and kept as metadata only, never
  used in paths. Writes are atomic (temporary file plus replace). Files are removed only when no
  artifact row references the key, including on project deletion.
- Artifact reads and exports are not exposed as arbitrary file paths. Configuration export is
  generated from the database, not from disk.
- Record text and audit summaries are stored and returned as data; the client renders them as
  text, never as HTML.
- DoS considerations: upload parsing runs inside the API request and is bounded by the limits
  above. An authenticated owner can still spend CPU/memory up to those limits; see residual risks.

### HTTP, errors, and logging

- Security headers: `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`,
  restrictive `Permissions-Policy`, API `Content-Security-Policy: default-src 'none'`,
  `Cache-Control: no-store`, `Cross-Origin-Resource-Policy`, and HSTS in production.
- Unexpected errors return a generic `internal_error` with the request ID; stack traces stay in
  server logs. Expected errors use stable codes and safe messages.
- Structured JSON logs include request ID, method, path, status, and duration. Passwords,
  cookies, CSRF tokens, and request bodies are never logged.
- In production (`GENESIS_ENVIRONMENT=production`), `/api/v1/docs` and `/api/v1/openapi.json`
  are disabled by default unless `GENESIS_EXPOSE_DOCS` is set explicitly.

### Audit

- Append-only `audit_events` records project, model, model version, dataset, dataset version,
  job, and artifact actions: actor, action, resource type and id, summary, optional details JSON,
  timestamp. Events are kept when the resource is deleted.
- Audit listing is owner-scoped and newest first.
- Authentication events (sign-in, failed sign-in, logout, password change) are not yet recorded
  in the audit log. The table is append-only by application code; a database role restriction
  is not configured.

### Tutorial and training foundation (Phase 2.5)

- Tutorial progress endpoints require a session; changes require `X-CSRF-Token` and a trusted
  origin. `completed` is a strict boolean, so non-boolean JSON is rejected with 422.
- Lesson ids are validated against the server allowlist. Planned lessons always return 409
  `tutorial_lesson_planned`. Practical lessons return 409 `tutorial_requirement_not_met` until
  the real owner-scoped workspace rows satisfy the requirement; the requirement state is read
  from the database, not from the client.
- Progress rows are owner-scoped and store only a lesson id and completion time. Lesson content
  is static frontend data rendered as text; it is not executable and cannot be injected through
  the API.
- The training configuration contract (`app/engine/config.py`) is pure Pydantic validation. It is
  not imported by API routes, loads no code, has no PyTorch dependency, and cannot start work.
- All 56 shipped tutorial lessons are available and describe implemented features only. The
  server keeps a `PLANNED_LESSON_IDS` set (currently empty) so any future lesson for an
  unimplemented feature can be locked with 409 `tutorial_lesson_planned`. GPU Watcher lessons
  describe only the monitoring flow and state that jobs run through Workers with Genesis
  Compute Agent.

### Model initialization (Phase 3, M1)

- PyTorch is an optional `worker` extra only. `app.main` and all API routes import without
  PyTorch or CUDA; a test runs a fresh interpreter to verify `torch` is not imported.
- Initialization is owner-scoped through an owned model and immutable version; archived models
  are rejected with 409. A failed initialization returns 422 `model_initialization_failed` and
  does not write a provenance row.
- Config, seed, device, and dtype are validated. The engine never silently substitutes a device,
  dtype, or architecture. Parameter counts come from real tensors and must match the estimate.
- Provenance is immutable metadata; `weights_persisted=false` and no weight or checkpoint file is
  written. The CLI runs in the worker environment and records provenance through the same
  service. The uNexus-equivalent preset is synthetic because the original files are absent;
  original uNexus files are never read or modified by this code.

### Tokenizer Manager (Phase 3, M2)

- **Ownership and auth.** All tokenizer, dataset tokenization, and model-tokenizer link queries
  are scoped through the session owner and owned project/model/dataset. Another owner gets 404.
  Mutations require a session, `X-CSRF-Token`, and a trusted origin; anonymous requests get 401.
  Tests verify cross-owner isolation for listing, reading, inspection, export, linking, and
  deletion.
- **Upload validation and limits.** Imports accept only `tokenizer.json` files. The route reads
  the upload in bounded chunks and rejects sizes above `GENESIS_MAX_TOKENIZER_FILE_BYTES`
  (10 MB default) with 413 or a validation error; `BodyLimitMiddleware` also allows the
  larger limit only on tokenizer import routes (JSON routes stay at 1 MB). The adapter validates
  UTF-8, JSON object structure, `model.type`, non-empty vocabulary, BPE `merges`, and a real
  encode/decode sample, reporting the exact missing or unsupported piece. Uploaded file names
  are sanitized metadata only; stored artifact keys derive from the SHA-256 of content, so
  traversal sequences cannot affect paths. No filesystem path is returned by any endpoint.
- **Immutable originals and checksums.** Imported bytes are stored byte-for-byte unchanged in
  Artifact Storage and the source SHA-256 is recorded in provenance. Export streams the stored
  bytes, verifies the stored checksum first, and exposes only the checksum and filename headers
  (`X-Content-SHA256`, `Content-Disposition`, both CORS-exposed for the app). A tampered or
  missing artifact returns `tokenizer_artifact_corrupted` and blocks export and inspection.
- **Training and counting execution.** Training reads stored records of an owned dataset version
  in a short session and runs in a FastAPI background task using the stored dataset version,
  never modifying it. Requests are validated before a job is queued; requested vocabulary and
  configuration are never silently changed. Dataset token counting runs the stored artifact over
  stored records only and writes `dataset_tokenizations`, not `dataset_versions`.
- **Selection rules.** Dataset tokenization requires a ready tokenizer from the same owner and
  project; archived datasets are rejected. Duplicate dataset/tokenizer pairs are rejected with
  409 unless `force_rerun=true` creates an explicit new run. Model links require a ready tokenizer
  in the same owner/project whose algorithm and actual vocabulary match the model's declared
  config; the unsupported `byte` kind is rejected explicitly. Replacing or unlinking an existing
  link requires `confirm_replace=true` with a weights-compatibility warning; no link is replaced
  silently.
- **Deletion and audit.** Deletion requires `confirm=true`; the service refuses with 409
  `tokenizer_in_use` while any model version or dataset tokenization references the version.
  Unreferenced tokenizer artifacts are removed through the artifact cleanup service (project
  deletion also cleans them). Audit events record training queued/trained, import, export,
  deletion, dataset tokenization queued/tokenized, and model tokenizer linked/replaced/unlinked.
- **uNexus v0.1 path.** Only fixed relative candidate names inside the optional authorized
  read-only `GENESIS_UNEXUS_SOURCE_DIR` are inspected; originals are opened read-only and never
  modified. The source is absent by default, so compatibility reports unavailable/unverified
  and no import is offered. Import requires an actual BPE artifact with vocabulary 16,000;
  nothing is fabricated or recreated from vocabulary size.
- **Tokenizer runtime isolation.** Hugging Face `tokenizers` is optional and imported lazily
  inside adapter methods. `app.main` and API routes import without it; a missing runtime produces
  a clear domain error on tokenizer actions. The library is pinned to `>=0.20,<1.0` because
  1.x removed the Python training API.

### Dataset Pipeline (Phase 3, M3)

- **Ownership and auth.** Every pipeline list/create/detail/cancel/resume/sequence request is
  scoped through the session owner, owned project, dataset, dataset version, tokenizer, and run.
  Another owner receives 404; anonymous requests receive 401; mutations require a session,
  `X-CSRF-Token`, and a trusted origin. Tests cover cross-owner isolation for all pipeline
  endpoints.
- **Configuration validation.** Pydantic rejects unknown fields and enforces bounds, split
  percentages summing to 100, required token names for BOS/EOS/padding/packing separator, and
  enough sequence length for content. The service verifies the selected tokenizer is ready, in
  the same project, and contains every configured special token before queueing. Duplicate
  policies set to `fail` are rejected before work when the version has duplicate records; empty
  corpora are rejected. Archived datasets block new runs and resumes. Tokenizer artifacts are
  read only after verifying their stored SHA-256.
- **Path safety and artifact integrity.** Staging folders are derived only from generated UUID
  run IDs and validated under `ARTIFACT_ROOT/staging/pipeline/<run_id>` by `ArtifactStore`;
  traversal attempts raise before filesystem access. Output artifacts use the shared
  content-addressed store (`sha256/<prefix>/<hash>`) through streamed file writes; existing
  artifacts are never overwritten. Sequence inspection validates artifact kind, metadata, size,
  and full-file SHA-256 while streaming JSONL, and returns 409
  `dataset_pipeline_artifact_corrupted` for missing, tampered, or malformed artifacts. No
  filesystem path is returned by any endpoint.
- **Worker leases, duplicate prevention, and cancellation.** A partial unique index prevents
  concurrent active runs with the same version, tokenizer, and configuration; queue attempts
  return 409 `dataset_pipeline_exists`. Workers claim runs through an atomic conditional update
  with a lease and heartbeat, renew and verify ownership before writing each batch, and commit
  cursor, counters, packing state, split statistics, and byte offset transactionally. Output
  writes use the persisted byte offset so retries overwrite rather than duplicate. Expired
  leases become `interrupted` (or `cancelled` when cancellation was requested); cancelled runs
  retain staging for explicit resume. Cancellation for running runs is cooperative at batch
  boundaries. Batch size and document/text limits from the dataset import remain enforced; the
  worker reads records and artifacts incrementally.
- **Cleanup and audit.** Deleting a dataset or project removes its pipeline runs, cleans
  unreferenced `dataset_pipeline` artifacts, and removes staging folders. Tokenizer deletion is
  blocked with 409 `tokenizer_in_use` while any pipeline run references it. Audit events record
  queued, completed, failed, interrupted, cancel requested/cancelled, and resumed actions without
  paths or secrets.

### Training Engine (Phase 3, M4)

- **Ownership, auth, and CSRF.** Every training endpoint is scoped through the authenticated
  session owner and the owned project, model version, dataset version, pipeline run, and
  tokenizer version. Another owner receives 404 (`training_job_not_found` or the referenced
  resource's not-found error); anonymous requests receive 401; all mutations (create, start,
  cancel) require a session, `X-CSRF-Token`, and a trusted origin. Tests cover cross-owner
  isolation, missing CSRF, and path-like client input rejection.
- **Strict validation and references.** Pydantic forbids unknown fields and enforces training
  config bounds, finite values, schedule/warmup rules, device format, seed range, and
  `sequence_length` compatibility. Before queueing, the service verifies the model version,
  dataset version, completed pipeline run with a stored artifact, and ready tokenizer version
  belong to the same owner and project; model architecture supports training; tokenizer
  algorithm and actual vocabulary match the model; pipeline tokenizer matches the selected
  tokenizer; sequence length matches the pipeline artifact; train split is non-empty; FP16 is
  rejected on CPU without CUDA. Duplicate active jobs for the same execution context are
  rejected with 409 by both service checks and a partial unique index. Client-provided filesystem
  paths are never accepted; the worker resolves only stored artifact IDs through the artifact
  store and verifies SHA-256 checksums before reading pipeline data. Tokenizer artifacts are
  verified before loading.
- **PyTorch isolation and worker permissions.** PyTorch and engine modules are imported lazily
  inside worker/engine code; API startup does not import `torch`. The training worker is an
  explicit process or an inline FastAPI background task using the same server-side code; no
  HTTP endpoint exposes shell execution or arbitrary file access. The worker runs with the same
  OS permissions as the backend process and accesses only the configured database and artifact
  root. The desktop milestone will keep this worker separate from the desktop UI; PyTorch, CUDA,
  and ML dependencies are not bundled into the standard installer.
- **No silent hardware fallback.** Device selection detects hardware without assuming CUDA.
  CUDA, precision, initialization, VRAM, and out-of-memory failures return explicit codes and job
  errors. A CPU fallback occurs only when `allow_cpu_fallback=true` and is recorded visibly in
  `cpu_fallback_used` and `fallback_reason`. `assigned_device` is reported at preflight; the UI
  shows a device as actually used only after the worker reports `device_used`/`precision_used`
  from the running loop.
- **Leases, duplicate execution, and cancellation.** Workers claim only queued dispatched jobs
  through an atomic conditional update that sets a unique lease owner and expiry. Every state
  update, metric insert, and callback is guarded by ownership checks; two workers cannot update
  the same job simultaneously. Leases renew on heartbeat and steps; expired leases reconcile to
  `interrupted` (or `cancelled` if cancellation was requested) with `training_lease_expired`.
  Cancellation marks `cancel_requested`; workers stop at the next safe step or microbatch boundary
  and finalize as `cancelled`. Queued or interrupted jobs finalize cancellation immediately.
  Jobs never start without an explicit owner start action; GPU Watcher remains read-only and does
  not auto-start jobs.
- **Artifact and data integrity.** Training never modifies or overwrites model versions,
  dataset versions, source files, tokenizer artifacts, or M3 pipeline artifacts; no training
  artifact kind is written in M4. Job configuration, model configuration, dataset snapshot,
  strategy snapshot, and reproducibility metadata are frozen in the job record and exposed by
  the config endpoint. Errors store safe messages and structured details without secrets or
  filesystem paths.
- **Checkpoint interface.** M4 defined `genesis.training_state.v1` and the handler interface;
  M4's in-memory handler did not make durability or resume claims. M5 replaces it with the
  durable handler and implements verification, storage, retention, and recovery as described
  below.
- **Audit and UI truthfulness.** Audit events record training queued, start/dispatch, cancel
  requested, completed, failed, interrupted, and cancelled actions with safe actor/resource
  references. The Training Center displays real API values only: real progress and loss charts
  from metric rows, explicit empty states before execution, separate hardware detected,
  available, assigned, and actually used fields, and real M5 checkpoint rows/statuses only.

### Checkpoint Manager (Phase 3, M5)

- **Owner isolation and CSRF.** Every checkpoint endpoint (`GET /training/checkpoints`,
  `GET /training/checkpoints/storage`, `GET /training/checkpoints/{id}`,
  `POST .../verify`, `POST .../pin`, `DELETE ...?confirm=true`, `POST .../resume`, and
  `POST /training/jobs/{id}/checkpoints`) uses the authenticated owner scope. Checkpoints are
  filtered by owner and referenced job/model/project ownership; another owner receives 404
  (`checkpoint_not_found` or the referenced resource's not-found error). Mutations require a
  session, `X-CSRF-Token`, and trusted origin. Tests cover cross-owner isolation, missing CSRF,
  path-like IDs, invalid payloads, and audit events.
- **Safe serialization and deserialization.** Checkpoints are single `.gckpt` ZIP archives
  (`genesis.checkpoint.v1`, state contract `genesis.training_state.v1`) with `manifest.json`,
  `model.safetensors`, `state.json`, and full-only `state_tensors.safetensors`. Weights and
  tensor state use safetensors; metadata and state use explicitly typed JSON with `__genesis_*`
  markers. **No pickle is read or written.** Deserialization rejects unknown typed markers,
  invalid floats, mismatched tensor shapes/references, and unexpected values instead of
  executing or unpickling arbitrary objects.
- **Archive and path safety.** Checkpoint IDs and member names are validated against strict
  patterns; only allow-listed member names are accepted. The storage reader works from stored
  artifact IDs and generated staging IDs, never client filesystem paths. It rejects traversal
  names (`..`, absolute paths, separators outside the allow-list), duplicate ZIP members,
  directories, symlink-like entries, too many members, oversized member headers or payloads,
  archives exceeding the uncompressed size limit, CRC failures, and corrupt ZIP containers.
- **Integrity validation.** SHA-256 hashes and byte sizes are recorded and checked for the
  manifest, every required member, and the archive. Missing members, manifest/schema errors,
  size mismatches, checksum mismatches, corrupt archives, and tampered weights/state fail
  verification (`checkpoint_integrity_failed`, `checkpoint_archive_corrupt`,
  `checkpoint_member_missing`, `checkpoint_archive_unsafe`, `checkpoint_state_invalid`, and
  related codes). Validation runs before any load and before a resume job is created; an
  integrity failure does not expose checkpoint data as valid.
- **Atomic creation and no overwrite.** Saves validate the training state, job ownership,
  config hash, and safe optimizer-step boundary before serializing into a unique staging folder
  under `ARTIFACT_ROOT/staging/checkpoints/<uuid>/`. The writer hashes and validates the
  serialized bundle, writes the manifest, and atomically finalizes into the content-addressed
  store and database. Existing checkpoint IDs are rejected (`checkpoint_already_exists`); a
  failed write leaves the previous valid checkpoint intact, and incomplete staging folders are
  never listed as valid checkpoints. A unique constraint on
  `(training_job_id, step, checkpoint_type, trigger)` and a partial unique index for the single
  latest full checkpoint per job protect row consistency; the concurrent-creation test verifies
  serialized creation and duplicate handling.
- **Resume compatibility and truthfulness.** Full resume requires a verified full resumable
  checkpoint from a terminal source job and matching model architecture/config, dataset
  pipeline artifact/checksum, tokenizer version/algorithm/vocabulary, strategy, optimizer and
  scheduler, precision, device, configuration hash, and remaining steps; incompatible targets
  return explicit blockers (`checkpoint_resume_incompatible`) and never silently load state.
  Weights-only loading creates a step-0 queued job and explicitly does not restore optimizer,
  scheduler, scaler, RNG, dataset cursor, or progress. Resume only creates a queued job; it
  never starts execution automatically.
- **Retention, deletion, and storage.** `RetentionManager` protects pinned checkpoints, in-use
  resume references, manual checkpoints, configured latest counts for both full and weights-only
  types, best-validation checkpoints, and at least the only valid resumable checkpoint. Pinned
  and in-use checkpoints cannot be deleted (`409`); explicit deletion requires `confirm=true`
  and is audited. Automatic retention deletions are audited, and unreferenced artifacts are
  cleaned up only when no database row references them. Storage reporting is owner-scoped and
  reports a configured byte budget, not an enforced disk quota.
- **Audit.** Audit events cover checkpoint verification, pin/unpin, manual request, resume,
  explicit deletion, retention cleanup, and failed writes, with safe actor/resource references
  and no secrets or filesystem paths.

### uNexus Importer (Phase 3, M7)

- **Owner isolation and CSRF.** Every `/api/v1/imports` endpoint derives the owner from the
  session; scans, import records, resources, provenance queries and project views are filtered
  by `owner_id`, and another owner receives 404 or an empty owner-filtered list. All mutations
  (scan, execute, verify, resume) require a session, `X-CSRF-Token` and trusted origin. Explicit
  `confirm=true` is required before execution; without it the API returns 422
  `import_confirmation_required`. Provenance links are unique per import/resource and owner.
- **Authorized read-only source access.** The workflow never writes to the source. It uses only
  an explicitly configured `GENESIS_UNEXUS_SOURCE_DIR` or owner-supplied `source_path`, opens
  directories in place read-only or ZIP archives in read mode, and never extracts an archive to
  disk. Source roots that are symlinks are rejected. Directory walk uses `lstat` without
  following symlinks; symlink files/directories are rejected or recorded with rejected status.
  Files resolving outside the resolved root (including via traversal) are rejected. A stored
  scan records each inventoried file's SHA-256; execution verifies the whole snapshot first and
  returns `409 source_changed` if anything changed/added/removed, and verification re-checks it.
- **Archive and path safety.** ZIP sources reject absolute/traversal/backslash paths, encrypted
  members, symlink members, non-regular members, duplicate names, too many members, oversized
  members, expansion beyond the total limit, suspicious compression ratios, CRC failures and
  invalid archives (`unsafe_archive`, `source_file_too_large`). Limits are configurable via
  `GENESIS_SOURCE_IMPORT_*` (per-file bytes, total bytes, file count, archive bytes, archive
  members, compression ratio). Inventory relative paths are validated again before reads, and
  descriptor/state references must stay inside the source and use allowed formats.
- **No arbitrary code execution.** Untrusted pickle is never loaded. Legacy/raw pickle and
  `.pkl/.bin` checkpoint files are rejected. Genuine PyTorch ZIP archives are inspected in pure
  Python with `zipfile` CRC checks and `pickletools.genops`; only an allow-list of known tensor
  rebuild globals is accepted, and the files are reported as structural `inspection_only`
  (never unpickled, no weights import and no training-state/resumability claim). The API process
  does not import `torch` for this inspection. Unsafe globals, legacy pickle, DISALLOWED
  opcodes and unrecognized containers fail with `unsafe_checkpoint_rejected`; tests use a
  malicious `os.system` payload with a sentinel file and verify it is never created.
- **Safe checkpoint conversion and truthfulness.** Only explicit JSON descriptors with
  safetensors weights, optional typed JSON state, and optional state-tensors safetensors are
  converted. State validation requires typed M5 markers, optimizer param groups/states,
  scheduler/RNG/dataset-cursor/gradient-accumulation safe boundary; tensors must be referenced by
  `{"__tensor__": key}` and exist in `state_tensors.safetensors`; raw inline tensors are
  rejected. Missing/incomplete state degrades to non-resumable `weights_only_fallback`. The
  converted `.gckpt` is packaged through the M5 writer and validated by the M5 validator before
  it is marked verified; checksums, sizes, architecture/tokenizer/training-config/dataset/
  pipeline references, provenance and `resumable` flags are recorded. Existing checkpoints and
  models are never overwritten; failed savepoints roll back DB rows and remove new orphan
  artifact files.
- **Untrusted metadata and UI output.** Source filenames, configs, history, dataset records and
  warnings are treated as data. Names are sanitized/truncated before storage or display; the
  frontend renders them as React text (no `dangerouslySetInnerHTML`), never as HTML or code.
  Imported model identifiers and dataset versions are collision-checked before creation.
- **Artifact integrity and audit.** Import verification re-hashes stored artifacts against
  metadata and resource checksums, validates converted checkpoints with M5, and marks tampered
  files/resources failed. Audit events cover scan, confirmation/import outcome, verification
  outcomes and controlled resumed-job creation. Original source files and original bytes are
  never modified; original tokenizer/dataset/weights bytes are copied into content-addressed
  storage.
- **Known limitations.** Real ON-U-001 source files are absent in this environment and
  `GENESIS_UNEXUS_SOURCE_DIR` is unset; real-source import remains pending. Tests use genuine
  small serialized fixtures (`ON-U-FIXTURE-001`), never fabricated successful responses. Parquet
  requires optional `pyarrow` (absent here). Imported historical metrics are source-reported and
  not independently recalculated by Genesis. Preview token counting runs in the API request and
  is bounded by the configured limits but can still consume CPU for large sources. SQLite
  integration is tested; PostgreSQL and CUDA tests skip where those services are unavailable.

### GPU Watcher, notifications, and agent (Phase 3)

- Owner endpoints require the session; writes require `X-CSRF-Token` and a trusted origin.
  Environments, events, and notifications are scoped by `owner_id`; another owner's resource
  returns 404.
- **Agent authentication is separate from browser auth.** `/compute/agent/pair`, `/heartbeat`,
  and `/disconnect` do not use cookies or CSRF. Pairing requires a one-time code that is
  single-use, expires after 10 minutes by default, and is stored only as a SHA-256 hash. The
  issued agent bearer token is random, stored only as a SHA-256 hash, scoped to one environment,
  expires after 60 minutes by default, and is revoked when a new pairing code is issued or the
  environment is revoked. Missing, invalid, expired, or revoked tokens return 401
  `agent_token_invalid` without revealing which check failed.
- The agent token is accepted only in the `Authorization: Bearer` header. It is never accepted
  from a query string. CORS allows the `Authorization` header for configured origins, and the
  agent protocol does not rely on browser cookies, so it is not exposed to CSRF.
- **Input validation and limits.** Environment names, provider values, GPU indexes, memory
  bounds, utilization bounds, workload/job-id pairing, and unique device indexes are validated;
  unknown fields are rejected. GPU lists are capped at 16 devices. Heartbeats are throttled per
  environment (1 second default minimum interval); pairing attempts are limited per client IP
  (20 per minute default). Pairing codes are rotated and previous tokens revoked when the owner
  issues a new code.
- **No unverified availability.** GPU status is derived from a fresh connected environment and
  the heartbeat report; it is not stored as trusted truth. Stale heartbeats reconcile the
  environment to disconnected, runtime and workload to `unknown` (unless termination was
  explicitly reported), and GPUs to `unknown`. Pending, revoked, or disconnected environments
  never report a GPU as available. Availability requires idle declared workload,
  utilization at most 10%, and used memory at most 10% of total.
- **No automatic execution.** Pending job eligibility is read-only inspection. No agent
  endpoint exists for starting or controlling jobs, the agent accepts no remote commands, and
  the service never creates or starts a training job from a watcher event.
- **Events, audit, and notifications.** Transitions and audit rows use server timestamps;
  notification dedupe keys are unique per owner, so repeated heartbeats or retries do not
  duplicate notifications. Titles and bodies are length-limited and rendered as text.
  Preferences suppress new notifications only. Notification and watcher responses never include
  a pairing code, agent token hash, or raw token; the one-time pairing code is returned once at
  creation or rotation.
- **Agent scope.** The official agent is standard-library-only, calls `nvidia-smi`, and sends
  only agent version, runtime status, declared workload, and GPU name/memory/utilization to the
  configured Genesis URL. It does not automate Google sign-in, access Google account data,
  bypass Colab limits, read user files, open inbound ports, or accept commands. Pairing codes
  and bearer tokens live only in agent memory and are never logged.
- **Frontend.** The notification bell and compute indicator call owner endpoints only. UI
  states that cannot be verified are shown as Unknown or Disconnected. Pairing codes are shown
  only in the creation/rotation panel and are not persisted in browser storage.

### Genesis Compute Agent (M5.1)

- **Pairing codes are one-time and expiring.** The single-use pairing code is stored only as a
  SHA-256 hash, expires (10 minutes by default), and is consumed by enrollment. It is shown
  once in the Workers UI and is never persisted by the agent. Raw worker tokens are stored
  only as SHA-256 hashes on the server; they are shown nowhere in the UI.
- **Owner-scoped access.** Worker registration, pairing code issuance, remote job creation,
  cancellation, compatibility checks, and lifecycle actions require the owner session.
  Collaborators and anonymous users cannot see or control another owner's worker, job, or
  credential.
- **Isolated, allowlisted jobs.** The agent only accepts the allowlisted job kinds
  `hardware_test` and `training_smoke`. Payloads are validated by strict schemas
  (`HardwareTestResult`, `TrainingSmokeResult`), reject unknown fields, and enforce bounds:
  `duration_seconds` 1..60, `steps` 1..200, `device` `auto`/`cpu`/`cuda`.
- **Job limits and work directories.** Each job inherits clamped CPU thread, memory, disk, and
  timeout limits. Job work directories are dedicated per job, child processes get a minimal
  environment with no Genesis token and no user profile, and work directories are removed when
  the job finishes or is cancelled.
- **No arbitrary shell.** Jobs never receive arbitrary commands or paths. A job is executed
  only by the fixed local job runner or the selected PyTorch runtime probe.
- **Real hardware only.** CPU, RAM, GPU, driver, CUDA, PyTorch, and runtime values come from
  real system probes. Missing values remain missing; CUDA and GPU availability are not
  assumed.
- **Updates are verified and never executed automatically.** An update download must match
  the release manifest SHA-256 (64 lowercase hex) and the downloaded SHA-256. When the
  response provides `X-Checksum-SHA256`, it must match; when it provides
  `X-Agent-Artifact`, it must match the expected asset filename. The agent saves a
  verified update to its updates folder; it does not run the file.
- **No auto-start.** The Windows installer writes no auto-start entry. Background mode starts
  only when the user chooses it.
- **Frontend.** The Workers UI for the Compute Agent shows pairing codes only in the issuance
  panel and never shows raw tokens, checksums of arbitrary files, or internal server addresses.

### Backups and restore

- `backup` uses the SQLite online backup API or `pg_dump --format=custom`, copies the artifact
  store, writes a manifest with size and SHA-256 for every file, and immediately verifies it.
- `verify` checks manifest structure, hashes, file sizes, and SQLite integrity.
- `restore` requires `--force`, verifies the backup first, refuses a SQLite/PostgreSQL dialect
  mismatch, restores through a temporary file for SQLite, and restores artifacts atomically.
- Backups are **not encrypted**. They contain the database (including password hashes, session
  hashes, and audit data) and all stored artifacts, including dataset source files, tokenizer
  artifacts, pipeline artifacts, and M5 checkpoint archives.

## 2.1 Issues found and fixed during Phase 2.5

No new security defect was found in the Phase 2.5 review. The `completed` field was tightened to
`StrictBool` after a test showed Pydantic's default coercion accepted `"yes"` as true.

## 2.2.1 Review of M2 Tokenizer Manager

No new defect was found in the M2 review. Design points verified by tests and code review:

- An imported `tokenizer.json` is stored and exported byte-for-byte; the exported checksum
  equals the stored checksum and the source checksum recorded at import.
- A tampered stored artifact is detected before inspection/export and returns
  `tokenizer_artifact_corrupted`; invalid, truncated, non-JSON, unsupported-model, and
  missing-vocab/merges files return precise incompatibility reasons and failed job records.
- Upload filenames containing traversal sequences are sanitized and never used as storage keys.
- Another owner cannot list, read, inspect, export, link, or delete a tokenizer, dataset
  tokenization, or model link; cross-project links and cross-owner dataset tokenization are
  rejected.
- Replacing or unlinking a model tokenizer without `confirm_replace=true` returns 409
  `tokenizer_replace_confirmation_required`; incompatible algorithm, `byte` kind, or vocabulary
  mismatch is rejected (`tokenizer_incompatible`).
- Deleting a tokenizer without `confirm=true` returns 409
  `tokenizer_delete_confirmation_required`; deleting one in use returns 409 `tokenizer_in_use`.
- uNexus source inspection is read-only, never fabricates availability, and reports
  incompatible files precisely; originals stay unchanged after a verified import.
- API responses do not expose filesystem paths, absolute paths, or secrets.

## 2.2 Review of the Phase 3 foundation

No new defect was found in the M1 or GPU Watcher review. Design points verified by tests and code
review:

- An agent request without an `Authorization` header returns 401, not a 422 schema error, and a
  malformed or wrong-scheme header is treated as an invalid token.
- Pairing codes are one-time: replaying a used code fails, expired codes fail, and rotating a code
  revokes existing tokens and disconnects the environment.
- Revoked or expired tokens are rejected on heartbeat and disconnect. Another owner cannot read,
  rotate, or revoke an environment and cannot read its events or notifications.
- Stale environments reconcile to disconnected on owner reads; a heartbeat after reconnect
  recovers the environment, and recovery/availability notifications are deduped by state
  revision.
- Invalid GPU reports (duplicate device indexes, used memory above total, out-of-range
  utilization, unknown fields) are rejected with 422.
- The pairing limiter returns 429 with `Retry-After`; heartbeat throttling prevents unbounded
  event/notification churn.
- The API import isolation test confirms importing `app.main` and the API routes does not import
  `torch`.

## 3. Issues found and fixed during Phase 2

1. **PostgreSQL timezone mismatch.** Models used naive UTC timestamps while PostgreSQL columns
   were timezone-aware, which broke datetime handling under real PostgreSQL. Fixed with a
   `UTCDateTime` column type and aware UTC `utcnow()`, applied to all tables. Confirmed by the
   PostgreSQL end-to-end test.
2. **Streamed upload limit bypass.** A request without `Content-Length`, or with chunked
   encoding, could bypass a header-only check. Fixed with `BodyLimitMiddleware` that counts
   bytes while streaming, plus the route-level upload read limit. Oversized bodies return 413
   `payload_too_large`.
3. **API docs exposed by default in production.** Production now defaults to
   `expose_docs=false` unless the operator sets `GENESIS_EXPOSE_DOCS=true`.
4. **Unbounded upload footprint.** Added upload size, record count, record length, storage quota,
   content-type allow-list, and upload-versus-storage guardrails, with tests for each.
5. **Import failure handling.** Failed imports roll back metadata changes and record a failed job
   with an error code and message, so a rejected file does not leave partial dataset metadata.
   Tests cover rejected files and the completed/failed job states.

## 4. Residual risks and work required before public exposure

| Risk | Impact | Required action |
| --- | --- | --- |
| Single owner; no multi-user roles | Anyone with the owner session has full workspace control | Add workspace members, roles, and per-project permissions before multi-team use |
| In-memory sign-in throttle, keyed by client IP | Multiple API workers do not share counters; behind a proxy the API currently sees the proxy IP | Move throttling to Redis/PostgreSQL and configure trusted proxy handling |
| No MFA, email password reset, or recovery codes | Account takeover via one password; locked-out owner needs manual recovery | Add MFA and a verified recovery process |
| Backups are not encrypted | Backup copies expose data, password hashes, and session hashes | Store backups on encrypted storage with restricted access; test restore |
| No per-owner upload rate limit | An authenticated owner can consume disk up to the storage cap and CPU by repeated imports | Add request rate limits at the proxy/API and job queue for large imports |
| Parsing runs in the API request | A maximum-size import (tested limits) can block a worker for a while | Move heavy parsing to a background worker and enforce request timeouts |
| SQLite single-writer | Concurrent writes block or fail under load | Use PostgreSQL for concurrent production workloads; run migrations as a release step |
| No SPA Content-Security-Policy in the app | Static host lacks CSP unless configured | Serve the built SPA behind a proxy/static host with the CSP in section 6 |
| Secrets in environment variables | Process or config exposure leaks them | Use a secret manager; rotate future signing keys |
| Agent bearer tokens live in agent memory for up to 60 minutes by default and are not auto-renewed | A token captured from a compromised runtime is valid until expiry or revocation; after expiry the user must issue a new pairing code | Use HTTPS for the Genesis URL, keep runtime/notebook access restricted, revoke environments when finished, and tune `GENESIS_AGENT_TOKEN_TTL_MINUTES`; add token renewal/rotation in Phase 4 execution work |
| Pairing and heartbeat limiters are in memory per API process | Multiple API workers do not share pairing limits or heartbeat throttles; behind a proxy the API currently sees the proxy IP | Move limiters to Redis/PostgreSQL with trusted-proxy handling before scaling; keep pairing codes short-lived |
| Agent traffic confidentiality depends on deployment | The local example uses HTTP on loopback; a remote or Colab agent sending a bearer token over plain HTTP can be intercepted | Use an HTTPS Genesis URL that is reachable from Colab/remote hosts; do not pair over untrusted networks without TLS |
| GPU Watcher evidence is self-reported by the agent | Anyone controlling a paired runtime can send false GPU telemetry; idle declaration is not independently verified | Treat availability as advisory, require explicit user authorization before future job start, and verify nvidia-smi metrics and workload before execution |
| Artifact store on local disk | No at-rest encryption, object ACLs, or off-site replication | Use encrypted volume or object storage with scoped access |
| Audit coverage is partial | Authentication events, tutorial progress, and future job-control actions are not recorded; GPU Watcher transitions and tokenizer training/import/export/deletion, dataset tokenization, and model tokenizer links are recorded | Extend audit events; restrict DB permissions for append-only enforcement |
| Tokenizer jobs run as in-process FastAPI background tasks | An API restart during training or token counting can leave a job stuck in `queued`/`running`/`training`; there is no lease or restart recovery yet | Add the durable worker/lease system before long or production tokenizer work; keep tokenizer uploads bounded (10 MB default) |
| Tokenizer artifacts are untrusted external files | A crafted `tokenizer.json` could consume CPU/memory during validation, training, inspection, or counting | Enforce the file-size limit, validate a sample before storage, keep request bodies bounded, and do not accept tokenizer files from untrusted sources without review |
| Tokenizer counting holds records in memory per run | Very large dataset versions could use significant API-process memory during a background task | Bound dataset record counts/sizes (already enforced) and move to the M3 data pipeline with the worker; monitor API memory |
| TLS and proxy not tested here | Internet exposure without HTTPS breaks cookie security and confidentiality | Terminate TLS at a reverse proxy, set production settings, and test the deployed stack |
| Dependency vulnerabilities are not continuously scanned | New CVEs may go unnoticed | Run `pip-audit` / `npm audit` in CI and pin updates |
| Local addresses are not a deployment | `127.0.0.1:5173` only works on this computer | Publish only through a reviewed production deployment |

## 5. Deployment checklist (production)

- [ ] Use HTTPS (TLS reverse proxy or VPN) before exposing Genesis to an untrusted network. The
      default no-domain installer serves plain HTTP on port 8090; that mode requires the explicit
      `GENESIS_ALLOW_INSECURE_HTTP=true` + `GENESIS_COOKIE_SECURE=false` opt-in and sends session
      cookies without TLS.
- [ ] Set `GENESIS_ENVIRONMENT=production`. With HTTPS set `GENESIS_COOKIE_SECURE=true` and
      `GENESIS_ALLOW_INSECURE_HTTP=false`.
- [ ] Set real values for `GENESIS_ALLOWED_ORIGINS` and `GENESIS_ALLOWED_HOSTS`.
- [ ] Leave `GENESIS_EXPOSE_DOCS` unset or `false` unless docs are intentionally public.
- [ ] Use PostgreSQL (`GENESIS_DATABASE_URL`) with `GENESIS_AUTO_MIGRATE=false`; run
      `alembic upgrade head` as a release step.
- [ ] Keep `pg_dump` and `pg_restore` on the server PATH for backups.
- [ ] Set a dedicated `GENESIS_ARTIFACT_ROOT` on a persistent, encrypted volume.
- [ ] Review upload, storage, record, and character limits for the host's memory and disk.
- [ ] Back up database and artifacts on a schedule; run `verify` and test `restore` regularly.
- [ ] Restrict backup storage access; backups are not encrypted by Genesis.
- [ ] Add a Content-Security-Policy for the SPA at the static host or proxy.
- [ ] Add proxy-level rate limits; plan a shared throttle store before multiple API workers (login, pairing, and heartbeat limiters are in-process).
- [ ] Use HTTPS for the Genesis URL configured in the Colab/remote agent; confirm `GENESIS_ALLOWED_ORIGINS` and `GENESIS_ALLOWED_HOSTS` match the public host.
- [ ] Review `GENESIS_COMPUTE_HEARTBEAT_TIMEOUT_SECONDS`, `GENESIS_AGENT_TOKEN_TTL_MINUTES`, `GENESIS_PAIRING_CODE_TTL_MINUTES`, and pairing limits for the deployment.
- [ ] Review `GENESIS_MAX_TOKENIZER_FILE_BYTES`; leave `GENESIS_UNEXUS_SOURCE_DIR` empty or point it at an authorized **read-only** directory containing original uNexus files.
- [ ] Ensure GPU Watcher remains monitoring-only; do not expose any future job-execution endpoint without explicit authorization and signed assignments.
- [ ] Monitor logs and disk usage; set log retention limits.
- [ ] Keep the owner password strong and unique; change it after any suspected leak.
- [ ] Run the checks in section 7 on the release commit.

## 6. Reverse proxy and SPA Content-Security-Policy example (Caddy)

The frontend is a static Vite build (`frontend/dist`). The API runs on `127.0.0.1:8000` and
the browser talks to `/api/v1` on the same origin. This example is a starting point and was not
executed during the local review. The CSP allows inline styles because the interface uses a few
inline style attributes; tighten it if those are removed.

```caddyfile
genesis.example.com {
    encode zstd gzip

    handle /api/* {
        reverse_proxy 127.0.0.1:8000
    }

    handle {
        root * /srv/genesis/frontend/dist
        try_files {path} /index.html
        file_server

        header {
            Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
            X-Content-Type-Options "nosniff"
            X-Frame-Options "DENY"
            Referrer-Policy "no-referrer"
            Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=()"
            Strict-Transport-Security "max-age=31536000; includeSubDomains"
        }
    }
}
```

Notes:

- Caddy obtains and renews TLS certificates automatically for the real domain.
- Do not cache `/api/*` responses; the API sends `Cache-Control: no-store`.
- The app does not read `X-Forwarded-For` yet. Until trusted-proxy handling is added, limits
  that key on client IP see the proxy address.
- The Vite development server (`npm run dev`) and its proxy are for local use only.

## 7. Release checks

```bash
# Backend (SQLite; PostgreSQL tests skip unless GENESIS_TEST_POSTGRES_URL is set)
cd backend
uv run --no-sync pytest -q -p no:cacheprovider -o addopts=""

# M7 import tests only
uv run --no-sync pytest -q -p no:cacheprovider -o addopts="" tests/test_m7_imports.py

# Schema drift check against a migrated database (M7 head: 0011_source_imports)
GENESIS_DATABASE_URL="sqlite:///./data/genesis.db" uv run --no-sync alembic check
uv run --no-sync alembic upgrade head
uv run --no-sync alembic downgrade 0010_worker_orchestration
uv run --no-sync alembic upgrade head

# Frontend type check and production build
cd ../frontend
npm run build
```

For PostgreSQL verification, point `GENESIS_TEST_POSTGRES_URL` at a dedicated throwaway database
and run `uv run pytest tests/test_postgres.py`. That test runs the API flow against real
PostgreSQL and exercises `pg_dump`/`pg_restore` backup and restore.

### M6 Worker System security

- **Enrollment:** owner registers a worker; API returns a one-time enrollment token (`gcg_wkr_enroll_...`)
  stored only as SHA-256 hash with expiry. Enrollment validates the capabilities payload strictly
  (unknown fields, invalid bounds, inconsistent precision/CUDA claims, GPU available while CUDA is
  unavailable are rejected) and consumes the token atomically. Reuse, expiry, disabled/revoked
  workers, and wrong tokens return 401; enrollment is rate-limited per client key (429 with
  Retry-After). Issued worker tokens (`gcg_wkr_...`) are stored hashed, expire, rotate with
  previous-token revocation, and are rate-limited. Tokens are never returned by owner worker list/
  detail endpoints and are not logged.
- **Authorization:** worker bearer endpoints act only on the authenticated worker (`/workers/me`,
  `/heartbeat`, `/me/rotate`, `/me/offline`); a worker can only report/claim jobs assigned to its
  owner and itself. Jobs, artifacts, checkpoints, events, workers, experiments, and evaluations are
  owner-scoped; cross-owner access returns 404 or an empty owner-filtered collection (experiment
  filter on evaluations returns 404). Workers execute only validated Genesis job definitions and
  never accept arbitrary commands or paths from the frontend.
- **Scheduling and leases:** owner fairness limit, per-worker capacity, fresh-heartbeat requirement,
  compatibility checks, and reservations prevent overload and incompatible placement. Atomic claims
  plus fencing tokens block duplicate execution and stale writes to state, metrics, and checkpoints.
  Expired leases become `interrupted`; auto-recovery refuses weights-only/unverified checkpoints.
  Worker maintenance actions require session + CSRF and are audited.
- **WebSocket:** session-cookie authentication before any stream data (close 4401); owner-scoped
  cursor queries; filter validation; JSON message schema checks; message rate limiting (close
  4429); heartbeat; connection cleanup. The stream never replaces persistent REST storage and sends
  no secrets.
- **Limits:** per-process rate limiters; remote workers need shared database/artifact access;
  worker-reported hardware is validated structurally but cannot be cryptographically attested.
