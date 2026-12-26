# GCG Genesis v0.9.0 — API overview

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

## Health and system

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | none | Real health: service, version, database status |
| GET | `/status` | public | Minimal public service status: available, service, version |
| GET | `/system/hardware` | admin/owner | Real local hardware: CPU, RAM, disk, PyTorch, CUDA, GPUs, capabilities |
| GET | `/system/diagnostics` | admin/owner | Real configuration checks: database, storage, local hardware, email, registration, workers, compute, security |
| GET | `/system/security` | admin/owner | Production security diagnosis: HTTPS, Secure cookies, docs exposure, admin endpoints, sensitive exposure, production config, CSRF/session controls |
| GET | `/admin/users` | owner | List accounts and roles |
| PATCH | `/admin/users/{id}/role` | owner + CSRF | Set an account role to `user` or `admin` (owner role cannot be reassigned) |
| GET | `/integrations/google-drive/status` | session | Drive OAuth configuration, redirect URI, HTTPS requirement, connection state |
| POST | `/integrations/google-drive/connect` | session + CSRF | Create OAuth authorization URL (PKCE, `drive.file` scope) |
| GET | `/integrations/google-drive/callback` | session | OAuth callback; redirects to `/google-drive?connected=1` or `?drive_error=<code>` |
| POST | `/integrations/google-drive/disconnect` | session + CSRF | Revoke tokens and delete stored credentials |
| GET | `/integrations/google-drive/files` | session | Browse folders, search, filter by kind, read format and import status |
| GET | `/integrations/google-drive/imports` | session | List Drive import records and Genesis resources |
| POST | `/integrations/google-drive/import` | session + CSRF | Download a Drive model file into artifact storage or import a `genesis.model.v1` JSON into Model Studio |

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
| Training | `GET/POST /training/jobs`, `GET /training/capabilities`, `POST /training/jobs/{id}/start`, `/cancel`, `/retry`, `/resume`, `/checkpoints` | Real PyTorch worker execution; jobs start only when requested |
| Metrics | `GET /training/jobs/{id}/metrics`, `/errors`, `/events` | Real stored metrics and explicit errors |
| Checkpoints | `GET /training/checkpoints`, `GET /training/checkpoints/{id}`, `POST /verify`, `/pin`, `/resume`, `DELETE` (with `confirm=true`), `GET /training/checkpoints/storage` | Full resumable vs weights-only; checksum verification |
| Experiments | `GET/POST /experiments`, `GET /experiments/{id}`, `/compare` | Group and compare runs |
| Evaluations | `GET/POST /evaluations`, `POST /evaluations/{id}/start` | Forward-pass evaluation without updating weights |

## Workers, scheduler, compute

| Group | Main paths | Notes |
| --- | --- | --- |
| Workers | `GET/POST /workers`, `POST /workers/{id}/enrollment-tokens`, `/rotate`, `/revoke`, `/disable`, `/enable`, `/drain`, `/maintenance/end`, `GET /workers/{id}/events` | Hashed credentials, one-time enrollment, heartbeat leases |
| Scheduler | `GET /scheduler/status`, `POST /scheduler/reconcile` | Real queue/worker state and explicit reasons |
| Compute / GPU Watcher | `GET/POST /compute/environments`, `POST /compute/environments/{id}/pairing-codes`, `GET /compute/summary`, `POST /compute/agent/pair`, `/heartbeat`, `/disconnect` | Agents report real hardware; availability rules are strict |
| WebSocket | `/ws/events` | Session-authenticated event stream with replay/heartbeat/rate limit |

## Import Manager and uNexus

`POST /imports/scan`, `POST /imports/preview`, `POST /imports/execute`, `GET /imports/{id}`,
`POST /imports/{id}/verify`, `GET /imports/{id}/report`, and the read-only
`GET /unexus/project` view. Sources are opened read-only; unsafe pickle checkpoints are
never deserialized.

## Local operations

```bash
cd backend
python -m app.ops.backup backup --output backups
python -m app.ops.backup verify backups/genesis-backup-YYYYMMDD-HHMMSS
python -m app.ops.backup restore backups/genesis-backup-YYYYMMDD-HHMMSS --force
```

See `README.md` for worker commands and `docs/SECURITY.md` for security details.
