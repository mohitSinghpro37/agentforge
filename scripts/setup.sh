#!/usr/bin/env bash
# One-time setup for Linux/macOS: Python virtualenv, backend dependencies, frontend build.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
"$PYTHON" - <<'PY'
import sys
if sys.version_info < (3, 12):
    sys.exit(f"Python 3.12+ is required (found {sys.version.split()[0]})")
PY
command -v node >/dev/null || { echo "Node.js 18+ is required (https://nodejs.org)"; exit 1; }

if [ ! -d .venv ]; then
  "$PYTHON" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --upgrade pip >/dev/null
pip install -r backend/requirements.txt -r backend/requirements-dev.txt

(cd frontend && npm ci && npm run build)

[ -f .env ] || cp .env.example .env
echo
echo "Setup complete. Start AgentForge with: ./scripts/start.sh"
