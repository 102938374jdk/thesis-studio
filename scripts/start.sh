#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[ -x backend/.venv/bin/uvicorn ] && [ -f frontend/dist/index.html ] || bash scripts/setup.sh
if [ -n "${CODESPACE_NAME:-}" ]; then
  export THESIS_ALLOWED_HOSTS="${CODESPACE_NAME}-8321.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
fi
exec backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8321
