#!/usr/bin/env bash
set -euo pipefail

# KaAnubis Audio Workbench (KAW) — Linux Studio Launcher
# Usage:
#   ./start_kaw.sh            (Desktop WebView2/GTK or auto-fallback to browser)
#   ./start_kaw.sh --headless (Start FastAPI Core only on port 8765, no GUI)

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$BASE_DIR/bin:$HOME/.local/bin:$PATH"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

# Relocate portable Python venvs if bundled ./python exists
if [[ -x "$BASE_DIR/python/bin/python3" ]]; then
  "$BASE_DIR/python/bin/python3" "$BASE_DIR/core/relocate_portable.py" >/dev/null 2>&1 || true
fi

CORE_PY="$BASE_DIR/env_core/bin/python"
if [[ ! -x "$CORE_PY" ]]; then
  echo "[ERROR] env_core not found. Run ./install_kaw.sh first."
  exit 1
fi

cd "$BASE_DIR"

if [[ "${1:-}" == "--headless" ]]; then
  BIND_HOST="$("$CORE_PY" -c 'import json, pathlib; p=pathlib.Path("kaw_config.json"); d=json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}; print("0.0.0.0" if (d.get("network") or {}).get("lan_enabled") else "127.0.0.1")')"
  echo "[KAW] Starting Headless Core on http://${BIND_HOST}:8765 ..."
  exec "$CORE_PY" -m uvicorn app:app --app-dir "$BASE_DIR/core" --host "$BIND_HOST" --port 8765
else
  exec "$CORE_PY" "$BASE_DIR/core/kaw_desktop.py"
fi
