# Changelog

## 0.9.0 — Usable Platform Release (2026-12-26)

Pre-1.0.0 release focused on making Genesis usable, secure, documented, and connectable to
external infrastructure.

### Accounts and access
- Full account platform: open registration after owner setup (`GENESIS_REGISTRATION_ENABLED`),
  login, logout, password recovery, password change, email verification when email delivery is
  configured, active sessions list, revoke one/others, JSON data export (`genesis.account-export.v1`),
  and password-confirmed account deletion with artifact cleanup.
- Email delivery modes `disabled`, `console` (local only; rejected in production), and `smtp`.
  Recovery/verification tokens are one-time, expiring, and stored as SHA-256 hashes.
- Owner role promotes the oldest remaining account on deletion. New `AuthToken` table and
  session metadata columns via migration `0012_accounts_platform`.

### System, hardware, and onboarding
- Real local hardware endpoint `/api/v1/system/hardware`: CPU cores/model, RAM, disk, PyTorch,
  CUDA, GPU name/VRAM/usage/driver/compute capability, and FP16/BF16 capabilities. Missing
  values stay null; no GPU or VRAM is simulated.
- Real diagnostics endpoint `/api/v1/system/diagnostics`: database, storage, local hardware,
  email, registration, workers, compute, security.
- Setup & System page (`/system`, `/onboarding`) with verified checklist and first-run banner.

### Learning and UI
- Help Center (`/help`) with search, categories, glossary, FAQ, troubleshooting, and guides
  covering every major function with the 12 required explanation points.
- Help tooltips on training parameters in the job modal, including gradient accumulation with
  a numeric example.
- Real Checkpoints page (`/checkpoints`), refreshed Overview data (active jobs, verified
  checkpoints, experiments), and v0.9.0 navigation/version labels.

### Integrations and distribution
- Desktop client (`desktop/`) built with Electron: server URL and connection check, hardened
  remote UI window, optional local hardware agent, logs, and packaged Windows installer and
  portable targets. No public download is claimed.
- Deployment assets in `deploy/`: production env template, Dockerfile, docker-compose, Caddyfile,
  systemd units, install/backup/restore scripts.
- New documentation: `docs/DEPLOYMENT.md`, `docs/PRIVACY.md`, `docs/API.md`, `docs/COLAB.md`,
  `docs/DESKTOP.md`.
- Non-destructive `panelcosasservidor` v1 integration: Genesis tab, read-only status check,
  genesis* config keys, and a self-contained `genesis/` deployment folder.

### Deployment update (GitHub + PostgreSQL, no domain)
- **PostgreSQL in production:** production settings reject SQLite (`GENESIS_DATABASE_URL` must be
  PostgreSQL). Installer, Docker Compose, systemd units, backup/restore scripts and docs now use
  PostgreSQL. Added `database_dialect` to `/api/v1/health`. Fixed migrations 0006–0008 so
  `batch_alter_table` only recreates tables on SQLite and uses native ALTER TABLE on PostgreSQL;
  `tests/test_postgres.py` (4 tests: API flow, backup/restore, M5 checkpoints, M6 orchestration)
  passed against PostgreSQL 16.2.
- **One-command install from GitHub:** `deploy/scripts/install.sh` can be piped with `curl` on
  Debian/Ubuntu; it clones/updates `/opt/genesis` from
  `https://github.com/redredtidxd/GCG-Genesis.git`, installs PostgreSQL + Python/Node, builds
  the frontend, runs migrations and creates `genesis-api` and `genesis-worker`.
- **No domain/TLS required:** the API serves the built frontend (`GENESIS_FRONTEND_DIR`) on
  HTTP port `8090` by IP. Explicit `GENESIS_ALLOW_INSECURE_HTTP=true` permits
  `GENESIS_COOKIE_SECURE=false` in production for this mode. Desktop client accepts HTTP URLs.
- **panelcosasservidor v1:** Genesis tab shows a clickable link (automatic `http://host:port`
  when the URL field is empty), a port setting (default `8090`), and the copyable one-command
  installer. It also includes **Subir a GitHub** for the local Genesis repository,
  **Actualizar desde GitHub** using the server installer over SSH, **Encender/Apagar/Reiniciar**,
  **Ver logs** and **Ver versión** for `genesis-api` and `genesis-worker`, plus
  `genesisLocalRepoPath` in the panel config.
- **Installer Python 3.11 fix (Ubuntu 22.04):** installs `python3.11` and `python3.11-venv`
  explicitly (adds the deadsnakes PPA when the repositories do not provide them), defines
  `PYTHON_BIN=python3.11`, checks `>= 3.11` before continuing, and uses that interpreter for
  the virtualenv, dependencies and Alembic. An existing `.venv` created with Python 3.10 is
  rebuilt with 3.11. Re-runs preserve `/etc/genesis/genesis.env`, the PostgreSQL database and
  its data, and do not duplicate users or roles. The system default `python3` is unchanged.
  The systemd units run `.venv/bin/python -m alembic`, `-m uvicorn` and `-m app.worker.worker`,
  and the installer verifies the venv, migrations, PostgreSQL health and both active services.
- **Docker Compose** now runs PostgreSQL 16 + API/UI + worker without Caddy/domain; Caddyfile is
  optional. Backup/restore scripts use the backend virtualenv and PostgreSQL tools.

### Known limits
- Google Colab connection is monitoring-only (official user-initiated agent). Automatic job
  execution on Colab is not implemented.
- Docker deployment and running the installer on a real remote server were not verified in the
  delivery environment (no Docker or remote host). PostgreSQL integration tests are run against a
  temporary local PostgreSQL server when `GENESIS_TEST_POSTGRES_URL` is set. CUDA execution, a
  real domain/HTTPS setup, and a real Colab runtime were not available for verification.
- Windows installers are unsigned unless you provide a code-signing certificate.

## 0.7.0 — Phase 3 through M7

Model initialization, Tokenizer Manager, Dataset Pipeline, real Training Engine, Checkpoint
Manager, Worker System & Compute Orchestration, uNexus Importer, GPU Watcher, experiments,
evaluations, live WebSocket events, and Tutorial center. 175 tests passed, 6 skipped.
