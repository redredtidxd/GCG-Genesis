#!/usr/bin/env bash
# Publish the verified Compute Agent release artifacts into GENESIS_AGENT_DIST_DIR
# and write SHA256SUMS. Only files listed in agent/release.json are copied.
# Usage (as root on the server):
#   sudo bash /opt/genesis/deploy/scripts/publish-agent-dist.sh
set -euo pipefail
APP_DIR="${GENESIS_DIR:-/opt/genesis}"
ENV_FILE="${GENESIS_ENV_FILE:-/etc/genesis/genesis.env}"
if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
fi
DIST_DIR="${GENESIS_AGENT_DIST_DIR:-/var/lib/genesis/agent-dist}"
SRC_DIR="${APP_DIR}/agent/dist"
PYTHON="${VENV_PYTHON:-${APP_DIR}/backend/.venv/bin/python}"
if [[ ! -x "${PYTHON}" ]]; then
  PYTHON="python3"
fi
if [[ ! -f "${APP_DIR}/agent/release.json" ]]; then
  echo "ERROR: ${APP_DIR}/agent/release.json is missing." >&2
  exit 1
fi
install -d -m 0755 "${DIST_DIR}"
"${PYTHON}" - "${APP_DIR}/agent/release.json" "${SRC_DIR}" "${DIST_DIR}" <<'PY'
import hashlib
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

manifest_path, src_dir, dist_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
version = str(manifest.get("version") or "0.0.0")
tag = str(manifest.get("tag") or f"agent-v{version}")
repo = os.environ.get("GENESIS_AGENT_GITHUB_REPO", "redredtidxd/GCG-Genesis")
assets = [a for a in manifest.get("assets") or [] if isinstance(a, dict)]
published = []
missing = []
for asset in assets:
    filename = str(asset.get("filename") or "").replace("{version}", version)
    source = src_dir / filename
    target = dist_dir / filename
    if not source.is_file():
        # CI builds Linux packages for the GitHub release; fetch the official asset.
        url = f"https://github.com/{repo}/releases/download/{tag}/{filename}"
        tmp = dist_dir / f".{filename}.download"
        try:
            with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as handle:
                shutil.copyfileobj(response, handle, length=1024 * 1024)
            if tmp.stat().st_size < 1024:
                raise ValueError("downloaded file is unexpectedly small")
            source = tmp
            target = dist_dir / filename
        except Exception as exc:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            missing.append(f"{filename} ({type(exc).__name__})")
            continue
    if source != target:
        if target.is_file() and target.stat().st_size == source.stat().st_size:
            source.unlink(missing_ok=True)
        else:
            shutil.move(str(source), str(target))
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    published.append((filename, digest, target.stat().st_size))
lines = [f"{digest}  {name}" for name, digest, _ in published]
(dist_dir / "SHA256SUMS").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
for name, digest, size in published:
    print(f"OK   {name}  {size} bytes  sha256={digest}")
for name in missing:
    print(f"MISS {name}  (not present in {src_dir})")
if not published:
    sys.exit(1)
print(f"Published {len(published)}/{len(assets)} manifest artifact(s) to {dist_dir}")
PY
chown -R genesis:genesis "${DIST_DIR}" 2>/dev/null || true
echo "Download endpoints will now report the published artifacts with SHA-256 hashes."
echo "Restart genesis-api if it was started before the files existed: sudo systemctl restart genesis-api"
