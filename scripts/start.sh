#!/usr/bin/env bash
# Start AgentForge on Linux/macOS.
#   ./scripts/start.sh        backend serves the built UI at http://127.0.0.1:8000
#   ./scripts/start.sh --dev  backend + Vite dev server with hot reload at http://127.0.0.1:5173
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -d .venv ]; then
  echo "Run ./scripts/setup.sh first."; exit 1
fi
# shellcheck disable=SC1091
source .venv/bin/activate

if [ "${1:-}" = "--dev" ]; then
  (cd backend && python run.py --reload) &
  BACKEND_PID=$!
  trap 'kill $BACKEND_PID 2>/dev/null || true' EXIT INT TERM
  (cd frontend && npm run dev)
else
  if [ ! -f frontend/dist/index.html ]; then
    (cd frontend && npm run build)
  fi
  echo "AgentForge: http://127.0.0.1:${AGENTFORGE_PORT:-8000}  (API docs: /docs)"
  cd backend && exec python run.py
fi
