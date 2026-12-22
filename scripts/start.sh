#!/usr/bin/env bash
# Linux／macOS 啟動本機版
set -euo pipefail
cd "$(dirname "$0")/.."
[ -x backend/.venv/bin/uvicorn ] && [ -f frontend/dist/index.html ] || bash scripts/setup.sh
exec backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8321
