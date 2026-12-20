# KAW CLI & Batch Processing Guide (`kaw-cli`)

**KaAnubis Audio Workbench (KAW)** includes a standalone command-line and batch processing tool ([`core/kaw_cli.py`](../core/kaw_cli.py)) with native wrappers:
- **Windows:** `kaw-cli.bat`
- **Linux / macOS:** `./kaw-cli.sh`

It runs directly against KAW's isolated DSP engines (`xray_librosa_010`, `master_pedalboard_v1`) and bundled `ffmpeg`/`ffprobe` **without** starting the web server or desktop GUI.

---

## 1. Built-in `USAGE` Reference

Run without arguments or with `usage` / `--help` to print the built-in quick reference:

```bash
kaw-cli usage
kaw-cli --help
```

---

## 2. Directory Scope Rule (Database vs. Disk-Only)

`kaw-cli` automatically checks whether input or output paths fall inside KAW's managed directories (`BASE_DIR`, `media_pool`, `renders`, `import_dir`, `export_dir` from `kaw_config.json`):

| Path Location | Behavior |
| :--- | :--- |
| **Inside KAW directories** | Audio files, X-Ray metrics, mastering lineage, and renders are **registered in `catalog.db`**. |
| **Outside KAW directories** | Processed **purely on disk** (audio + `.md`/`.json`/`.html` reports written to `--out` or next to the source) **without** adding any records to `catalog.db`. |

---

## 3. Practical Usage Examples

### A. List Built-in and Saved Named Presets (`./presets/*.json`)
Presets saved from Studio (`PANEL 05 → 💾 PRESET`) are stored in `./presets/<id>.json` and immediately usable in Studio, Telegram Bot, and `kaw-cli`:
```bash
kaw-cli presets list
```

### B. Batch X-Ray Analysis & Reports (`.md` by default)
Analyze a single track or an entire folder recursively and generate Markdown (`.md`), JSON (`.json`), or standalone HTML (`.html`) reports:
```bash
# Windows (outside KAW dirs -> Disk-Only, no DB entries)
kaw-cli.bat xray "D:\Music\Album_Drafts" --out "D:\Music\Reports"

# Linux (HTML report with embedded spectrogram)
./kaw-cli.sh xray "./media_pool/track.wav" --report-format html
```

### C. Mastering with a Named Preset or Custom JSON File
```bash
# Built-in preset ID + MP3 320k output + default .md report
kaw-cli.bat master "D:\Raw\song.wav" --preset streaming_14 --format mp3_320 --out "D:\Mastered"

# User preset saved from Studio UI
./kaw-cli.sh master ./media_pool/ --preset my_vocal_air --format flac
```

### D. Mastering with Manual DSP Parameters & VST3 Inserts
Override individual DSP parameters on top of the default chain (or combine with `--preset`):
```bash
kaw-cli.bat master "D:\Raw\vocal_mix.wav" ^
  --lufs -13.5 --tp -1.0 --hpf 28 --width 1.08 --drive 0.18 ^
  --vst3 "./plugins/vst3/DragonflyHallReverb.vst3" ^
  --bit-depth 24 --format wav24 --report-format md
```

### E. Query Existing DB Assets & Reports by Short SHA-256 Hash
When working with files already stored in `catalog.db`, pass their short SHA-256 prefix (minimum 4 hex characters):
```bash
kaw-cli report 644e63ed --format html --out "./renders/"
kaw-cli info 644e63ed
```

### F. Resilient Batch Script Execution (`batch`)
Create a text file `jobs.txt` with one command per line (`#` comments are ignored).  
If any line fails, `kaw-cli` prints a structured error identifying the failing module:
```text
[ERROR] [module=w_master] (broken.wav) ...
```
and **automatically continues** with the next line!

Example `jobs.txt`:
```text
# Master album folder with Streaming Clean preset
master "D:\Album\01_intro.wav" --preset streaming_14 --format wav24 --out "D:\Album\Out"
master "D:\Album\02_verse.wav" --preset ai_deharsh --format mp3_320 --out "D:\Album\Out"

# Generate HTML report for an existing track in KAW DB by short hash
report 644e63ed --format html --out "D:\Album\Out"
```

Run the batch file:
```bash
kaw-cli.bat batch "D:\Album\jobs.txt"
```
