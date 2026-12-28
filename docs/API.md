# GCG Genesis v0.9.1 — API overview

Base URL: `https://your-genesis-host/api/v1` (local: `http://127.0.0.1:8000/api/v1`).
OpenAPI docs are available at `/api/v1/docs` in development; production hides docs
unless `GENESIS_EXPOSE_DOCS=true`.

## Conventions

- JSON request and response bodies. Unknown fields are rejected in validated configs.
- Auth uses the `genesis_session` HttpOnly cookie. State-changing browser requests need
  the `X-CSRF-Token` header (returned by setup/login and exposed through `/auth/me` as
  `csrf_token`), plus an allowed `Origin`.
- Errors use `{"error": {"code": "...", "message": "...", "fields": [...]}}`.
- All resources are owner-scoped. Cross-account access returns 404.
- Timestamps are UTC ISO-8601. Lists use `limit`/`offset` and return `total`.

## Rate limiting

Requests are counted in separate buckets (`api`, `upload`, `auth`, `oauth`, `public`, `agent`).
API and upload buckets use a hash of the session cookie (falling back to client IP); the
`agent` bucket uses a hash of the bearer token; `auth`, `oauth`, and `public` use client IP.
`/health` is exempt. A rejected request returns HTTP 429 with the standard error envelope
(`rate_limited`), `Retry-After`, `X-RateLimit-Bucket`, and `X-Request-ID`; CORS exposes
`Retry-After`. Heartbeats (`/compute/agent/*`, `/workers/heartbeat`, `/workers/me/*`) never
consume the general API allowance. When `GENESIS_REDIS_URL` is configured and reachable,
counters are shared across API processes; otherwise each process uses its in-memory counter.

## Health and system

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | Real health: service, version, database status |
| GET | `/status` | public | Minimal public service status: available, service, version |
| GET | `/system/hardware` | admin/owner | Admin-only operator diagnostics for the hosting process (CPU, RAM, disk, PyTorch, CUDA, GPUs). The web UI never presents these values as the user's device; user hardware comes from browser hints and connected Workers/GPU Watcher agents. |
| GET | `/system/diagnostics` | admin/owner | Configuration checks: database, storage, backend runtime, email, registration, workers, compute, security |
| GET | `/system/security` | admin/owner | Production security diagnosis: HTTPS, Secure cookies, docs exposure, admin endpoints, sensitive exposure, production config, CSRF/session controls |
| GET | `/admin/users` | owner | List accounts and roles |
| PATCH | `/admin/users/{id}/role` | owner + CSRF | Set an account role to `user` or `admin` (owner role cannot be reassigned) |
| GET | `/integrations/google-drive/status` | session | Drive OAuth configuration, requested read-only scope, redirect URI, HTTPS requirement, connection state |
| GET | `/compute/agent/script/gpu_watcher_agent.py` | none | Download the public GPU Watcher agent script |
| GET | `/compute/agent/notebook/colab_genesis_agent.ipynb` | none | Download the public GPU Watcher notebook for Colab or Kaggle |
| POST | `/integrations/google-drive/connect` | session + CSRF | Create OAuth authorization URL (PKCE, read-only `drive.readonly` scope) |
| GET | `/integrations/google-drive/callback` | session | OAuth callback; redirects to `/google-drive?connected=1` or `?drive_error=<code>` |
| POST | `/integrations/google-drive/disconnect` | session + CSRF | Revoke tokens and delete stored credentials |
| GET | `/integrations/google-drive/files` | session | Browse folders, search, filter by kind, read format and import status |
| GET | `/integrations/google-drive/imports` | session | List Drive import records and Genesis resources |
| POST | `/integrations/google-drive/import` | session + CSRF | Download a Drive model file into artifact storage, import a `genesis.model.v1` JSON into Model Studio, or import `.jsonl/.ndjson/.csv/.txt` as a dataset version when `dataset_id` is provided |
| GET | `/compute/agent/datasets` | agent bearer | List dataset versions owned by the account that paired the GPU Watcher agent |
| GET | `/compute/agent/datasets/{id}/download` | agent bearer | Download one owner-authorized dataset version (`?version_id=`) into the agent runtime |

## Accounts and auth

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/auth/state` | none | Whether setup is required, registration enabled, verification required |
| POST | `/auth/setup` | none (first run only) | Create the workspace owner; no default password |
| POST | `/auth/login` | none | Sign in (throttled); returns CSRF token and user |
| POST | `/auth/logout` | session + CSRF | End current session |
| POST | `/auth/register` | none (if enabled) | Register a `member` account; isolated data |
| POST | `/auth/forgot-password` | none (throttled) | Request a one-time reset link; generic response |
| POST | `/auth/reset-password` | none | Set a new password; revokes all sessions |
| POST | `/auth/verify-email` | none | Verify email with a one-time token |
| POST | `/auth/resend-verification` | none (throttled) | Send a new verification email |
| POST | `/auth/change-password` | session + CSRF | Change password; revokes other sessions |
| GET | `/auth/me` | session | Current user, CSRF token, auth state |
| PATCH | `/auth/me` | session + CSRF | Update profile name |
| GET | `/auth/sessions` | session | Active sessions with current flag |
| POST | `/auth/sessions/revoke-others` | session + CSRF | Revoke all other sessions |
| DELETE | `/auth/sessions/{id}` | session + CSRF | Revoke one session |
| GET | `/auth/account/export` | session | Owner-scoped JSON export (`genesis.account-export.v1`) |
| POST | `/auth/account/delete` | session + CSRF | Delete account (password + confirmation required) |

When `email_delivery=console` and the environment is not production, register and
forgot-password responses include `dev_verification_token` / `dev_token` for local tests.
Production rejects `console` at configuration time.

## Projects, models, tokenizers, datasets

| Group | Main paths | Notes |
| --- | --- | --- |
| Projects | `GET/POST /projects`, `GET/PATCH/DELETE /projects/{id}` | Owner-scoped; archived projects are read-only for new work |
| Models | `GET/POST /models`, `GET/PATCH /models/{id}`, `POST /models/{id}/versions`, `GET /model-initializations` | Series U/D/N/custom, immutable architecture versions, real tensor initialization |
| Tokenizers | `GET/POST /tokenizers`, `POST /tokenizers/train`, `POST /tokenizers/import`, `GET /tokenizers/{id}` | BPE/WordPiece/Unigram, immutable versions |
| Datasets | `GET/POST /datasets`, `POST /datasets/{id}/versions`, `POST /datasets/{id}/versions/{versionId}/pipeline-runs`, `GET /dataset-pipeline-runs/{id}` | Immutable versions, deterministic splits, verified JSONL artifacts |

## Training, checkpoints, evaluations, experiments

| Group | Main paths | Notes |
| --- | --- | --- |
| Training | `GET/POST /training/jobs`, `GET /training/capabilities`, `POST /training/jobs/{id}/start`, `/cancel`, `/retry`, `/resume`, `/checkpoints` | Real PyTorch worker execution; jobs start only when requested. `/training/capabilities` returns host hardware/runtime only to admin/owner; regular users receive `hardware: null`, `torch_installed: null`, `cuda_available: null` and use their own workers for hardware details. |
| Metrics | `GET /training/jobs/{id}/metrics`, `/errors`, `/events` | Real stored metrics and explicit errors |
| Checkpoints | `GET /training/checkpoints`, `GET /training/checkpoints/{id}`, `POST /verify`, `/pin`, `/resume`, `DELETE` (with `confirm=true`), `GET /training/checkpoints/storage` | Full resumable vs weights-only; checksum verification |
| Experiments | `GET/POST /experiments`, `GET /experiments/{id}`, `/compare` | Group and compare runs |
| Evaluations | `GET/POST /evaluations`, `POST /evaluations/{id}/start` | Forward-pass evaluation without updating weights |

## Workers, scheduler, compute

| Group | Main paths | Notes |
| --- | --- | --- |
| Workers | `GET/POST /workers`, `POST /workers/{id}/enrollment-tokens`, `/rotate`, `/revoke`, `/disable`, `/enable`, `/drain`, `/maintenance/end`, `GET /workers/{id}/events` | Hashed credentials, one-time enrollment, heartbeat leases |
| Scheduler | `GET /scheduler/status`, `POST /scheduler/reconcile` | Real queue/worker state and explicit reasons |
| Compute / GPU Watcher | `GET/POST /compute/environments`, `POST /compute/environments/{id}/pairing-codes`, `GET /compute/summary`, `POST /compute/agent/pair`, `/heartbeat`, `/disconnect`, `GET /compute/agent/datasets`, `GET /compute/agent/datasets/{id}/download` | Agents report real hardware; availability rules are strict; dataset access is owner-scoped |
| WebSocket | `/ws/events` | Session-authenticated event stream with replay/heartbeat/rate limit |
| Compute Agent release catalog | `GET /agent/releases/latest`, `GET /agent/download/{key}` | Release version, tag, requirements, changelog, notes, OS support, and per-asset availability, SHA-256, size, download URL, and GitHub release URL |
| Remote compute jobs (M5.1) | `GET/POST /workers`, `POST /workers/{id}/pairing-code`, `GET /workers/compatibility`, `GET/POST /workers/{id}/remote-jobs`, `POST /workers/{id}/remote-jobs/{jobId}/cancel`, `GET /workers/{id}/events`, `GET /workers/{id}/jobs`, `POST /workers/{id}/rotate-credentials`, `POST /workers/{id}/enable`, `/disable`, `/drain`, `/revoke` | One-time pairing codes, hashed worker credentials, real hardware compatibility checks, and allowlisted isolated jobs (`hardware_test`, `training_smoke`) |

### Compute Agent release catalog and remote compute jobs

Release endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/agent/releases/latest` | Release version, tag, requirements, changelog, notes, OS support, and per-asset availability, SHA-256, size, download URL, and GitHub release URL. |
| GET | `/agent/download/{key}` | Download an installed artifact. Sets `X-Checksum-SHA256` and `X-Agent-Artifact`. Returns 404 when the asset is not installed. |

Remote compute job endpoints (owner session; writes need CSRF):

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/workers` | List owner-scoped registered workers |
| POST | `/workers` | Register a worker; returns a one-time enrollment token |
| GET | `/workers/compatibility` | List workers with RAM, VRAM, PyTorch, and CUDA compatibility reasons |
| POST | `/workers/{id}/pairing-code` | Issue a single-use, expiring pairing code for a pending or offline worker |
| GET | `/workers/{id}` | Read worker hardware, capabilities, utilization, and availability |
| GET | `/workers/{id}/remote-jobs` | List isolated jobs sent to the worker |
| POST | `/workers/{id}/remote-jobs` | Create one isolated job (`hardware_test` or `training_smoke`) |
| GET | `/workers/{id}/remote-jobs/{jobId}` | Read one isolated job, progress, and result |
| POST | `/workers/{id}/remote-jobs/{jobId}/cancel` | Cancel a queued job or request cancellation of a running one |
| GET | `/workers/{id}/events` | Worker event history |
| GET | `/workers/{id}/jobs` | List training jobs assigned to the worker |
| POST | `/workers/{id}/rotate-credentials` | Rotate a worker credential; previous tokens are revoked |
| POST | `/workers/{id}/enable` | Enable a worker and clear maintenance mode |
| POST | `/workers/{id}/disable` | Disable a worker so it receives no new jobs |
| POST | `/workers/{id}/drain` | Put a worker in drain/maintenance mode |
| POST | `/workers/{id}/revoke` | Revoke a worker and all of its credentials |

Worker-authenticated protocol endpoints (bearer worker token):

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/workers/enroll` | Exchange a one-time enrollment token for a worker credential |
| GET | `/workers/me` | Read the authenticated worker record |
| POST | `/workers/heartbeat` | Report utilization and the current task for the worker |
| POST | `/workers/me/rotate` | Worker self-service credential rotation |
| POST | `/workers/me/offline` | Report a graceful worker shutdown |
| GET | `/workers/me/jobs/next` | Claim the next owner-authorized isolated job |
| POST | `/workers/me/jobs/{id}/progress` | Report bounded progress for a running isolated job |
| POST | `/workers/me/jobs/{id}/result` | Submit the validated result for a finished isolated job |

## Import Manager and uNexus

`POST /imports/scan`, `POST /imports/preview`, `POST /imports/execute`, `GET /imports/{id}`,
`POST /imports/{id}/verify`, `GET /imports/{id}/report`, and the read-only
`GET /unexus/project` view. Sources are opened read-only; unsafe pickle checkpoints are
never deserialized. A regular user may only scan `GENESIS_UNEXUS_SOURCE_DIR` or paths inside it;
an arbitrary server `source_path` is admin/owner-only when no source root is configured, and must
stay inside the configured root when one exists (HTTP 403 `source_path_not_allowed` otherwise).

## Local operations

```bash
cd backend
python -m app.ops.backup backup --output backups
python -m app.ops.backup verify backups/genesis-backup-YYYYMMDD-HHMMSS
python -m app.ops.backup restore backups/genesis-backup-YYYYMMDD-HHMMSS --force
```

See `README.md` for worker commands and `docs/SECURITY.md` for security details.

## Owner admin console (`/admin/console`)

These endpoints are **not** part of the workspace account API. They use the separate
`gcg_admin_session` cookie (HttpOnly, SameSite=Strict, Secure in production), the
`X-CSRF-Token` header for unsafe methods, HTTPS enforcement in production and persistent
lockout. Anonymous and workspace-session requests receive 401 `admin_not_authenticated`.

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/admin/console/auth/state` | none | Initialization flag, admin session state, HTTPS requirement |
| POST | `/admin/console/auth/login` | none (throttled/locked) | Password + TOTP code (or recovery code) |
| POST | `/admin/console/auth/logout` | admin + CSRF | Revoke current admin session |
| GET | `/admin/console/overview` | admin | Services, counts, alerts, readiness summary |
| GET | `/admin/console/users` | admin | List workspace accounts with status and session count |
| POST | `/admin/console/users/{id}/suspend` | admin + CSRF | Suspend account (reason + `confirm: true`), revoke sessions |
| POST | `/admin/console/users/{id}/reactivate` | admin + CSRF | Reactivate account (`confirm: true`) |
| GET | `/admin/console/infrastructure` | admin | Services, host resources, workers, agents, tasks |
| GET | `/admin/console/models` | admin | Models, training counts, recent trainings, workers |
| GET | `/admin/console/system` | admin | Non-secret config, services, integrations, filtered logs |
| GET | `/admin/console/security` | admin | Admin sessions, events, failed attempts, security config |
| POST | `/admin/console/security/sessions/{id}/revoke` | admin + CSRF | Revoke one admin session |
| POST | `/admin/console/security/sessions/revoke-others` | admin + CSRF | Revoke all other admin sessions |
| GET | `/admin/console/readiness` | admin | Production Readiness checks and setup guides |
| POST | `/admin/console/readiness/test-email` | admin + CSRF | Send a real SMTP test email (`confirm: true`) |
| GET | `/admin/console/maintenance` | admin | Update check, backups, artifacts, commands |
| POST | `/admin/console/maintenance/integrity-check` | admin + CSRF | Read-only DB + artifact SHA-256 verification |

Initialization and recovery are CLI-only (`python -m app.admin_cli init|recover|status`); see
`docs/ADMIN_CONSOLE.md`. No default credentials exist.
