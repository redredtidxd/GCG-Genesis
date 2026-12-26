#!/usr/bin/env bash
# Restore a verified GCG Genesis PostgreSQL backup. STOP the API and worker first.
# Usage: sudo -u genesis GENESIS_ENV_FILE=/etc/genesis/genesis.env bash deploy/scripts/restore.sh /var/backups/genesis/genesis-backup-YYYYMMDD-HHMMSS --force
# Requires pg_restore on PATH (installed with postgresql-client) and the backend venv.
set -euo pipefail
if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <backup-dir> --force" >&2
  exit 1
fi
BACKUP_DIR="$1"
FORCE="${2:-}"
if [[ "${FORCE}" != "--force" ]]; then
  echo "Restore overwrites the database. Stop genesis-api and genesis-worker, then pass --force." >&2
  exit 1
fi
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
"${PYTHON}" -m app.ops.backup restore "${BACKUP_DIR}" --force
echo "Restore completed. Start the API and worker and verify /api/v1/health."
