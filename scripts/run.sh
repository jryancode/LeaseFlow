#!/usr/bin/env bash
# LeaseFlow AI — one-command local run.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "▸ Setting up LeaseFlow AI (local mode, no API keys required)…"

# Python venv
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q -r backend/requirements.txt

# Seed the database
export LEASEFLOW_DB="${LEASEFLOW_DB:-$(pwd)/data/leaseflow.db}"
export LEASEFLOW_PROVIDER="${LEASEFLOW_PROVIDER:-local}"
python -m backend.app.db.database 2>/dev/null || \
  (cd backend && python -m app.db.database)

echo "▸ Starting server at http://localhost:8000"
echo "  Open that URL, text the agent on the left, watch the board update on the right."
cd backend
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
