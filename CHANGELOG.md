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

### Known limits
- Google Colab connection is monitoring-only (official user-initiated agent). Automatic job
  execution on Colab is not implemented.
- Docker and PostgreSQL deployment paths are prepared but were not verified in the delivery
  environment. CUDA execution, a real remote server/HTTPS setup, and a real Colab runtime were
  not available for end-to-end verification.
- Windows installers are unsigned unless you provide a code-signing certificate.

## 0.7.0 — Phase 3 through M7

Model initialization, Tokenizer Manager, Dataset Pipeline, real Training Engine, Checkpoint
Manager, Worker System & Compute Orchestration, uNexus Importer, GPU Watcher, experiments,
evaluations, live WebSocket events, and Tutorial center. 175 tests passed, 6 skipped.
