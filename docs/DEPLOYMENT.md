# Genesis v0.9.0 — Deployment guide (PostgreSQL, no domain)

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

Backups are not encrypted. Store them on encrypted storage and test a restore.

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

The API publishes `${GENESIS_PORT:-8090}`. `deploy/Caddyfile` is optional and not used by the
default installation.

## 10. Optional HTTPS with a domain later

The default installation has no domain and uses HTTP. **HTTP is not adequate for entering
credentials on a public network.** Use a VPN now, or move to HTTPS. Genesis shows a clear
warning in Setup & System > Production security diagnosis and never marks an HTTP deployment as
fully secure. CSRF, SameSite, HttpOnly cookies and session validation remain enabled in all cases;
never disable them to fix compatibility.

To enable HTTPS:

1. Point a domain at the server and put a TLS reverse proxy (for example Caddy) in front of
   `127.0.0.1:8090`. See `deploy/Caddyfile` and use the domain block with automatic TLS when you
   have a domain.
2. Set `GENESIS_PUBLIC_APP_URL=https://your-domain`, add the domain to `GENESIS_ALLOWED_ORIGINS`
   and `GENESIS_ALLOWED_HOSTS`.
3. Set `GENESIS_COOKIE_SECURE=true` and `GENESIS_ALLOW_INSECURE_HTTP=false` **only after HTTPS
   works**. Secure cookies on an HTTP site prevent browsers from sending the session cookie and
   sign-in fails.
4. Keep `GENESIS_EXPOSE_DOCS=false`. Restart `genesis-api` and re-run Setup & System >
   Production security diagnosis. It should report HTTPS active, Secure cookies on and overall
   OK. Only then is `secure=true` reported.

## 10.1 Google Drive integration (optional)

1. In Google Cloud Console create an OAuth 2.0 Client ID of type **Web application**.
2. Add the redirect URI exactly as shown in **Google Drive** inside Genesis (default:
   `<GENESIS_PUBLIC_APP_URL>/api/v1/integrations/google-drive/callback`). Google accepts HTTPS
   redirect URIs for public hosts; plain HTTP only works for `localhost` during local development.
3. Set in `/etc/genesis/genesis.env`: `GENESIS_GOOGLE_OAUTH_CLIENT_ID`,
   `GENESIS_GOOGLE_OAUTH_CLIENT_SECRET`, and `GENESIS_INTEGRATION_ENCRYPTION_KEY` (long random
   value, for example `openssl rand -base64 48`). `GENESIS_GOOGLE_DRIVE_REDIRECT_URI` is optional.
4. Restart `genesis-api`. Open **Google Drive** in the sidebar and select **Connect Google Drive**.
   Genesis requests the minimal `drive.file` scope, stores tokens encrypted at rest, and lets you
   browse folders, search, filter formats, and import model files into artifact storage or Model
   Studio (`genesis.model.v1` JSON with a selected project).
5. Re-running the installer preserves the existing environment file and appends
   `GENESIS_INTEGRATION_ENCRYPTION_KEY` if it is missing.

## 11. Desktop client

The desktop app accepts `http://IP:8090` (default no-domain installation) and `https://...`.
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
