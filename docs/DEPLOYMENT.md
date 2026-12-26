# Genesis v0.9.0 — Deployment guide

This guide installs GCG Genesis on a Linux server and exposes it over HTTPS. The
same backend serves the web UI, API, WebSockets, and worker coordination. A
desktop client can connect to this server from Windows.

> What was verified in the delivery environment: local migrations and API tests,
> production frontend build, and local end-to-end checks. **Not verified here:** a
> real remote server, DNS/HTTPS certificate issuance, Docker builds (Docker is not
> installed), and PostgreSQL backups. Follow the checks below on your server.

## 1. Requirements

- Linux server (Debian/Ubuntu recommended), 2 GB RAM minimum, more for training.
- Python 3.11+ (3.12 recommended), Node 20+ **only on the build machine**, Caddy or nginx.
- A domain name (for example `genesis.example.com`) pointing to the server IP.
- Ports 80 and 443 open in the firewall.
- Optional: PostgreSQL 14+ for multiple workers or higher concurrency.
- For GPU training: a worker node with a CUDA-capable GPU and a CUDA build of PyTorch.

## 2. Manual installation (recommended, verified commands)

On the server, as root:

```bash
# 1. Packages
apt-get update
apt-get install -y python3 python3-venv python3-pip curl ca-certificates caddy rsync build-essential

# 2. Service user and directories
useradd --system --home-dir /var/lib/genesis --shell /usr/sbin/nologin genesis
install -d -o genesis -g genesis /var/lib/genesis /var/lib/genesis/artifacts /var/log/genesis
install -d -m 750 -o root -g genesis /etc/genesis

# 3. Copy the project (from your machine)
#    rsync -a --exclude node_modules --exclude .venv --exclude data ./backend ./frontend ./deploy ./agent root@SERVER:/opt/genesis/
mkdir -p /opt/genesis
# 4. Backend + worker dependencies (torch CPU is installed by the worker extra)
cd /opt/genesis/backend
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install --extra worker .
chown -R genesis:genesis /opt/genesis

# 5. Frontend build (on the build machine or the server if Node is installed)
cd /opt/genesis/frontend
npm ci
npm run build
mkdir -p /srv/genesis && rsync -a --delete dist/ /srv/genesis/

# 6. Environment file
cp /opt/genesis/deploy/.env.production.example /etc/genesis/genesis.env
chmod 640 /etc/genesis/genesis.env && chown root:genesis /etc/genesis/genesis.env
# Edit: GENESIS_PUBLIC_APP_URL, GENESIS_ALLOWED_ORIGINS, GENESIS_ALLOWED_HOSTS,
# GENESIS_DATABASE_URL, SMTP variables, GENESIS_ARTIFACT_ROOT.
nano /etc/genesis/genesis.env

# 7. Systemd units
cp /opt/genesis/deploy/systemd/genesis-api.service /etc/systemd/system/
cp /opt/genesis/deploy/systemd/genesis-worker.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now genesis-api genesis-worker

# 8. Caddy (replace the domain first)
cp /opt/genesis/deploy/Caddyfile /etc/caddy/Genesis.Caddyfile
sed -i 's/{\$GENESIS_DOMAIN}/genesis.example.com/' /etc/caddy/Genesis.Caddyfile
cat >> /etc/caddy/Caddyfile <<'EOF'
import /etc/caddy/Genesis.Caddyfile
EOF
systemctl reload caddy
```

`deploy/scripts/install.sh` automates most of this on Debian/Ubuntu. Read it first;
it creates `/etc/genesis/genesis.env` from the template but does not write secrets.

## 3. Environment variables that matter

| Variable | Production guidance |
| --- | --- |
| `GENESIS_ENVIRONMENT` | `production`. Requires `GENESIS_COOKIE_SECURE=true`; hides docs unless `GENESIS_EXPOSE_DOCS=true`. |
| `GENESIS_ALLOWED_ORIGINS` | Exact HTTPS origin(s), comma separated. Example: `https://genesis.example.com`. Never `*`. |
| `GENESIS_ALLOWED_HOSTS` | Exact host name(s) accepted by the API. Include `127.0.0.1` only if local health checks need it. |
| `GENESIS_PUBLIC_APP_URL` | Used in recovery and verification links sent by email. |
| `GENESIS_DATABASE_URL` | SQLite `sqlite:////var/lib/genesis/genesis.db` for one host, or PostgreSQL `postgresql+psycopg://user:pass@host/db`. |
| `GENESIS_ARTIFACT_ROOT` | Persistent directory shared by API and all workers. |
| `GENESIS_AUTO_MIGRATE` | `false` in production; run `alembic upgrade head` as a release step (systemd unit does it before start). |
| `GENESIS_EMAIL_DELIVERY` | `smtp` in production. `console` is rejected in production. |
| `GENESIS_SMTP_*` | Host, port (587/465), username, password, from address, STARTTLS. |
| `GENESIS_TRAINING_INLINE_EXECUTION` | `false` when using workers (recommended in production). |
| `GENESIS_EVALUATION_INLINE_EXECUTION` | `false` when using workers. |
| `GENESIS_WORKER_TOKEN_TTL_DAYS` | Worker credential lifetime; rotate credentials periodically. |
| `GENESIS_MAX_UPLOAD_BYTES` | Match the proxy body limit (Caddy `request_body max_size`). |

Never commit real secrets. Keep `/etc/genesis/genesis.env` readable only by root and
the service group.

## 4. PostgreSQL option

```sql
CREATE USER genesis WITH PASSWORD 'strong-password';
CREATE DATABASE genesis OWNER genesis;
```

```bash
# in /etc/genesis/genesis.env
GENESIS_DATABASE_URL=postgresql+psycopg://genesis:strong-password@127.0.0.1:5432/genesis
```

Install the PostgreSQL extra if your lock file does not include the driver:
`cd /opt/genesis/backend && .venv/bin/pip install "psycopg[binary]"`. Then run
`.venv/bin/alembic upgrade head` as the `genesis` user. Backup and restore for
PostgreSQL use `pg_dump`/`pg_restore` and require the client tools on PATH. The
SQLite path was exercised by the automated tests in this delivery; the PostgreSQL
path is implemented and tested where a driver/server is available, but was skipped
in the delivery environment.

## 5. Workers

A worker needs the same backend code, `GENESIS_DATABASE_URL`, and
`GENESIS_ARTIFACT_ROOT` as the API. On a separate machine, mount the artifact root
over a private network (NFS/SFTP mount) or use shared storage. Do not expose the
database publicly; use a private network or VPN.

```bash
# On the worker host (same env file or exported variables)
cd /opt/genesis/backend
.venv/bin/python -m app.worker.worker
```

Enroll it from Genesis → Workers → Register worker. The one-time enrollment token
is exchanged for a hashed worker credential. Use Rotate, Drain, Disable, and Revoke
in Workers when needed. See `agent/README.md` and the Help Center "Workers" guide.

## 6. HTTPS and security checks

```bash
curl -sSI https://genesis.example.com/api/v1/health
curl -sS  https://genesis.example.com/api/v1/health
# Expect: Strict-Transport-Security, X-Content-Type-Options, no Server header.
```

- Log in over HTTPS and confirm the browser stores a `Secure`, `HttpOnly` cookie.
- Check that the desktop app and browser origin are listed in `GENESIS_ALLOWED_ORIGINS`.
- Change or remove the default open registration only if you want to close sign-up:
  `GENESIS_REGISTRATION_ENABLED=false`.
- Keep the API bound to `127.0.0.1` (systemd) and only expose Caddy/nginx.

## 7. Persistence, restart, and backup

```bash
# Verify data survives restart
systemctl restart genesis-api genesis-worker
systemctl status genesis-api genesis-worker --no-pager

# Backup (verified immediately)
sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/backup.sh /var/backups/genesis
```

Restore (API and worker stopped):

```bash
systemctl stop genesis-api genesis-worker
sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash /opt/genesis/deploy/scripts/restore.sh /var/backups/genesis/genesis-backup-YYYYMMDD-HHMMSS --force
systemctl start genesis-api genesis-worker
```

Backups are not encrypted. Store them on encrypted storage, copy them off the server,
and test a restore before you need it. The database and artifact store must be backed
up together; sessions, accounts, projects, and checkpoints live in them.

## 8. Docker (prepared, not verified here)

`deploy/Dockerfile` and `deploy/docker-compose.yml` describe a Caddy + API + worker
stack with a SQLite volume. Build and run:

```bash
cp deploy/.env.production.example deploy/.env   # set GENESIS_DOMAIN and SMTP
docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build
```

Docker was not available in the delivery environment, so this stack was not run.
For more than one worker, switch the compose stack to PostgreSQL. Build the Caddy
image from the `gateway` stage (the compose file references the local Dockerfile);
if you prefer the upstream `caddy` image, mount `frontend/dist` at `/srv/genesis`.

## 9. Desktop and remote access

- Browser: open `https://genesis.example.com`.
- Desktop: build/install from `desktop/` (see `docs/DESKTOP.md`) and enter the same URL.
- Local hardware agent on the desktop or a worker: pair with a one-time code from
  GPU Watcher; the agent reports real hardware only.

## 10. Upgrade procedure

1. Back up first (`deploy/scripts/backup.sh`).
2. Update the code in `/opt/genesis`, run `.venv/bin/pip install --extra worker .` if dependencies changed.
3. Rebuild the frontend (`npm ci && npm run build`) and publish to `/srv/genesis`.
4. Run migrations: `cd backend && .venv/bin/alembic upgrade head` and `.venv/bin/alembic check`.
5. Restart `genesis-api` and `genesis-worker`; verify `/api/v1/health` reports the new version.
6. Check the changelog for breaking changes or new environment variables.

## 11. Integration with panelcosasservidor v1

The panel repository now has a self-contained `genesis/` folder with:
- `config.example.json` (`genesis*` keys, example values),
- `docs/GENESIS.md` (Spanish guide),
- `systemd/` units and `caddy/` site file,
- `scripts/genesis-status.sh` and `genesis-backup.sh`,
- a Genesis tab/section in the panel that shows the configured URL, runs a remote
  read-only status check, and opens Genesis in the browser.

Follow `C:\Users\User\Desktop\panelcosasservidor\genesis\docs\GENESIS.md` (or the
repository copy) on the server. No existing panel services, authentication, or
server files are replaced.
