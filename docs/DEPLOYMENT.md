# Genesis v0.9.1 — Deployment guide (Caddy HTTPS + PostgreSQL)

This guide installs GCG Genesis on a Linux server with **PostgreSQL** and **no domain**:
the API also serves the built web UI over HTTP on the server IP and port `8090`.
Repository: <https://github.com/redredtidxd/GCG-Genesis>

> Verified in the delivery environment: backend tests, PostgreSQL integration tests and
> migrations against a temporary PostgreSQL server, production frontend build, static UI
> serving from the API, and local HTTP checks. **Not verified here:** running the installer
> on a real remote server, Docker builds (Docker is not installed), and firewall/NAT access
> from another machine. Follow the checks below on your server.

## 1. Requirements

- Linux server with `apt` and `systemd` (Debian/Ubuntu recommended), root or `sudo`.
- Internet access for GitHub, apt, NodeSource, PyPI and the CPU PyTorch wheel.
- TCP port `8090` free and allowed in the firewall (or set `GENESIS_PORT`).
- Python `>= 3.11`: the installer installs `python3.11` and `python3.11-venv` explicitly
  (adding the deadsnakes PPA on Ubuntu 22.04 if the configured repositories lack them). The
  system default `python3` is not changed; Genesis always uses `PYTHON_BIN=python3.11`.
- PostgreSQL is installed automatically by the installer; the backend refuses SQLite when
  `GENESIS_ENVIRONMENT=production`.
- Optional GPU training: a worker node with a CUDA GPU and a CUDA build of PyTorch.

## 2. One-command installation from GitHub

On the server, over SSH:

```bash
curl -fsSL https://raw.githubusercontent.com/redredtidxd/GCG-Genesis/main/deploy/scripts/install.sh | sudo bash
```

The installer is idempotent and does all of this:

1. Installs system packages: Git, curl, build tools, PostgreSQL server, contrib and client
   tools, plus Node.js 20 if needed. Installs **`python3.11` and `python3.11-venv`** explicitly;
   if the repositories do not provide them (Ubuntu 22.04), adds the deadsnakes PPA. It never
   changes the system default `python3`; it defines `PYTHON_BIN=python3.11` and checks that its
   version is `>= 3.11` before continuing.
2. Clones `https://github.com/redredtidxd/GCG-Genesis.git` (branch `main`) into
   `/opt/genesis`. On later runs it fetches and resets that deployment folder to GitHub.
3. Creates the `genesis` system user and `/var/lib/genesis/artifacts` storage (existing user,
   group, role and database are reused; nothing is duplicated and no data is deleted).
4. Starts PostgreSQL, creates role/database `genesis` only if missing, and generates a random
   DB password only when `/etc/genesis/genesis.env` does not exist.
5. Creates `/etc/genesis/genesis.env` (root:genesis, mode 640) on the first run with:
   PostgreSQL URL, HTTP public URL by IP, `GENESIS_ALLOW_INSECURE_HTTP=true`,
   `GENESIS_COOKIE_SECURE=false`, `GENESIS_FRONTEND_DIR=/opt/genesis/frontend/dist`, and
   `GENESIS_EMAIL_DELIVERY=disabled`. Re-runs keep the existing file, its secrets and the DB
   password.
6. Creates `backend/.venv` with `PYTHON_BIN` (if an existing `.venv` uses Python 3.10 or any
   other version, it is removed and rebuilt with Python 3.11). Installs `pip`/`wheel`, the
   CPU PyTorch wheel and `.[worker]` using that virtualenv, runs `pip check` and checks that
   the dependencies import with Python `>= 3.11`. Builds the frontend with
   `npm ci && npm run build`.
7. Runs `"$VENV_PY" -m alembic upgrade head` and `"$VENV_PY" -m alembic check` against
   PostgreSQL as the `genesis` user.
8. Installs the systemd units `genesis-api` and `genesis-worker`. Both run
   `.venv/bin/python -m ...` (Alembic, uvicorn and the worker); the installer checks that the
   units point to the virtualenv, enables and restarts them, and the API listens on
   `0.0.0.0:8090` serving both the UI and `/api`.
9. Waits for `http://127.0.0.1:8090/api/v1/health` and verifies `status=ok`,
   `database_dialect=postgresql`, and that both `genesis-api` and `genesis-worker` are active.

Optional variables (pass them after `sudo env` in the pipe, for example
`curl -fsSL .../install.sh | sudo env GENESIS_PORT=8091 GENESIS_PUBLIC_HOST=192.168.1.50 bash`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `GENESIS_PORT` | `8090` | Public HTTP port. |
| `GENESIS_PUBLIC_HOST` | first `hostname -I` address | Host/IP shown in the URL and allowed host. |
| `GENESIS_PUBLIC_URL` | `http://HOST:PORT` | Full public URL (`http://IP:PORT`). |
| `GENESIS_DIR` | `/opt/genesis` | Deployment folder (absolute, no spaces). |
| `GENESIS_REPO_URL` | GitHub repository | Git URL to clone. |
| `GENESIS_BRANCH` | `main` | Branch to deploy. |
| `GENESIS_DB_NAME` | `genesis` | PostgreSQL database. |
| `GENESIS_DB_USER` | `genesis` | PostgreSQL role. |
| `GENESIS_PYTHON_BIN` | `python3.11` | Explicit Python executable for Genesis (`>= 3.11`). |

If the server uses `ufw`, open the port: `sudo ufw allow 8090/tcp`. Cloud providers also need
the port allowed in their security group.

## 3. Environment file and PostgreSQL

`/etc/genesis/genesis.env` is generated by the installer. Important values:

| Variable | Server default | Notes |
| --- | --- | --- |
| `GENESIS_ENVIRONMENT` | `production` | Hides docs; rejects SQLite and requires an explicit HTTP opt-in. |
| `GENESIS_DATABASE_URL` | `postgresql+psycopg://genesis:<random>@127.0.0.1:5432/genesis` | PostgreSQL is mandatory in production. |
| `GENESIS_ALLOW_INSECURE_HTTP` | `true` | Explicit opt-in for plain HTTP without domain/TLS. |
| `GENESIS_COOKIE_SECURE` | `false` | Must be `true` when using HTTPS. |
| `GENESIS_PUBLIC_APP_URL` | `http://HOST:8090` | Used in account emails. |
| `GENESIS_ALLOWED_ORIGINS` | public URL + localhost port | Exact browser origins; never `*`. |
| `GENESIS_ALLOWED_HOSTS` | host + `127.0.0.1,localhost` | Host header allow-list. |
| `GENESIS_ARTIFACT_ROOT` | `/var/lib/genesis/artifacts` | Shared by API and workers. |
| `GENESIS_FRONTEND_DIR` | `/opt/genesis/frontend/dist` | Built UI served by the API. |
| `GENESIS_AGENT_DIST_DIR` | empty (defaults to `<repo>/agent/dist`) | Directory with the compiled Compute Agent release artifacts served by `/api/v1/agent/download/*`. |
| `GENESIS_AGENT_GITHUB_REPO` | `redredtidxd/GCG-Genesis` | Repository slug used for release page and download URLs. |
| `GENESIS_AGENT_RELEASE_TAG` | `agent-v1.0.0` | Tag used when the release manifest has none. |
| `GENESIS_AUTO_MIGRATE` | `false` | The systemd `ExecStartPre` runs `alembic upgrade head`. |
| `GENESIS_EMAIL_DELIVERY` | `disabled` | Set `smtp` and `GENESIS_SMTP_*` to enable recovery/verification emails. |
| `GENESIS_TRAINING_INLINE_EXECUTION` | `false` | Training runs in `genesis-worker`. |
| `GENESIS_EVALUATION_INLINE_EXECUTION` | `false` | Evaluations run in `genesis-worker`. |

Never commit real secrets. A manual PostgreSQL setup is the same SQL created by the installer:

```sql
CREATE ROLE genesis LOGIN PASSWORD 'strong-password';
CREATE DATABASE genesis OWNER genesis;
```

## 4. Verify the installation

```bash
curl -s http://127.0.0.1:8090/api/v1/health
# Expect: status ok, version 0.9.0, database ok (no internal server details)
curl -s http://127.0.0.1:8090/api/v1/status
# Expect: available true, service gcg-genesis-api, version 0.9.0
# After signing in as owner/admin: GET /api/v1/system/security shows HTTPS, cookies,
# docs exposure and production configuration checks.
systemctl status genesis-api genesis-worker postgresql --no-pager
systemctl is-active genesis-api genesis-worker postgresql
journalctl -u genesis-api -n 50 --no-pager
journalctl -u genesis-worker -n 50 --no-pager
curl -sI http://IP_DEL_SERVIDOR:8090/ | head
```

Open `http://IP_DEL_SERVIDOR:8090` from your computer and create the owner account. There is no
default password.

## 5. panelcosasservidor v1 link

In the panel, open the **Genesis** tab:

- The **Enlace para entrar a Genesis** card shows a clickable link. With the URL field empty it
  derives `http://<panel host>:<genesisPort>` (default port `8090`).
- The tab shows the one-command installer and a **Copiar comando de instalación** button.
- **Comprobar estado** checks `/api/v1/health` (including `PostgreSQL`), the two systemd
  units over SSH and the `.venv` Python version.
- **Actualizar desde GitHub (servidor)** runs the same idempotent installer over SSH. It keeps
  `/etc/genesis/genesis.env`, PostgreSQL and the data, and rebuilds `.venv` when needed.
- **Subir a GitHub (Genesis)** runs `git add .`, commit and push in the local repository
  configured with `genesisLocalRepoPath` on your PC (default
  `C:\\Users\\User\\Desktop\\GCG Genesis`). The Main tab also has the push button and
  **Deploy completo (Genesis)**.
- **Servicio (systemd)** has **Estado**, **Encender**, **Apagar**, **Reiniciar** and **Ver logs**
  for `genesis-api` and `genesis-worker` together, plus **Ver versión desplegada**.
- Only `genesis*` keys are saved in the panel config; SSH auth, other projects and secrets on
  the server are untouched. The SSH user needs passwordless `sudo -n` for install/systemd.

## 6. Backups and restore (PostgreSQL)

```bash
sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env \
  bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis
```

The backup runs inside the backend venv, uses `pg_dump --format=custom`, verifies hashes and
copies artifacts. Restore with services stopped:

```bash
sudo systemctl stop genesis-api genesis-worker
sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env \
  bash /opt/genesis/deploy/scripts/restore.sh /var/backups/genesis/genesis-backup-YYYYMMDD-HHMMSS --force
sudo systemctl start genesis-api genesis-worker
```

When `GENESIS_BACKUP_ENCRYPTION_KEY` is set the backup is a single AES-256-GCM archive
(`genesis-backup-<ts>.tar.gz.enc`) with a `.sha256` file; keep the key offline (restore needs it).
Without the key the legacy unencrypted folder is kept and Production Readiness warns. Rotation
keeps the newest `GENESIS_BACKUP_RETENTION_COUNT` (default 14) backups and never deletes existing
backups before the new one is verified. Automate with `deploy/systemd/genesis-backup.timer`
(daily 03:15, persistent). Optional off-site copy: `GENESIS_BACKUP_OFFSITE_COMMAND` receives the
backup path as its last argument. Restore accepts either a folder or an encrypted archive.
Other hardening variables: `GENESIS_REDIS_URL` (shared rate limits), `GENESIS_LOG_DIR`
(rotating JSON logs read by the admin console without journald access), `GENESIS_WORKER_API_URL`
and `GENESIS_WORKER_TOKEN` (local worker over HTTPS; the unit stays stopped when no token is set).
Account and Owner recovery: see [RECOVERY.md](RECOVERY.md).

## 7. Update and resume a partial install

Run the same installer command (or **Actualizar desde GitHub (servidor)** in the panel). It
fetches the latest `main` from GitHub, reuses the existing PostgreSQL role/database and data,
keeps `/etc/genesis/genesis.env` and its password, rebuilds `backend/.venv` with Python 3.11
when the existing one uses Python 3.10, reinstalls dependencies, rebuilds the frontend, runs
migrations and restarts both services. A first attempt that stopped at any step can be resumed
by running the same command again. Back up first for large upgrades.

## 8. Workers

A remote worker needs the same backend code, PostgreSQL access (`GENESIS_DATABASE_URL`), and
artifact storage (`GENESIS_ARTIFACT_ROOT`). Enroll it from **Workers** with a one-time token, then:

```bash
cd /opt/genesis/backend
.venv/bin/python -m app.worker.worker
```

Do not expose PostgreSQL publicly; use a private network or VPN.

## 8.1 Compute Agent release distribution (optional)

The backend can serve the official Genesis Compute Agent release artifacts through
`GET /api/v1/agent/releases/latest` and `GET /api/v1/agent/download/{key}`. Each asset is
available only when its file exists in the configured agent distribution directory.

To publish the artifacts on the server:

1. Build the release artifacts (Windows installer and portable ZIP on Windows; `.deb` and
   portable tarball on Linux), or fetch the release bundle from the GitHub Release.
2. Copy the artifact files into a directory, for example
   `/opt/genesis/agent-dist/`.
3. Set in the backend environment:

```bash
GENESIS_AGENT_DIST_DIR=/opt/genesis/agent-dist
```

4. Restart `genesis-api` and check:

```bash
curl -s http://127.0.0.1:8090/api/v1/agent/releases/latest
# Returns version, tag, requirements, changelog, and asset availability.
```

The default directory is `<repo>/agent/dist`. Full build, install, pairing, and job details are
in [COMPUTE_AGENT.md](COMPUTE_AGENT.md).

## 9. Docker option (PostgreSQL, no domain)

`deploy/docker-compose.yml` runs PostgreSQL 16, the API/UI and a worker. It was not executed in
the delivery environment because Docker is unavailable.

```bash
cat > deploy/.env <<'EOF'
POSTGRES_PASSWORD=cambia-esta-clave-fuerte
GENESIS_PUBLIC_URL=http://IP_DEL_SERVIDOR:8090
GENESIS_ALLOWED_ORIGINS=http://IP_DEL_SERVIDOR:8090
GENESIS_ALLOWED_HOSTS=IP_DEL_SERVIDOR,127.0.0.1,localhost
EOF
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build
```

The API publishes `${GENESIS_PORT:-8090}`. For a public domain, put Caddy in front of it using
the `deploy/Caddyfile` reference; Genesis does not use Nginx.

## 10. HTTPS with a domain (Caddy in production)

**Current production topology (already applied):**

- Domain: `https://genesis-gcg.duckdns.org`
- DNS: `genesis-gcg.duckdns.org` → `46.225.55.90`
- Reverse proxy: **Caddy** (`/etc/caddy/Caddyfile`), automatic TLS certificate and renewal.
  **Genesis does not use Nginx.**
- Genesis API/UI: `127.0.0.1:8090` (`genesis-api.service`), PostgreSQL + `genesis-worker.service`
- Installation: `/opt/genesis`, environment `/etc/genesis/genesis.env`

`deploy/Caddyfile` in the repository is the reference configuration:

```caddyfile
genesis-gcg.duckdns.org {
	encode zstd gzip
	reverse_proxy 127.0.0.1:8090
}
```

Caddy listens on 80/443 and redirects HTTP to HTTPS automatically. Do not install Nginx and do
not expose port 8090 publicly.

### 10.1 Variable mapping

| Purpose | Genesis variable | Notes |
| --- | --- | --- |
| Public URL | `GENESIS_PUBLIC_APP_URL` | Set to `https://<GENESIS_SUBDOMAIN>` after HTTPS works. Used in emails and OAuth redirect. |
| Allowed browser origins | `GENESIS_ALLOWED_ORIGINS` | Comma-separated exact origins, e.g. `https://<GENESIS_SUBDOMAIN>`. Never `*`. |
| Allowed Host headers | `GENESIS_ALLOWED_HOSTS` | Include `<GENESIS_SUBDOMAIN>,127.0.0.1,localhost`. |
| Secure cookies | `GENESIS_COOKIE_SECURE` | `true` only after HTTPS is verified. |
| Plain HTTP opt-in | `GENESIS_ALLOW_INSECURE_HTTP` | Set `false` when HTTPS is active. |
| API docs | `GENESIS_EXPOSE_DOCS` | Keep `false` in production. |
| OAuth callback | `GENESIS_GOOGLE_DRIVE_REDIRECT_URI` | Optional; defaults to `<GENESIS_PUBLIC_APP_URL>/api/v1/integrations/google-drive/callback`. |
| OAuth encryption key | `GENESIS_INTEGRATION_ENCRYPTION_KEY` | Keep the existing value; changing it makes stored Drive tokens unreadable. |

### 10.2 Production HTTPS checklist (verify, do not rebuild)

Only run these steps when setting up a new server; production already has HTTPS. Never change
secrets or certificates that already work.

1. **Verify DNS and Caddy:**
   ```bash
   dig +short genesis-gcg.duckdns.org          # expect 46.225.55.90
   cat /etc/caddy/Caddyfile                     # expect genesis-gcg.duckdns.org { reverse_proxy 127.0.0.1:8090 }
   sudo caddy validate --config /etc/caddy/Caddyfile
   sudo systemctl status caddy --no-pager
   ```
2. **Verify TLS and HTTP→HTTPS redirect:**
   ```bash
   curl -sI https://genesis-gcg.duckdns.org | head -20
   curl -sI http://genesis-gcg.duckdns.org | head -n 5     # expect 308 to https
   echo | openssl s_client -servername genesis-gcg.duckdns.org -connect genesis-gcg.duckdns.org:443 2>/dev/null | openssl x509 -noout -dates
   ```
3. **Confirm the HTTPS environment in `/etc/genesis/genesis.env`** (keep every secret):
   ```bash
   sudo grep -E 'GENESIS_(PUBLIC_APP_URL|ALLOWED_ORIGINS|ALLOWED_HOSTS|ALLOW_INSECURE_HTTP|COOKIE_SECURE|EXPOSE_DOCS|ENVIRONMENT)=' /etc/genesis/genesis.env
   ```
   Expected:
   ```env
   GENESIS_PUBLIC_APP_URL=https://genesis-gcg.duckdns.org
   GENESIS_ALLOWED_ORIGINS=https://genesis-gcg.duckdns.org
   GENESIS_ALLOWED_HOSTS=genesis-gcg.duckdns.org,127.0.0.1,localhost
   GENESIS_ALLOW_INSECURE_HTTP=false
   GENESIS_COOKIE_SECURE=true
   GENESIS_EXPOSE_DOCS=false
   ```
   If a value must change, back up the file first (`sudo cp -a /etc/genesis/genesis.env
   /etc/genesis/genesis.env.bak-$(date +%F)`), edit it, then `sudo systemctl restart genesis-api
   genesis-worker`.
4. **Verify API, security headers and hidden docs:**
   ```bash
   curl -fsS https://genesis-gcg.duckdns.org/api/v1/health
   curl -sI https://genesis-gcg.duckdns.org | grep -iE 'strict-transport|content-security|x-frame-options|referrer-policy'
   curl -sI https://genesis-gcg.duckdns.org/api/v1/docs | head -1     # expect 404
   ```
   `Strict-Transport-Security` is emitted by the API automatically in production with secure
   cookies enabled. Sign in with a test account and confirm `gcg_session` is `Secure; HttpOnly;
   SameSite=Lax`.
5. **WebSockets and workers:** the frontend opens `wss://<host>/api/v1/ws/events` on the same
   HTTPS origin; the API validates `Origin`. Remote workers and agents must use
   `https://genesis-gcg.duckdns.org` as the base URL:
   ```bash
   cd /opt/genesis/backend
   .venv/bin/python -m app.worker.worker --api-url https://genesis-gcg.duckdns.org --enrollment-token '<token>' --once
   ```
6. **Rollback (only if an environment change breaks the API):** restore
   `/etc/genesis/genesis.env.bak-<date>`, `sudo systemctl restart genesis-api genesis-worker`,
   and verify `https://genesis-gcg.duckdns.org/api/v1/health` again. Caddy configuration itself
   needs no change for application rollbacks.
7. **Owner admin console:** initialize it once with
   `cd /opt/genesis/backend && sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env init`
   and open `https://genesis-gcg.duckdns.org/admin`. See [ADMIN_CONSOLE.md](ADMIN_CONSOLE.md).

### 10.3 On-server security verification (read-only checks)

Run on the VPS; do not change firewall/SSH settings without an alternative access method:

```bash
id genesis && systemctl show genesis-api -p User,Group,NoNewPrivileges,ProtectSystem,ProtectHome
sudo systemctl cat genesis-api genesis-worker | grep -E 'User=|EnvironmentFile=|Protect|NoNewPrivileges|Limit'
ls -l /etc/genesis/genesis.env /var/lib/genesis /var/backups/genesis
sudo ss -lntp | grep -E ':5432|:8090|:22|:80|:443'
sudo -u postgres psql -tAc "SHOW listen_addresses; SHOW password_encryption;"
sudo ufw status verbose
sudo sshd -T | grep -E '^(permitrootlogin|passwordauthentication|pubkeyauthentication|allowusers|port) '
sudo journalctl -u genesis-api -n 100 --no-pager | grep -iE 'password|token|secret|authorization|cookie' || true
```

Expected: `genesis` is a system user without login shell; PostgreSQL listens on `127.0.0.1` only;
only required ports are open; `/etc/genesis/genesis.env` is `640 root:genesis`; logs contain no
secrets. Note any deviation in the deployment record before opening access to external users.

## 10.4 Google Drive integration (optional)

1. In Google Cloud Console create or select a project and enable the **Google Drive API**.
2. In the OAuth consent screen choose **External**, add your Google account as a test user while
   the app is in Testing, and add the scope
   `https://www.googleapis.com/auth/drive.readonly`.
3. Create an OAuth 2.0 Client ID of type **Web application** and add the redirect URI exactly as
   shown in **Google Drive** inside Genesis (default:
   `<GENESIS_PUBLIC_APP_URL>/api/v1/integrations/google-drive/callback`). Google accepts HTTPS
   redirect URIs for public hosts; plain HTTP only works for `localhost` during local development.
4. Set in `/etc/genesis/genesis.env`: `GENESIS_GOOGLE_OAUTH_CLIENT_ID`,
   `GENESIS_GOOGLE_OAUTH_CLIENT_SECRET`, and `GENESIS_INTEGRATION_ENCRYPTION_KEY` (long random
   value, for example `openssl rand -base64 48`). `GENESIS_GOOGLE_DRIVE_REDIRECT_URI` is optional.
5. Restart `genesis-api`. Open **Google Drive** in the sidebar and select **Connect Google Drive**.
   Genesis requests the read-only `drive.readonly` scope (plus basic profile email), stores tokens
   encrypted at rest, and lets you browse folders, search, filter formats, and import model files
   into artifact storage or Model Studio (`genesis.model.v1` JSON with a selected project).
6. Genesis never asks for write, upload, share or delete access. Never ask users to paste their
   Google password into Genesis. Tokens stay server-side and are never returned to the browser.
7. Verify the full flow on HTTPS: connect, list files, import a test file, disconnect, and confirm
   stored tokens are removed and revocation was attempted. Until this real flow succeeds, treat
   Google Drive as **not operational**.
8. Re-running the installer preserves the existing environment file and appends
   `GENESIS_INTEGRATION_ENCRYPTION_KEY` if it is missing. Do not rotate that key while Drive
   connections exist; changing it makes encrypted tokens unreadable.

## 10.5 Owner admin console and Production Readiness

- Open `https://genesis-gcg.duckdns.org/admin`. It is separate from normal accounts and requires
  a password plus TOTP (or a one-time recovery code).
- First-time setup and recovery are server CLI commands:
  ```bash
  cd /opt/genesis/backend
  sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env init
  sudo -u genesis .venv/bin/python -m app.admin_cli --env-file /etc/genesis/genesis.env recover
  ```
- Full guide: [ADMIN_CONSOLE.md](ADMIN_CONSOLE.md).
- The console includes **Production Readiness** with automatic checks, exact commands and setup
  guides for Google Drive, SMTP, Caddy/HTTPS, workers/agents, backups and admin recovery. See
  [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md).
- Do not run the `init` command twice; it refuses once the admin exists.

## 11. Desktop client

The desktop app accepts `https://genesis-gcg.duckdns.org` (recommended) and local URLs for development.
See `docs/DESKTOP.md`.

## 12. Local development (SQLite only for tests/local)

Production rejects SQLite, but local development and the pytest harness can still use
`GENESIS_DATABASE_URL=sqlite://` when `GENESIS_ENVIRONMENT` is `development` or `test`.
For a local PostgreSQL server set:

```bash
GENESIS_DATABASE_URL="postgresql+psycopg://genesis:password@127.0.0.1:5432/genesis"
```

PostgreSQL integration tests (API flow, backup/restore, checkpoints, worker orchestration):

```bash
cd backend
GENESIS_TEST_POSTGRES_URL="postgresql+psycopg://genesis:password@127.0.0.1:5432/genesis_test" \
  uv run --no-sync pytest tests/test_postgres.py
```
