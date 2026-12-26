#!/usr/bin/env bash
# GCG Genesis v0.9.0 server installer for Debian/Ubuntu.
# Run as root from a checkout/copy of the repository:
#   sudo bash deploy/scripts/install.sh
# It installs OS packages, creates the genesis user/directories, builds the frontend,
# installs backend + worker dependencies, installs the systemd units and Caddyfile.
# It does NOT write secrets, configure DNS, or issue certificates. Edit
# /etc/genesis/genesis.env and the domain in /etc/caddy/Genesis.Caddyfile first.
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo bash deploy/scripts/install.sh" >&2
  exit 1
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_DIR="/opt/genesis"
DATA_DIR="/var/lib/genesis"
ENV_DIR="/etc/genesis"

echo "[1/7] Installing packages"
apt-get update
apt-get install -y --no-install-recommends python3 python3-venv python3-pip curl ca-certificates caddy rsync build-essential

echo "[2/7] Creating service user and directories"
id -u genesis >/dev/null 2>&1 || useradd --system --home-dir "${DATA_DIR}" --shell /usr/sbin/nologin genesis
install -d -o genesis -g genesis "${DATA_DIR}" "${DATA_DIR}/artifacts" /var/log/genesis
install -d -m 750 -o root -g genesis "${ENV_DIR}"

echo "[3/7] Copying application to ${APP_DIR}"
mkdir -p "${APP_DIR}"
rsync -a --delete \
  --exclude 'backend/.venv' --exclude 'backend/data' --exclude 'backend/.env' \
  --exclude 'frontend/node_modules' --exclude '.git' \
  "${REPO_DIR}/backend" "${APP_DIR}/"
chown -R genesis:genesis "${APP_DIR}"

echo "[4/7] Installing backend and worker dependencies"
su -s /bin/bash genesis -c "cd ${APP_DIR}/backend && python3 -m venv .venv && .venv/bin/pip install --upgrade pip && .venv/bin/pip install --extra worker ."

echo "[5/7] Building frontend on a build machine or locally is required"
# If Node is available on this server, build and publish the static site to /srv/genesis.
if command -v npm >/dev/null 2>&1; then
  mkdir -p /tmp/genesis-frontend-build
  cp "${REPO_DIR}/frontend/package.json" "${REPO_DIR}/frontend/package-lock.json" /tmp/genesis-frontend-build/
  (cd /tmp/genesis-frontend-build && npm ci)
  cp -r "${REPO_DIR}/frontend/src" "${REPO_DIR}/frontend/public" "${REPO_DIR}/frontend/index.html" \
    "${REPO_DIR}/frontend/vite.config.ts" "${REPO_DIR}/frontend/tsconfig.json" "${REPO_DIR}/frontend/tsconfig.node.json" \
    /tmp/genesis-frontend-build/ 2>/dev/null || true
  (cd /tmp/genesis-frontend-build && npm run build)
  mkdir -p /srv/genesis
  rsync -a --delete /tmp/genesis-frontend-build/dist/ /srv/genesis/
  chown -R caddy:caddy /srv/genesis 2>/dev/null || true
else
  echo "Node.js/npm not found. Copy frontend/dist to /srv/genesis from a build machine." >&2
fi

echo "[6/7] Installing systemd units"
install -m 644 "${REPO_DIR}/deploy/systemd/genesis-api.service" /etc/systemd/system/genesis-api.service
install -m 644 "${REPO_DIR}/deploy/systemd/genesis-worker.service" /etc/systemd/system/genesis-worker.service
if [[ ! -f "${ENV_DIR}/genesis.env" ]]; then
  install -m 640 -o root -g genesis "${REPO_DIR}/deploy/.env.production.example" "${ENV_DIR}/genesis.env"
  echo "Created ${ENV_DIR}/genesis.env from the production template. EDIT IT BEFORE STARTING."
fi

echo "[7/7] Installing Caddy configuration"
install -m 640 -o root -g caddy "${REPO_DIR}/deploy/Caddyfile" /etc/caddy/Genesis.Caddyfile
systemctl daemon-reload
systemctl enable caddy

cat <<EOF
Installation prepared. Next steps:
1. Edit ${ENV_DIR}/genesis.env (domain, database, SMTP, secrets).
2. Edit /etc/caddy/Genesis.Caddyfile: replace {\$GENESIS_DOMAIN} with your real domain
   (or configure the GENESIS_DOMAIN environment for Caddy).
3. Run: systemctl restart caddy && systemctl enable --now genesis-api genesis-worker
4. Check: curl https://YOUR_DOMAIN/api/v1/health && journalctl -u genesis-api -n 50
EOF
