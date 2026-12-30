#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${STOCKWELLNESS_ENV_FILE:-/Users/nishqdesai/Downloads/StockWellness.env}"
PORT="${PORT:-5055}"

cd "$ROOT"
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  python3.12 -m venv "$ROOT/.venv"
  "$ROOT/.venv/bin/pip" install -r requirements.txt 'json-repair>=0.30.0'
fi

set -a
# shellcheck source=/dev/null
source "$ENV_FILE"
set +a
export STOCKWELLNESS_ENV_FILE="$ENV_FILE"
export PORT

# Desktop PYTHONPATH breaks the venv if leftover in your shell.
exec env -u PYTHONPATH "$ROOT/.venv/bin/python" app.py