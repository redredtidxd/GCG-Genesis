#!/usr/bin/env bash
# Create and verify a GCG Genesis PostgreSQL database + artifact backup.
# Usage (as the genesis user or root with access to the env file):
#   sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash deploy/scripts/backup.sh /var/backups/genesis
#
# Set GENESIS_BACKUP_ENCRYPTION_KEY in the env file to write AES-256-GCM encrypted
# archives (.tar.gz.enc + .sha256). Existing backups are never deleted manually;
# rotation keeps the newest GENESIS_BACKUP_RETENTION_COUNT (default 14) backups.
# Optional GENESIS_BACKUP_OFFSITE_COMMAND receives the backup path as last argument.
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
mkdir -p "${OUT}"
# Never remove old backups before the new one exists and passes verification.
"${PYTHON}" -m app.ops.backup backup --output "${OUT}"
LATEST="$(ls -1dt "${OUT}"/genesis-backup-* | grep -v '\.sha256$' | head -n 1)"
"${PYTHON}" -m app.ops.backup verify "${LATEST}"
echo "Verified backup: ${LATEST}"
if [[ "${GENESIS_BACKUP_ENCRYPTION_KEY:-}" != "" ]]; then
  echo "Backup is encrypted (AES-256-GCM) with a SHA-256 checksum file."
  echo "Store the passphrase separately from the server. Restore needs the same key."
else
  echo "WARNING: GENESIS_BACKUP_ENCRYPTION_KEY is not set. The backup is NOT encrypted."
  echo "Set it in ${ENV_FILE} before the next run. Existing backups were kept."
fi
