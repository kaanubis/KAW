#!/usr/bin/env bash
set -euo pipefail

# KaAnubis Audio Workbench (KAW) — Headless Core + Telegram Bot Launcher (Linux)

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$BASE_DIR/bin:$HOME/.local/bin:$PATH"
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

if [[ -x "$BASE_DIR/python/bin/python3" ]]; then
  "$BASE_DIR/python/bin/python3" "$BASE_DIR/core/relocate_portable.py" >/dev/null 2>&1 || true
fi

CORE_PY="$BASE_DIR/env_core/bin/python"
if [[ ! -x "$CORE_PY" ]]; then
  echo "[ERROR] env_core not found. Run ./install_kaw.sh first."
  exit 1
fi

cd "$BASE_DIR"

BIND_HOST="$("$CORE_PY" -c 'import json, pathlib; p=pathlib.Path("kaw_config.json"); d=json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}; print("0.0.0.0" if (d.get("network") or {}).get("lan_enabled") else "127.0.0.1")')"
KAW_PORT="$("$CORE_PY" -c 'import json, pathlib; p=pathlib.Path("kaw_config.json"); d=json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}; v=int((d.get("network") or {}).get("port", 8765)); print(v if 1024<=v<=65535 else 8765)')"

echo "[KAW] Starting Headless Core on http://${BIND_HOST}:${KAW_PORT} ..."
"$CORE_PY" -m uvicorn app:app --app-dir "$BASE_DIR/core" --host "$BIND_HOST" --port "$KAW_PORT" --log-level warning &
SERVER_PID=$!

cleanup() {
  echo "[KAW] Stopping Core + Bot..."
  curl -fsS -X POST "http://127.0.0.1:${KAW_PORT}/api/system/shutdown?keep_bot=false" >/dev/null 2>&1 || true
  kill "$SERVER_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

# Wait up to 20s for Core API
for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${KAW_PORT}/api/system/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "[KAW] Starting Telegram Bot..."
curl -fsS -X POST "http://127.0.0.1:${KAW_PORT}/api/bot/start" || echo "[WARN] Bot did not start (check .env TELEGRAM_BOT_TOKEN)."
echo ""
echo "[KAW] Headless Core + Bot running on port ${KAW_PORT}. Press Ctrl+C to stop."

wait "$SERVER_PID"
