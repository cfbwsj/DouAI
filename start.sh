#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
PYTHON=python3
if [ -x .venv/bin/python ]; then PYTHON=.venv/bin/python; fi
echo "DouAI - http://localhost:${DOUAI_PORT:-8000}"
exec "$PYTHON" -B -m uvicorn main:app --host "${DOUAI_HOST:-0.0.0.0}" --port "${DOUAI_PORT:-8000}" --no-access-log
