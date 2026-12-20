#!/usr/bin/env bash
set -euo pipefail

# KaAnubis Audio Workbench (KAW) — Linux Online Installer & Bootstrapper
# Installs uv, static LGPL FFmpeg (if missing), Python 3.12 env_core, and core DSP engines.

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$BASE_DIR/bin"
CORE_DIR="$BASE_DIR/core"
ARCH="$(uname -m)"
NON_INTERACTIVE="${KAW_NON_INTERACTIVE:-0}"
INSTALL_GUI="${KAW_INSTALL_GUI:-auto}"

mkdir -p "$BIN_DIR" "$BASE_DIR/media_pool" "$BASE_DIR/renders" "$BASE_DIR/backups" "$BASE_DIR/logs" "$BASE_DIR/plugins/vst3" "$BASE_DIR/engines"
export PATH="$BIN_DIR:$HOME/.local/bin:$PATH"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$BASE_DIR/python}"

echo "========================================================"
echo "  KaAnubis Audio Workbench (KAW) — Linux Setup"
echo "  Target: $BASE_DIR ($ARCH)"
echo "========================================================"

# 1. Ensure curl/tar and check libatomic1 (needed by pedalboard on Linux)
for cmd in curl tar; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "[ERROR] Required tool '$cmd' not found. Please install it via your package manager."
    exit 1
  fi
done

if command -v ldconfig >/dev/null 2>&1 && ! ldconfig -p 2>/dev/null | grep -q "libatomic\.so\.1"; then
  echo "[WARN] libatomic.so.1 not found — pedalboard mastering requires it."
  echo "       Install with: sudo apt install -y libatomic1  (Debian/Ubuntu)"
  echo "                  or sudo dnf install -y libatomic   (Fedora/RHEL)"
fi

# 2. Ensure uv
if ! command -v uv >/dev/null 2>&1; then
  echo "[1/5] Downloading uv package manager..."
  case "$ARCH" in
    x86_64)  UV_ARCH="x86_64-unknown-linux-gnu" ;;
    aarch64|arm64) UV_ARCH="aarch64-unknown-linux-gnu" ;;
    *) echo "[ERROR] Unsupported architecture: $ARCH"; exit 1 ;;
  esac
  TMP_UV="$(mktemp -d)"
  curl -fsSL "https://github.com/astral-sh/uv/releases/latest/download/uv-${UV_ARCH}.tar.gz" -o "$TMP_UV/uv.tar.gz"
  tar -xzf "$TMP_UV/uv.tar.gz" -C "$TMP_UV"
  find "$TMP_UV" -name uv -type f -exec cp {} "$BIN_DIR/uv" \;
  chmod +x "$BIN_DIR/uv"
  rm -rf "$TMP_UV"
else
  echo "[1/5] uv found: $(command -v uv)"
fi

# 3. Ensure ffmpeg + ffprobe (use system if present, else download static LGPL build on x86_64)
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  if [[ "$ARCH" == "x86_64" ]]; then
    echo "[2/5] Downloading static LGPL FFmpeg (BtbN)..."
    TMP_FF="$(mktemp -d)"
    curl -fsSL "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-linux64-lgpl-8.1.tar.xz" -o "$TMP_FF/ffmpeg.tar.xz"
    tar -xJf "$TMP_FF/ffmpeg.tar.xz" -C "$TMP_FF"
    find "$TMP_FF" -name ffmpeg -type f -exec cp {} "$BIN_DIR/ffmpeg" \;
    find "$TMP_FF" -name ffprobe -type f -exec cp {} "$BIN_DIR/ffprobe" \;
    chmod +x "$BIN_DIR/ffmpeg" "$BIN_DIR/ffprobe"
    rm -rf "$TMP_FF"
  else
    echo "[WARN] Please install ffmpeg via your package manager (e.g. sudo apt install ffmpeg)."
  fi
else
  echo "[2/5] FFmpeg found: $(command -v ffmpeg)"
fi

# 4. Create env_core (Python 3.12)
echo "[3/5] Setting up env_core (Python 3.12)..."
uv python install 3.12
uv venv --clear --python 3.12 "$BASE_DIR/env_core"
CORE_PY="$BASE_DIR/env_core/bin/python"

CORE_PKGS=(
  "fastapi"
  "uvicorn[standard]"
  "aiosqlite"
  "python-multipart"
  "mutagen"
  "pydantic"
  "pillow"
)

if [[ "$INSTALL_GUI" == "1" ]] || [[ "$INSTALL_GUI" == "auto" && -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
  CORE_PKGS+=("pywebview" "pystray")
fi

uv pip install --python "$CORE_PY" "${CORE_PKGS[@]}"

# 5. Install core DSP & Bot engines
echo "[4/5] Installing core engines (xray_librosa_010, master_pedalboard_v1, bot_telegram)..."

uv venv --clear --python 3.12 "$BASE_DIR/engines/xray_librosa_010"
uv pip install --python "$BASE_DIR/engines/xray_librosa_010/bin/python" \
  librosa scipy soundfile pyloudnorm matplotlib numpy

uv venv --clear --python 3.12 "$BASE_DIR/engines/master_pedalboard_v1"
uv pip install --python "$BASE_DIR/engines/master_pedalboard_v1/bin/python" \
  pedalboard scipy soundfile pyloudnorm numpy

uv venv --clear --python 3.12 "$BASE_DIR/engines/bot_telegram"
uv pip install --python "$BASE_DIR/engines/bot_telegram/bin/python" \
  "aiogram>=3.10,<4.0" "httpx>=0.27"

# 6. Initialize config & database
echo "[5/5] Initializing kaw_config.json and catalog.db..."
"$CORE_PY" - "$CORE_DIR" <<'PY'
import asyncio, sys
sys.path.insert(0, sys.argv[1])
import config_manager, database
cfg = config_manager.load_config()
config_manager.save_config(cfg)
asyncio.run(database.init_db())
print("Config & DB initialized successfully.")
PY

chmod +x "$BASE_DIR/start_kaw.sh" "$BASE_DIR/start_kaw_bot.sh" 2>/dev/null || true

echo ""
echo "========================================================"
echo "  [OK] KAW installed successfully!"
echo "  Run Studio:       ./start_kaw.sh"
echo "  Run Headless/Bot: ./start_kaw_bot.sh"
echo "========================================================"
