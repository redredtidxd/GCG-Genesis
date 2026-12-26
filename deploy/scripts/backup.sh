#!/usr/bin/env bash
# Create and verify a GCG Genesis database + artifact backup.
# Usage (as the genesis user or root with access to the env file):
#   sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash deploy/scripts/backup.sh /var/backups/genesis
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
python3 -m app.ops.backup backup --output "${OUT}"
BACKUP_DIR="$(ls -1dt "${OUT}"/genesis-backup-* | head -n 1)"
python3 -m app.ops.backup verify "${BACKUP_DIR}"
echo "Verified backup: ${BACKUP_DIR}"
echo "Backups are not encrypted. Store them on encrypted storage and test restore regularly."
