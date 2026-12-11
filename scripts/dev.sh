#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ] || [ ! -d node_modules ]; then
  printf 'Run bash scripts/setup.sh first.\n' >&2
  exit 1
fi
.venv/bin/python -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000 &
api_pid=$!
npm run dev &
web_pid=$!
trap 'kill "$api_pid" "$web_pid" 2>/dev/null || true' EXIT INT TERM
wait "$web_pid"
