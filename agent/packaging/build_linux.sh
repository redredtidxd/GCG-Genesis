#!/usr/bin/env bash
# Build official Linux Genesis Compute Agent artifacts on a Linux host.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install --disable-pip-version-check --quiet "pyinstaller==6.22.2"
python3 build_agent.py --target linux
