#!/usr/bin/env bash
# Run backend and frontend test suites.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck disable=SC1091
[ -d .venv ] && source .venv/bin/activate
(cd backend && python -m pytest -q)
(cd frontend && npm run typecheck && npm test)
