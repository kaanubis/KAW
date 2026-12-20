> 🌐 **Language:** **English (Default)** · [Українська](docs/README.uk.md) · [Русский](docs/README.ru.md)

# KaAnubis Audio Workbench (KAW) `v0.1.0-beta`

[![License: MIT](https://img.shields.io/badge/License-MIT-00E5FF.svg)](LICENSE)
[![Platform: Windows 10/11](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0284C7.svg)](#quick-start)
[![Python 3.12](https://img.shields.io/badge/Python-3.12%20%28uv%20isolated%29-2DD4BF.svg)](#architecture)

**KaAnubis Audio Workbench (KAW)** is a local, standalone desktop audio workstation for Windows 10/11 built for **technical audio analysis (X-Ray), non-destructive A/B/R comparison with Loudness Match, 7-stage mastering + 64-bit VST3 hosting, karaoke subtitle sync, Beat Grid, GPU stem/MIDI decomposition, LAN Mobile Companion Mode, and a detachable Telegram bot**.

Designed for high responsiveness on mid-range hardware (16 GB RAM, 4 GB VRAM NVIDIA GPU) with **zero browser chrome and zero console windows** (native Windows WebView2 shell + optional system tray).

![KAW Studio Main View](docs/screenshots/01_studio_main.png)

---

## Key Features

- **Native Desktop Shell & System Tray:** Standalone Windows WebView2 window (`KAW_Studio.vbs`) with zero console windows, optional system tray icon (`Settings → Desktop Shell`), and Attach Mode for background Headless Core.
- **Sample-Accurate A/B/R Player:** Instant glitch-free switching between Source (`A`), Render (`B`), and Reference (`R`) with **ITU-R BS.1770 Loudness Match**, Audit Filters (`SUB`, `MID`, `HIGH`, `MONO`), `DIM -18 dB`, 60 FPS 6-Band RTA, Goniometer, Phase Correlation, smooth sample-level zoom, `Alt+Drag` panning, and pause-mode keyboard navigation (`←/→`, `Shift+←/→`, `Ctrl+↑/↓`).
- **Audio X-Ray & Reports:** Automated Integrated/Short-Term LUFS, 4x True Peak (dBTP), Crest Factor, Phase Correlation, 6-band spectral energy, BPM + beat times, Krumhansl-Schmuckler Key detection, high-res spectrogram, and `.HTML` / `.MD` / `.JSON` reports with full edit history.
- **7-Stage Mastering Rack + Native 64-Bit VST3 Host:** Subtractive EQ, M/S & Bass Mono, 3-band Linkwitz-Riley Multiband, Analog Saturator & Glue, Reference Spectral Match (`Slot R`), **Stage 6.5 VST3 Plugin Inserts** (with native **`🎛 UI`** window & binary `raw_state` persistence), and 2-pass Target LUFS + 4x True Peak Limiter + TPDF Dither. Supports **Region-Based In-Place Mastering** (`APPLY TO SELECTION`) with raised-cosine crossfades.
- **Karaoke Subtitles & Beat Grid:** `.SRT` / `.LRC` / `.VTT` sync (`BIND SELECTION → LINE`, `F8/F9` tap-to-sync), OpenType `GPOS mark` fonts for stress marks/diacritics, 100-step layout-independent Undo/Redo, vertical docking (`LEFT`/`RIGHT`), plus interactive Beat Grid & section markers.
- **Chronological Library & Project Explorer:** Strict per-track project trees (`Original → X-Ray → Lyrics → Render → Report`), collapsible summary cards (`versions`, `reports`, `Lyrics`, `✈ TG`), sorting & filters, tag editor with metadata embedding on export (`WAV 24/16`, `FLAC`, `MP3 320k`), and keyboard-driven `Project Explorer [F2]`.
- **Optional GPU Stems & MIDI (1-Click Install):** Isolated `uv` CUDA engines for **Demucs v4** (4 stems, 4 GB VRAM safe), **BS-Roformer** (vocal/instrumental), and **Basic Pitch** (Audio-to-MIDI Piano Roll + `.MID` export).
- **LAN Mobile Companion & Detachable Telegram Bot:** Touch-friendly mobile UI (`<= 720px` or `/?mode=mobile`) secured by 6-digit PIN + strict Local-Only Guard; standalone Telegram bot (`start_kaw_bot.bat`) with `/recent`, `/lan`, `/status`, `/pair`, customizable mastering preset menu, and metadata preservation.
- **4 Built-in Themes & Localization:** `Factory Laser`, `Obsidian Broadcast`, `Vintage Phosphor CRT`, and light **`Studio Daylight`**, `1 COL / 2 COL` widescreen cockpit, dynamic **`PANEL HELP`** with dwell-timed hover balloons, and instant **`EN / UA / RU`** UI switching.

---

## Interface Gallery

| Studio `2 COL` Cockpit & Mastering Rack | Collapsible Project Library |
| :---: | :---: |
| ![Studio 2 COL](docs/screenshots/02_studio_mastering_vst3.png) | ![Library](docs/screenshots/03_library.png) |

| Settings & Engine Control Center | Mobile Companion Mode (LAN) |
| :---: | :---: |
| ![Settings](docs/screenshots/04_settings.png) | ![Mobile](docs/screenshots/05_mobile_companion.png) |

---

## Quick Start (Windows 10/11 x64)

### Option A — Portable Edition *(Zero Setup)*
1. Download **`KAW-0.1.0-beta-Portable-win64.zip`** from [GitHub Releases](https://github.com/kaanubis/KAW/releases).
2. Extract to any folder (e.g., `D:\Audio\KAW`).
3. Double-click **`KAW_Studio.vbs`** (or `start_kaw.bat`).
   - Includes standalone Python 3.12, static LGPL FFmpeg, `uv`, X-Ray, Mastering Rack, Telegram Bot, and free VST3 plugins (*Dragonfly Reverb* + *Airwindows Consolidated*).
   - Optional GPU Stems/MIDI engines can be installed in 1 click under **Settings → Engines**.

### Option B — Minimal Online Installer (Windows)
1. Download **`KAW-0.1.0-beta-Online-Setup.zip`** (or clone this repository).
2. Run **`install_kaw.bat`**, choose installation & export folders and desired modules.
3. Launch via the Desktop shortcut **KAW Studio** or `KAW_Studio.vbs`.

### Option C — Linux (x86_64 / WSL2)
1. Ensure `libatomic1` is installed (`sudo apt install -y libatomic1` on Debian/Ubuntu; for native desktop window instead of browser fallback, also install WebKit2GTK `gir1.2-webkit2-4.1`).
2. Clone the repository (or unpack **`KAW-0.1.0-beta-Portable-linux-x86_64.tar.gz`** from Releases) and run:
   ```bash
   chmod +x install_kaw.sh start_kaw.sh start_kaw_bot.sh
   ./install_kaw.sh
   ./start_kaw.sh              # Desktop GUI / Browser
   ./start_kaw.sh --headless   # Headless FastAPI Core only
   ./start_kaw_bot.sh          # Headless Core + Telegram Bot (see core/kaw-bot.service for systemd)
   ```

---

## What's Inside Each Build (Out of the Box vs. Optional Downloads)

| Package / Build | Included Out of the Box (Works Immediately) | Downloaded Separately / On Demand |
| :--- | :--- | :--- |
| **`Portable-win64.zip`** *(~344 MB)* | Standalone Python 3.12, `uv`, static LGPL `ffmpeg`/`ffprobe`, `env_core` (FastAPI + WebView2 + Tray), **Audio X-Ray** (`xray_librosa_010`), **7-Stage Mastering Rack + VST3 Host** (`master_pedalboard_v1`), **Telegram Bot engine** (`bot_telegram`), and free VST3 plugins (*Dragonfly Reverb* + *Airwindows Consolidated*). Works offline right after extraction. | Heavy AI engines (**Demucs v4**, **BS-Roformer**, **Basic Pitch MIDI** — 1-click install in *Settings → Engines*), extra VST3 catalog packs (*DISTRHO DPF*), your own 64-bit VST3 plugins, and your `@BotFather` Telegram token. |
| **`Online-Setup.zip`** *(~1.2 MB)* / `git clone` | KAW source code, launchers (`install_kaw.bat` / `install_kaw.sh`), themes, and documentation. | On first run, the installer downloads `uv`, static LGPL `ffmpeg`/`ffprobe`, Python 3.12 + `env_core`, and your chosen modules (X-Ray, Mastering Rack, Telegram Bot, free VST3 pack). AI Stems/MIDI engines remain optional 1-click installs in Settings. |
| **`Portable-linux-x86_64.tar.gz`** | Standalone Linux runtime, `uv`, core server, base engines (`X-Ray`, `Master`, `Bot`), and `systemd` service template (`core/kaw-bot.service`). | System dependency `libatomic1` (and optional `gir1.2-webkit2-4.1` for native window), optional GPU Stems/MIDI engines, and Linux-native `.vst3` plugins. |

> **Why aren't GPU Stems/MIDI bundled?** PyTorch + CUDA (`Demucs v4`, `BS-Roformer`) and `Basic Pitch` require ~3–7 GB of extra dependencies and model weights. Keeping them as optional 1-click `uv` engines keeps the base release fast and lightweight.

---

## Platform-Specific Notes

- **Windows 10 / 11 (x64) — Primary Platform:**
  - Zero-console native **WebView2** desktop window (`KAW_Studio.vbs` / `start_kaw.bat`) with optional Windows System Tray icon.
  - Full **native 64-bit VST3 plugin GUI** (`🎛 UI`) with binary `raw_state` persistence and scanning of `./plugins/vst3/` + `C:\Program Files\Common Files\VST3`.
  - NVIDIA CUDA GPU acceleration tuned for 4 GB VRAM cards (e.g., RTX 3050 Ti) with strict `GPU Semaphore(1)` and automatic OOM fallback.
- **Linux (x86_64) & WSL2:**
  - Requires `libatomic1`. Native desktop window requires WebKit2GTK (`gir1.2-webkit2-4.1`); otherwise KAW cleanly opens in your default browser or runs headless (`./start_kaw.sh --headless`).
  - Ideal for 24/7 background **Headless Core + Telegram Bot** via `systemd` (`core/kaw-bot.service`).
  - VST3 plugins must be **Linux x86_64 `.vst3` builds** (Windows `.vst3` binaries are not compatible with Linux). Opening native VST3 plugin windows (`🎛 UI`) requires an active X11/Wayland display; in headless/WSL2 environments without GUI, auto-generated parameter sliders remain available.
- **Mobile & Tablets (iOS / Android via LAN):**
  - No app installation needed — open `http://<LAN_IP>:8765/?mode=mobile` (or send `/lan` to your Telegram bot for a ready link + PIN).
  - Protected by a 6-digit PIN (`HttpOnly` cookie) and **Local-Only Guard (`403`)** that blocks host OS control, shutdown/restart, and native VST3 windows from remote devices.

---

## Security Policy, Issue Priorities & Feedback

- **Priority #1 — Security Issues:** Reports regarding security vulnerabilities (LAN authentication, Local-Only Guard, path traversal, token handling, process isolation) are always reviewed and addressed **first**.
- **Priority #2 — Features & Enhancements:** Requests for changing or extending functionality are considered **second**, after security and stability fixes.
- **Feedback & Real-World Stories:** I genuinely welcome your feedback, bug reports, and especially **real-world examples of how KAW helped you in practice** (mastering workflows, AI track cleanup, karaoke sync, stem extraction, or audio archiving). Feel free to open an Issue or Discussion, or reach out via email!

---

## Architecture

```mermaid
flowchart LR
  UI["Native WebView2 UI / Mobile LAN"] <--> API["FastAPI Core (127.0.0.1:8765)"]
  TG["Telegram Bot (aiogram 3)"] <--> API
  API --> DB["SQLite WAL (catalog.db) + CAS media_pool/"]
  API --> WM["WorkerManager (CPU=2, GPU=1 Semaphores)"]
  WM --> W1["w_xray.py (Librosa / pyloudnorm)"]
  WM --> W2["w_master.py (Pedalboard + VST3 Host)"]
  WM --> W3["w_stems.py (Demucs / BS-Roformer CUDA)"]
  WM --> W4["w_midi.py (Basic Pitch)"]
```

## Main Hotkeys

| Shortcut | Action |
| :--- | :--- |
| `Space` | Play / Pause |
| `Tab` | Instant A ↔ B switch |
| `L` / `M` / `D` | Loop / Mono Check / DIM -18 dB |
| `Shift + Drag` | Select Loop / Region on waveform |
| `Alt + Drag` / `Shift + Wheel` | Pan zoomed waveform horizontally |
| `←` / `→` *(paused, waveform focused)* | Step playhead by 1 grid section (or beat) |
| `Shift + ←` / `→` *(paused)* | Grow/shrink selection by section |
| `Ctrl + ↓` / `Ctrl + ↑` *(zoomed, paused)* | Center waveform on playhead / Jump playhead to center |
| `F2` / `Ctrl + B` | Toggle Project Explorer |
| `F8` / `F9` | Tap-to-Sync Lyrics Start / End |

---

## Documentation
- [CLI & Batch Guide](docs/CLI_GUIDE.md) · [User Guide (RU)](docs/USER_GUIDE.md) · [Architecture](docs/ARCHITECTURE.md) · [API Reference](docs/API_REFERENCE.md) · [Roadmap & Changelog](docs/FEATURES_AND_ROADMAP.md)
- Localized READMEs: [Українська](docs/README.uk.md) · [Русский](docs/README.ru.md)

## Author & Open-Source License
- **Author:** KaAnubis (`kaanubis@gmail.com`)
- **License:** MIT License — see [LICENSE](LICENSE) and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for all bundled and optional open-source dependencies.
