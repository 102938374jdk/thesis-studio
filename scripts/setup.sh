#!/usr/bin/env bash
# Linux／macOS／Codespaces 安裝
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d backend/.venv ] || python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -q -r backend/requirements.txt
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend run build
