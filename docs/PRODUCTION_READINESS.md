# GCG Genesis — Production Readiness

Production Readiness is the checklist in `https://genesis-gcg.duckdns.org/admin` →
**Production Readiness**. It is backed by `GET /api/v1/admin/console/readiness` (owner admin
session required) and implemented in `backend/app/services/readiness_service.py`.

Each check reports: **name**, **status**, **what it means**, **why it matters**, **what is
missing**, **how to fix it**, **exact commands**, and whether it needs **SSH**, **manual
intervention**, **external credentials** or can be fixed automatically. A check is never marked
correct unless it was actually observed from the running configuration or the server.

## Status values

| Status | Meaning |
| --- | --- |
| `Correcto` (`ok`) | Verified as correct now. |
| `Advertencia` (`warning`) | Works but should be improved or is below the recommended baseline. |
| `Error` (`error`) | Production is broken or insecure because of this. |
| `Pendiente de configurar` (`not_configured`) | Optional integration or feature not configured yet. |
| `Requiere intervención manual` (`manual`) | Needs a person with SSH/server access to perform a step. |
| `No verificable desde Genesis` (`unverifiable`) | Cannot be confirmed from inside the API (for example live network checks disabled, systemd not reachable, or missing server access). |

## Checks executed

- **Domain / HTTPS / TLS certificate:** `GENESIS_PUBLIC_APP_URL` is a public `https://` domain;
  `GENESIS_ALLOW_INSECURE_HTTP=false`; live TLS handshake to port 443 of the configured public
  host when live checks are enabled (certificate validity and expiry); HTTPS health probe to
  `<public-url>/api/v1/health`.
- **Cookies, CORS, allowed hosts:** `GENESIS_COOKIE_SECURE=true`; `GENESIS_ALLOWED_ORIGINS`
  contains the public HTTPS origin, has no `*` and no leftover `http://`; the public host is in
  `GENESIS_ALLOWED_HOSTS`.
- **PostgreSQL, migrations, API:** database reachable and PostgreSQL in production; Alembic
  revision in `alembic_version` equals the code head; API answering.
- **Services:** `systemd` state of `genesis-api`, `genesis-worker` and `caddy` when the API can
  query systemd (otherwise `No verificable`).
- **Workers and agents:** online/registered workers; `GENESIS_TRAINING_INLINE_EXECUTION`;
  agent artifact directory (`GENESIS_AGENT_DIST_DIR`); connected compute environments.
- **SMTP:** `GENESIS_EMAIL_DELIVERY=smtp` and `GENESIS_SMTP_HOST`; delivery is really checked with
  the **Enviar email de prueba** action (System → SMTP), which sends a real message.
- **Google OAuth / Drive:** client ID, client secret, encryption key and callback URL
  (`<public-url>/api/v1/integrations/google-drive/callback`). Configuration being complete does
  not prove a real Google connection; complete the consent flow to verify it.
- **Backups:** newest `genesis-backup-*` folder or encrypted archive in `GENESIS_BACKUP_DIR`
  (default `/var/backups/genesis`), its age (warning if older than 48 h), encryption (warning
  for unencrypted backups) and SHA-256 checksum file.

Honesty rules added in 0.9.1 hardening:
- **SMTP** is `warning` when configured until a real test email is accepted; only then `ok`.
- **Google OAuth/Drive** is `warning` when configured until an account completes the OAuth flow
  over an HTTPS callback; only then `ok`.
- **Workers** counts only workers with a fresh heartbeat (`heartbeat_expires_at > now`); stale or
  `activating` units are not shown as online.
- **Compute agents** validates the artifacts listed in `agent/release.json` (presence + computed
  SHA-256), never an arbitrary non-empty directory. Partial packages are a warning.
- **Rate limiting** is `ok` only when Redis is configured and answers `PING`; otherwise warning.
- **Update check** ignores `agent-v*` tags (they belong to the Compute Agent, not the backend).
- **Storage:** artifact root writable and free disk space.
- **Permissions:** `/etc/genesis/genesis.env`, admin key file and artifact root are not readable
  or writable by other users (only checked when visible from the API process).
- **Environment variables:** production mode, HTTPS URL, secure cookies, no insecure HTTP, API
  docs hidden, PostgreSQL URL.
- **Admin console:** admin account exists with encrypted TOTP. If not, the check is `manual` and
  shows the exact initialization command.
- **Session security and rate limiting:** secure cookies, CSRF, HTTPS; in-memory rate limiting is
  reported as a warning (shared limiter pending, finding F7).
- **File integrity:** sampled artifact metadata points to existing files; full checksum
  verification is in **Mantenimiento → Verificar integridad** (read-only, up to 200 files).
- **Production configuration:** `GENESIS_ENVIRONMENT=production`, `GENESIS_EXPOSE_DOCS=false`.

## Setup assistant guides

The lower part of the page contains step-by-step guides: **Owner admin console**, **HTTPS with
Caddy**, **Google Drive**, **SMTP email**, **Workers and remote agents over HTTPS**, **Backups
and recovery**, and **Admin console access recovery**. Each step lists plain-language
instructions, technical details, exact commands and how to verify success. Secrets are never
generated or filled in automatically except the local random encryption keys explicitly shown in
the commands (Google token key). Where SSH or external accounts are needed, the guide stops and
says exactly what you must do.

## What you must do personally on the server

1. **Initialize the admin console** (once):
   ```bash
   cd /opt/genesis/backend
   sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env init
   ```
2. **Verify HTTPS and headers** (Caddy already serves `genesis-gcg.duckdns.org`):
   ```bash
   curl -sI https://genesis-gcg.duckdns.org | head -20
   curl -s https://genesis-gcg.duckdns.org/api/v1/health
   curl -sI https://genesis-gcg.duckdns.org/api/v1/docs | head -1   # expect 404
   sudo systemctl status caddy genesis-api genesis-worker postgresql --no-pager
   ```
3. **Confirm environment values** in `/etc/genesis/genesis.env` (do not print secrets):
   ```bash
   sudo grep -E 'GENESIS_(PUBLIC_APP_URL|ALLOWED_ORIGINS|ALLOWED_HOSTS|ALLOW_INSECURE_HTTP|COOKIE_SECURE|EXPOSE_DOCS|ENVIRONMENT)=' /etc/genesis/genesis.env
   ```
   Expected: `https://genesis-gcg.duckdns.org`, HTTPS-only origin, `ALLOW_INSECURE_HTTP=false`,
   `COOKIE_SECURE=true`, `EXPOSE_DOCS=false`, `ENVIRONMENT=production`.
4. **SMTP** (optional but needed for password recovery): add the real provider values, restart
   `genesis-api genesis-worker`, then send a test email from System.
5. **Google Drive** (optional): follow the guide with the exact callback URL
   `https://genesis-gcg.duckdns.org/api/v1/integrations/google-drive/callback`, restart, then
   connect with a real Google account.
6. **Backups:** run `backup.sh`, schedule it in cron and test a restore on a separate database.
7. **Workers/agents:** confirm `genesis-worker` is active; remote workers and agents must use
   `https://genesis-gcg.duckdns.org` (never the raw public IP).

## Not implemented / known limitations reported by the checks

- Shared rate limiting across multiple API processes (in-memory limits per process).
- Organization/team multi-tenancy, user MFA, suspicious-login email alerts, Simple/Advanced UI
  modes, CVE scanning/SBOM automation (findings F6, F7, F8, F12 in
  [SECURITY_AUDIT.md](SECURITY_AUDIT.md)).
- Google Drive and SMTP cannot be confirmed as working from configuration alone; a real test
  (consent flow, test email) is required.
