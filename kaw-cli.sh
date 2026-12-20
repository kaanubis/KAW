#!/usr/bin/env bash
set -euo pipefail
BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$BASE_DIR/bin:$HOME/.local/bin:$PATH"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
CORE_PY="$BASE_DIR/env_core/bin/python"
if [[ ! -x "$CORE_PY" ]]; then
  CORE_PY="$(command -v python3)"
fi
exec "$CORE_PY" "$BASE_DIR/core/kaw_cli.py" "$@"
