# Changelog

## v0.9.1 — audit, recovery and production hardening (2026-12-27)

- **Owner and account recovery:** `python -m app.admin_cli reset-owner|reset-user`, single-use admin-console reset links, forced password change on next sign-in (migration `0016_recovery_hardening`), session and token revocation, password-changed notification email and audit events. No universal password. See `docs/RECOVERY.md`.
- **Rate limiting:** shared Redis backend (stdlib client, in-memory fallback) for login, registration, recovery, admin login, workers, API requests and uploads; readiness reports `ok` only when Redis answers.
- **Backups:** AES-256-GCM encrypted archives + SHA-256 checksum, retention (`GENESIS_BACKUP_RETENTION_COUNT`), off-site command hook, daily `genesis-backup.timer`, encrypted restore support. Existing backups are kept until rotation.
- **Logs:** rotating JSON application logs (`GENESIS_LOG_DIR`) with secret/token redaction; admin log viewer works without journald permissions.
- **Workers:** env-based `GENESIS_WORKER_API_URL` / `GENESIS_WORKER_TOKEN`, HTTPS enforced for public hosts, unit stops restarting without credentials, online status requires fresh heartbeat.
- **Production Readiness:** SMTP is ok only after a successful test email; Google OAuth requires a real connection; workers use fresh heartbeats; agents validate `agent/release.json` artifacts and SHA-256; backups report encryption; rate limiting reports Redis. Update check ignores `agent-v*` tags.
- **Compute Agent distribution:** `deploy/scripts/publish-agent-dist.sh` publishes manifest artifacts + `SHA256SUMS` and fetches official CI packages when absent.
- **Installer / env example:** Redis, log dir, worker URL/token, backup key/retention, agent dist dir and backup timer; local worker stays stopped when no token is set.

## v0.9.1 — HTTPS, owner admin console and Production Readiness (2026-12-27)

- **Version:** maintenance bump `0.9.0` → `0.9.1` (pre-1.0.0 line kept; no 1.0.0).
- **Private owner admin console (`/admin`):** completely separate from workspace accounts. New tables `admin_accounts`, `admin_sessions`, `admin_security_events` (migration `0015_admin_console`, reversible). Argon2id admin password, mandatory TOTP (RFC 6238, replay-protected), 10 single-use recovery codes (hashed), TOTP secret encrypted with a server-side Fernet key file (0600), separate `gcg_admin_session` cookie (HttpOnly, SameSite=Strict, Secure), CSRF on every mutation, HTTPS required in production/secure-cookie mode, 30 min idle expiry, max session lifetime, session revocation, persistent lockout plus per-IP throttle, and append-only admin security events. No default account, no secrets in Git, authorization enforced only in the backend.
- **CLI initialization and recovery:** `python -m app.admin_cli --env-file /etc/genesis/genesis.env init|recover|status` (run from `/opt/genesis/backend`). `init` refuses to run twice; `recover` resets password/TOTP/recovery codes and revokes all admin sessions.
- **Admin sections:** Overview, Usuarios (search, status, suspend/reactivate with reason + confirmation, audited; suspended users lose sessions and cannot sign in), Infraestructura (API, PostgreSQL, Caddy, worker service, HTTPS connectivity, host CPU/RAM/disk/GPU, workers, agents, tasks), Modelos y entrenamiento, Sistema (non-secret config, integrations, filtered/redacted logs, real SMTP test email), Seguridad (sessions, failed attempts, lockout, events, config), Mantenimiento (read-only GitHub update check, backup list, read-only integrity verification with SHA-256, exact commands) and Production Readiness.
- **Production Readiness:** 22 checks (domain, HTTPS, live TLS certificate and HTTPS health probe, secure cookies, CORS, allowed hosts, PostgreSQL, Alembic head, API, systemd services, workers, agents, SMTP, Google OAuth/Drive, backups, storage, permissions, environment variables, admin console, session security, rate limiting, file integrity, production config) with status (`ok`, `warning`, `error`, `not_configured`, `manual`, `unverifiable`), meaning, importance, what is missing, how to fix it, exact commands and SSH/manual/credentials flags. Step-by-step guides for admin console, Caddy HTTPS, Google Drive, SMTP, workers/agents over HTTPS, backups and admin recovery.
- **HTTPS production:** Caddy reference config updated to `genesis-gcg.duckdns.org` → `127.0.0.1:8090`; stale Nginx template removed and docs now use Caddy only. Verified live: `https://genesis-gcg.duckdns.org` returns HTTP/2 200 with CSP, HSTS, X-Frame-Options and `Via: 1.1 Caddy`; `/api/v1/health` returns `status: ok`; `/api/v1/docs` returns 404. WebSockets use the same HTTPS origin (`wss://<host>/api/v1/ws/events`).
- **Docs:** new `docs/ADMIN_CONSOLE.md` (access, initialization, recovery, protections, sections) and `docs/PRODUCTION_READINESS.md`; updated `README.md`, `CHANGELOG.md`, `docs/DEPLOYMENT.md`, `docs/API.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY_AUDIT.md`.
- **Tests:** new `backend/tests/test_admin_console.py` (20 tests): TOTP/recovery/password policy, hashed/encrypted storage, anonymous and workspace-owner denial, CSRF, TOTP replay, single-use recovery code, lockout, idle expiry, session revocation, HTTPS enforcement, suspend/reactivate with session invalidation, readiness checks/guides without secret leakage, system/infrastructure/models/maintenance/integrity, security headers, recovery rotation. Full backend suite: **232+ passed, 6 skipped**; frontend `npm run build` passes; migration `0015` tested `upgrade → downgrade 0014 → upgrade` on SQLite.

## Security, privacy and product hardening audit (2026-12-27)

- **Host hardware privacy:** `GET /api/v1/training/capabilities` no longer returns host CPU/GPU/PyTorch/CUDA details, `torch_installed` or `cuda_available` to regular users (`null` and an explanatory note instead). Admins/owners keep the operator view; regular users see hardware from their own workers. The Setup & System and Training pages show browser hints, the user's Workers and GPU Watcher environments only.
- **Server path restriction:** `POST /api/v1/imports/scan` rejects arbitrary server `source_path` for regular users (HTTP 403 `source_path_not_allowed`). Users can scan the configured `GENESIS_UNEXUS_SOURCE_DIR` or paths inside it; when a root is configured, supplied paths must stay inside it for everyone.
- **WebSocket and headers:** `/api/v1/ws/events` validates the `Origin` header (closes 4403 for cross-site origins), and the served single-page app now receives a restrictive Content-Security-Policy alongside the API security headers.
- **Docker:** uvicorn trusts proxy headers only from `127.0.0.1` by default instead of `*`.
- **Desktop download:** new `/download` page (sidebar, Overview, Settings, Setup & System, GPU Watcher, Workers) with automatic Windows/Linux OS detection, explicit unsupported-platform message, and a plain-language privacy/control explanation. The desktop app remains optional.
- **Documentation:** expanded `docs/SECURITY_AUDIT.md` (findings F1-F12, evidence, remaining risks), new `docs/REDAI_WEB_INTEGRATION.md` (future architecture only, no endpoints implemented), the Caddy reference `deploy/Caddyfile` (the temporary Nginx example was removed in v0.9.1), expanded HTTPS/Google Drive/on-server verification steps in `docs/DEPLOYMENT.md`, and hardware-category privacy notes in `docs/PRIVACY.md` and `docs/API.md`.
- **Tests:** new `backend/tests/test_audit_hardening.py` covers hardware privacy, source-path restriction, WebSocket origin rejection and cross-account isolation; frontend build still passes.

## Interactive tutorial and onboarding overhaul (2026-12-27)

### Start-from-the-beginning onboarding
- New **Start from the beginning** onboarding lesson with a prominent entry point on the Tutorial page, an onboarding card in the Overview header and first-run banner, and a permanent sidebar shortcut.
- The onboarding guide walks from an empty workspace to a real result: Overview and navigation, project creation, model registration, immutable architecture versions, dataset creation and version import, samples and splits, tokenizer training, tokenizer linking, dataset pipeline artifacts, connecting a computer with Genesis Compute Agent, queueing and starting training, checkpoints and resume, evaluations and experiments, Scheduler, Import Manager, uNexus, Google Drive, GPU Watcher, Notifications, Setup & System, Settings, and Help Center.

### More lessons and fully interactive catalog
- Tutorial catalog expanded to **56 available lessons** across seven categories. Every previously planned lesson (training strategies, configurations, metrics, checkpoints, recovery, experiments, run comparison, latest/best checkpoints) is now available and describes the real implemented features; `PLANNED_LESSON_IDS` is empty and the API still rejects newly planned lesson ids with 409 if any are added later.
- New lessons for dataset pipeline preparation, tokenizer training and import, model-tokenizer links and readiness, Scheduler passes, Evaluations, Import Manager and read-only source imports, the uNexus project view, GPU Watcher environments, Notifications and preferences, Setup & System diagnostics, and Help Center troubleshooting.
- Every lesson now ships with a guided interactive mode; core lessons received custom guides with validated practice fields and click targets.

### Interactive guide improvements
- Practice text and textarea fields with regex validation, hints, error and success feedback, optional fields, `Use example` helpers, and keyboard-accessible labels.
- Pulsing click-target panel per step naming the exact button, where to find it, a direct route link, a note, and an `I clicked it` confirmation.
- Step jump buttons with done indicators and direct step selector, progress bar, visited-step count, previous/next navigation, and per-lesson guide reset.
- `?guide=1` opens a lesson straight into the interactive guide; onboarding lessons open the guide by default.
- New in-app page visuals with highlighted target chips and numbered callouts for every major page, while retaining all existing Compute Agent visuals.
- Tutorial page shows an onboarding hero with guide step and practice-field counts, automatic Interactive badges, practice-field counts, and an updated learning path with 16 practical steps.
- Backend progress contract updated with all new lesson requirements; tests cover converted planned lessons, the onboarding lesson, and requirement-backed lessons.

## M5.1 - Genesis Compute Agent (2026-12-27)

### Standalone Compute Agent
- New standalone agent (`agent/genesis_compute_agent/`) that runs on a computer you own without the full Genesis application or PostgreSQL. It pairs with a one-time, expiring pairing code, reports real CPU, RAM, GPU, driver, CUDA, PyTorch, and runtime data, and runs only the owner-authorized isolated jobs that you send from Genesis.
- Agent window with connection status, Genesis URL, linked worker, hardware/GPU/CPU/RAM, active jobs, job history, resource usage, logs, Connect/Disconnect/Pause/Stop, and optional background mode. The agent never enables Windows auto-start on its own.
- Real hardware detection: CPU model/logical and physical cores/arch, RAM, GPU via `nvidia-smi`/WMI, driver version, CUDA capability, PyTorch version, CUDA version, and BF16/FP16 capabilities. Missing values remain missing; GPUs are not available until CUDA is verified with PyTorch.
- Isolated jobs only: allowlisted `hardware_test` and `training_smoke`, strict result schemas, dedicated per-job work directories, minimal child environment, CPU thread/memory/disk/time limits, cooperative cancellation, and work directory cleanup.
- Update checks, downloads, and verification: strict 64-character lowercase hex SHA-256, `X-Checksum-SHA256` and `X-Agent-Artifact` header validation; verified updates are saved but never executed automatically.

### Release automation
- `agent/release.json` defines version 1.0.0, tag `agent-v1.0.0`, requirements, assets, and notes.
- `agent/build_agent.py` builds Windows installer/portable ZIP and Linux `.deb`/tarball; `agent/release_metadata.py` generates `SHA256SUMS.txt`, `agent-release-metadata.json`, and `RELEASE_NOTES.md`.
- `.github/workflows/agent-release.yml` builds Windows and Linux artifacts, smoke-tests binaries and packages (including silent installer/uninstaller verification on Windows), generates release metadata and checksums, and publishes a GitHub Release on `agent-v*` tags.
- Backend release service serves the catalog from `agent/release.json` and serves installed artifacts from the configured agent distribution directory (`GENESIS_AGENT_DIST_DIR`), with `X-Checksum-SHA256` and `X-Agent-Artifact` headers.
- Verification: the release workflow built and smoke-tested the Windows and Linux artifacts successfully on GitHub Actions (Windows runner and Ubuntu 22.04), and the generated checksums matched the artifacts. Local verification on Windows 11 x64 covered the interactive installer/uninstaller GUI flow, silent install/uninstall, and an end-to-end run of the frozen agent against a live local Genesis backend (pairing, heartbeat, isolated hardware job, offline/reconnect, pairing-code reuse rejection, verified update download without execution, and revocation rejection). Real Linux hardware and a CUDA GPU were not available; the Linux GUI smoke test runs headless under Xvfb.

### Genesis Workers UI
- Workers page integrates the Add Worker wizard (identity, pairing code, device pairing, hardware verification), single-use pairing code issuance and regeneration, worker lifecycle controls, hardware compatibility checks, remote agent jobs with progress/results/cancellation, and a Download Official Agent panel with OS selector, requirements, install steps, version, release notes, and SHA-256 checksums.
- Raw worker tokens are never shown in the UI.

### Training Center integration
- Worker compatibility checks for RAM, VRAM, PyTorch, and CUDA; only owner-assigned compatible workers are considered, and no jobs start automatically.

### Documentation and tutorials
- New `docs/COMPUTE_AGENT.md`; updated `docs/API.md`, `docs/DEPLOYMENT.md`, `docs/SECURITY.md`, `docs/PRIVACY.md`, root `README.md`, `agent/README.md`, env examples, and `CHANGELOG.md`.
- New interactive tutorials for the Compute Agent, including the "Connect Your Computer to Genesis" lesson with UI-faithful visuals, arrows, and step-jump interactive mode.

## M5 - Security, Google Drive integration and guided learning (2026-12-26)

### Roles and server information protection
- New permission matrix (`backend/app/core/permissions.py`) with public, authenticated user,
  administrator and owner levels. All routes check permissions in the backend, not only in the UI.
- `/api/v1/system/hardware`, `/api/v1/system/diagnostics` and the new `/api/v1/system/security`
  now require admin or owner (anonymous 401, regular user 403). `/api/v1/admin/users` and role
  changes are owner-only; role changes are audited and the owner cannot change their own role.
- Public `/api/v1/health` no longer returns the database dialect; new public `/api/v1/status`
  returns only availability, service and public version. Legacy `member` role is normalized to `user`
  (migration `0013_google_drive_and_roles`).
- Settings > Accounts and roles lets the owner promote users to administrator or return them to user.

### Production HTTP/HTTPS security diagnosis
- New `/api/v1/system/security` and Setup & System panel check HTTPS, Secure cookie consistency,
  API docs exposure, admin endpoint protection, sensitive data exposure, production configuration,
  plain HTTP opt-in and session/CSRF controls. An HTTP deployment is never marked fully secure and
  shows the warning that HTTP is not adequate for credentials on a public network.
- Startup logs a warning while plain HTTP opt-in is active. `GENESIS_EXPOSE_DOCS=false` stays in
  the default install, `GENESIS_COOKIE_SECURE=false` stays while HTTP is used, and the installer
  never disables CSRF, SameSite or session checks.

### Repository secret audit
- Full audit of the current tree and Git history documented in `docs/SECURITY_AUDIT.md`.
  No real secrets or private VPS data were found in committed files or history; no history rewrite
  or deletion was performed.

### Google Drive integration (OAuth 2.0, minimal `drive.file` scope)
- New tables `google_drive_connections`, `google_drive_oauth_states`, `google_drive_imports`
  (migration `0013_google_drive_and_roles`). Tokens are encrypted at rest with Fernet using
  `GENESIS_INTEGRATION_ENCRYPTION_KEY`; OAuth state is hashed, single-use, expires after 10 minutes
  and uses PKCE S256.
- Endpoints: status, connect, callback, disconnect (revokes tokens), files (folders, search, filters,
  format detection and import status) and import (downloads to owner-scoped artifact storage with
  SHA-256, or registers a `genesis.model.v1` JSON as a Model Studio model).
- Google Drive explorer page (`/google-drive`) with connect/disconnect, breadcrumbs, search, kind
  filters, format/size/date/import-status columns, target project selector and recent imports.
  HTTPS requirement for Google's redirect URI on public hosts is shown clearly.
- Detects `.safetensors`, `.bin`, `.pt`, `.pth`, `.gguf`, `.onnx`, `.json`, tokenizer and config files.

### Guided learning and docs
- Six new guided lessons (roles and permissions, HTTP vs HTTPS, connecting Drive, browsing and
  searching Drive, importing models from Drive, model formats), new "Security & Integrations"
  category, Drive requirement tracked from the database, and a new learning path step.
- Tutorial routes (`/tutorial`, `/tutorial/:lessonId`) are reachable again and linked in the sidebar.
- Help articles for Google Drive and roles/server security; docs updated (`DEPLOYMENT.md`, `API.md`,
  `SECURITY.md`, `SECURITY_AUDIT.md`, `.env.example`, `.env.production.example`).
- New dependencies: `httpx` and `cryptography` in the backend runtime.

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
