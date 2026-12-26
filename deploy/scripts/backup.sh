#!/usr/bin/env bash
# Create and verify a GCG Genesis PostgreSQL database + artifact backup.
# Usage (as the genesis user or root with access to the env file):
#   sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash deploy/scripts/backup.sh /var/backups/genesis
# Requires pg_dump on PATH (installed with postgresql-client) and the backend venv.
set -euo pipefail
OUT="${1:-/var/backups/genesis}"
ENV_FILE="${GENESIS_ENV_FILE:-/etc/genesis/genesis.env}"
if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
fi
cd "$(dirname "${BASH_SOURCE[0]}")/../../backend"
PYTHON="${VENV_PYTHON:-$PWD/.venv/bin/python}"
if [[ ! -x "${PYTHON}" ]]; then
  PYTHON="python3"
fi
"${PYTHON}" -m app.ops.backup backup --output "${OUT}"
BACKUP_DIR="$(ls -1dt "${OUT}"/genesis-backup-* | head -n 1)"
"${PYTHON}" -m app.ops.backup verify "${BACKUP_DIR}"
echo "Verified backup: ${BACKUP_DIR}"
echo "Backups are not encrypted. Store them on encrypted storage and test restore regularly."
