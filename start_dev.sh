#!/usr/bin/env bash
# Run from Terminal (keep window open). Uses /tmp venv — Desktop .venv often breaks on iCloud.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
VENV="/tmp/stockwellness-venv"
ENV_FILE="/Users/nishqdesai/Downloads/StockWellness.env"

if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -U pip -q
  "$VENV/bin/pip" install -q -r "$ROOT/requirements.txt"
fi

set -a
source "$ENV_FILE"
set +a
export FLASK_SKIP_DOTENV=1 PORT=5055 FLASK_DEBUG=false

echo "Open http://127.0.0.1:5055  (Ctrl+C to stop)"
exec "$VENV/bin/python" "$ROOT/app.py"