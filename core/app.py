"""KaAnubis Audio Workbench (KAW) - FastAPI Core Server."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import mimetypes
import os
import re
import shutil
import subprocess
import time
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mutagen import File as MutagenFile
from pydantic import BaseModel

import bot_manager as bot_mod
import config_manager
import database
import kaw_logger
import plugin_manager
import report_generator
import subtitles
from engine_manager import EngineManager
from platform_utils import open_in_os, reveal_in_os, subproc_kwargs, venv_python
from worker_manager import WorkerManager

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
BIN_DIR = BASE_DIR / "bin"
if BIN_DIR.exists():
    os.environ["PATH"] = str(BIN_DIR) + os.pathsep + os.environ.get("PATH", "")
if (BASE_DIR / "python").exists():
    os.environ.setdefault("UV_PYTHON_INSTALL_DIR", str(BASE_DIR / "python"))
THEMES_DIR = BASE_DIR / "themes"
MEDIA_POOL_DIR = BASE_DIR / "media_pool"
RENDERS_DIR = BASE_DIR / "renders"
CACHE_DIR = BASE_DIR / ".cache"
STATIC_DIR = CORE_DIR / "static"

FACTORY_THEME_FILE = "factory_laser.json"
USER_DEFAULT_THEME_FILE = "user_default.json"
PROTECTED_THEMES = {FACTORY_THEME_FILE}

ALLOWED_AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".aiff", ".opus"}
ALLOWED_VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi"}
TEXT_SUBTITLE_CODECS = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text"}
SERVER_BOOT_ID = os.urandom(6).hex()
log = kaw_logger.get_logger("core")
log.info("=== KAW Core module loaded (boot_id=%s, pid=%s) ===", SERVER_BOOT_ID, os.getpid())


class ConnectionManager:
    def __init__(self) -> None:
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, event: str, payload: dict[str, Any]) -> None:
        message = json.dumps({"event": event, "payload": payload}, ensure_ascii=False)
        dead: list[WebSocket] = []
        for ws in list(self.active):
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active.discard(ws)


ws_manager = ConnectionManager()
worker_manager = WorkerManager(ws_manager.broadcast)
engine_manager = EngineManager(ws_manager.broadcast)
bot_manager = bot_mod.BotManager(ws_manager.broadcast)

MASTER_PRESETS: dict[str, dict[str, Any]] = {
    "streaming_14": {
        "name": "Streaming Clean (-14 LUFS)",
        "recipe": {
            "trim": {"bypass": False, "input_trim_db": 0.0},
            "eq": {"bypass": False, "hpf_hz": 26, "cut1_hz": 300, "cut1_db": -1.2, "cut1_q": 2.0, "cut2_hz": 4200, "cut2_db": -1.0, "cut2_q": 2.5, "low_shelf_db": 0.0, "high_shelf_db": 0.8},
            "ms": {"bypass": False, "bass_mono_hz": 115, "stereo_width": 1.05},
            "multiband": {"bypass": False, "low_thresh_db": -18, "low_ratio": 1.8, "mid_thresh_db": -18, "mid_ratio": 1.6, "high_thresh_db": -20, "high_ratio": 2.0},
            "glue": {"bypass": False, "sat_drive": 0.15, "glue_thresh_db": -14, "glue_ratio": 1.6},
            "reference": {"bypass": True, "ref_mix": 0},
            "limiter": {"bypass": False, "target_lufs": -14.0, "ceiling_dbtp": -1.0},
            "bit_depth": 24,
        },
    },
    "club_95": {
        "name": "Club / Electronic (-9.5 LUFS)",
        "recipe": {
            "trim": {"bypass": False, "input_trim_db": 0.0},
            "eq": {"bypass": False, "hpf_hz": 28, "cut1_hz": 280, "cut1_db": -1.8, "cut1_q": 2.2, "cut2_hz": 4000, "cut2_db": -1.5, "cut2_q": 2.5, "low_shelf_db": 1.5, "high_shelf_db": 1.2},
            "ms": {"bypass": False, "bass_mono_hz": 125, "stereo_width": 1.12},
            "multiband": {"bypass": False, "low_thresh_db": -16, "low_ratio": 2.5, "mid_thresh_db": -16, "mid_ratio": 2.0, "high_thresh_db": -18, "high_ratio": 2.5},
            "glue": {"bypass": False, "sat_drive": 0.30, "glue_thresh_db": -12, "glue_ratio": 2.2},
            "reference": {"bypass": True, "ref_mix": 0},
            "limiter": {"bypass": False, "target_lufs": -9.5, "ceiling_dbtp": -1.0},
            "bit_depth": 24,
        },
    },
    "ai_deharsh": {
        "name": "AI Track De-Harsh (Suno/Udio Fix)",
        "recipe": {
            "trim": {"bypass": False, "input_trim_db": 0.0},
            "eq": {"bypass": False, "hpf_hz": 28, "cut1_hz": 320, "cut1_db": -2.0, "cut1_q": 1.8, "cut2_hz": 4500, "cut2_db": -2.8, "cut2_q": 2.2, "low_shelf_db": 0.5, "high_shelf_db": 1.0},
            "ms": {"bypass": False, "bass_mono_hz": 120, "stereo_width": 1.08},
            "multiband": {"bypass": False, "low_thresh_db": -18, "low_ratio": 2.0, "mid_thresh_db": -17, "mid_ratio": 1.8, "high_thresh_db": -22, "high_ratio": 3.2},
            "glue": {"bypass": False, "sat_drive": 0.22, "glue_thresh_db": -14, "glue_ratio": 1.8},
            "reference": {"bypass": True, "ref_mix": 0},
            "limiter": {"bypass": False, "target_lufs": -13.0, "ceiling_dbtp": -1.0},
            "bit_depth": 24,
        },
    },
    "wall_of_sound": {
        "name": "Стена звука (-9 LUFS)",
        "recipe": {
            "trim": {"bypass": False, "input_trim_db": 0.0},
            "eq": {"bypass": False, "hpf_hz": 30, "cut1_hz": 300, "cut1_db": -1.0, "cut1_q": 1.5, "cut2_hz": 3800, "cut2_db": -1.2, "cut2_q": 2.0, "low_shelf_db": 1.8, "high_shelf_db": 1.5},
            "ms": {"bypass": False, "bass_mono_hz": 120, "stereo_width": 1.15},
            "multiband": {"bypass": False, "low_thresh_db": -15, "low_ratio": 2.8, "mid_thresh_db": -15, "mid_ratio": 2.5, "high_thresh_db": -18, "high_ratio": 2.8},
            "glue": {"bypass": False, "sat_drive": 0.35, "glue_thresh_db": -12, "glue_ratio": 2.5},
            "reference": {"bypass": True, "ref_mix": 0},
            "limiter": {"bypass": False, "target_lufs": -9.0, "ceiling_dbtp": -1.0},
            "bit_depth": 24,
        },
    },
    "more_air": {
        "name": "Больше воздуха (Acoustic / Classical)",
        "recipe": {
            "trim": {"bypass": False, "input_trim_db": 0.0},
            "eq": {"bypass": False, "hpf_hz": 24, "cut1_hz": 260, "cut1_db": -1.2, "cut1_q": 1.8, "cut2_hz": 4200, "cut2_db": -0.6, "cut2_q": 2.2, "low_shelf_db": 0.0, "high_shelf_db": 1.6},
            "ms": {"bypass": False, "bass_mono_hz": 100, "stereo_width": 1.10},
            "multiband": {"bypass": False, "low_thresh_db": -20, "low_ratio": 1.5, "mid_thresh_db": -20, "mid_ratio": 1.4, "high_thresh_db": -22, "high_ratio": 1.6},
            "glue": {"bypass": False, "sat_drive": 0.05, "glue_thresh_db": -16, "glue_ratio": 1.5},
            "reference": {"bypass": True, "ref_mix": 0},
            "limiter": {"bypass": False, "target_lufs": -14.0, "ceiling_dbtp": -1.0},
            "bit_depth": 24,
        },
    },
    "deep_bass": {
        "name": "Мощные басы (Focused Low-End)",
        "recipe": {
            "trim": {"bypass": False, "input_trim_db": 0.0},
            "eq": {"bypass": False, "hpf_hz": 26, "cut1_hz": 340, "cut1_db": -2.0, "cut1_q": 1.8, "cut2_hz": 4200, "cut2_db": -0.8, "cut2_q": 2.0, "low_shelf_db": 3.0, "high_shelf_db": 0.8},
            "ms": {"bypass": False, "bass_mono_hz": 130, "stereo_width": 1.06},
            "multiband": {"bypass": False, "low_thresh_db": -16, "low_ratio": 2.6, "mid_thresh_db": -18, "mid_ratio": 1.8, "high_thresh_db": -20, "high_ratio": 2.0},
            "glue": {"bypass": False, "sat_drive": 0.28, "glue_thresh_db": -14, "glue_ratio": 2.0},
            "reference": {"bypass": True, "ref_mix": 0},
            "limiter": {"bypass": False, "target_lufs": -11.0, "ceiling_dbtp": -1.0},
            "bit_depth": 24,
        },
    },
}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    for d in (THEMES_DIR, MEDIA_POOL_DIR, RENDERS_DIR, CACHE_DIR, STATIC_DIR):
        d.mkdir(parents=True, exist_ok=True)
    await database.init_db()
    # Ensure user_default.json exists
    user_theme = THEMES_DIR / USER_DEFAULT_THEME_FILE
    factory_theme = THEMES_DIR / FACTORY_THEME_FILE
    if not user_theme.exists() and factory_theme.exists():
        shutil.copyfile(factory_theme, user_theme)
    yield


app = FastAPI(title="KaAnubis Audio Workbench (KAW)", version="0.1.0-beta", lifespan=lifespan)

CONTROL_LEASE: dict[str, Any] = {"controller_id": None, "label": "Local Host"}
_PIN_FAILS: dict[str, list[float]] = {}

LOCAL_ONLY_EXACT = {
    "/api/network/regenerate-pin",
    "/api/desktop/config",
    "/api/help/config",
    "/api/ui/config",
    "/api/themes/save",
    "/api/plugins/vst3/params",
    "/api/plugins/vst3/install",
    "/api/plugins/vst3/module",
    "/api/plugins/vst3/toggle",
    "/api/plugins/vst3/editor",
    "/api/plugins/vst3/editor/close",
}

SAFE_EXTERNAL_EXTS = {
    ".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".aiff", ".opus",
    ".mid", ".midi", ".txt", ".md", ".srt", ".lrc", ".vtt", ".html", ".json",
    ".png", ".jpg", ".jpeg", ".pdf",
}


def _is_local_only_endpoint(method: str, path: str) -> bool:
    """Strict Local-Only Guard: blocks host OS, config mutation, bot, engine install/delete, and VST3 management from remote LAN IPs."""
    m = method.upper()
    if path in LOCAL_ONLY_EXACT:
        return True
    if path == "/api/config" and m != "GET":
        return True
    if path.startswith("/api/system/") and path != "/api/system/health":
        return True
    if path.startswith("/api/bot/"):
        return True
    if path.startswith("/api/themes/") and m == "DELETE":
        return True
    if path.startswith("/api/plugins/vst3/") and m == "DELETE":
        return True
    if path.startswith("/api/engines/") and (
        path.endswith("/install") or path.endswith("/toggle") or m == "DELETE"
    ):
        return True
    return False


def _is_local_request(request: Request) -> bool:
    host = request.client.host if request.client else None
    return host in ("127.0.0.1", "::1", "localhost")


def _pin_cookie_token(pin: str, salt: str = "") -> str:
    return hashlib.sha256(f"kaw-lan-v2:{salt}:{pin}".encode("utf-8")).hexdigest()[:32]


@app.middleware("http")
async def security_and_cache_middleware(request: Request, call_next):
    path = request.url.path
    is_local = _is_local_request(request)

    if not is_local:
        # 1. Local-Only Guard: forbid host OS / config / bot / engine / VST3 control from remote LAN IPs
        if _is_local_only_endpoint(request.method, path):
            return JSONResponse({"detail": "Forbidden for remote LAN clients (Local-Only Guard)"}, status_code=403)

        # 2. 6-digit PIN cookie auth for remote LAN clients (fail-closed if PIN empty)
        if path not in ("/lan-auth", "/api/auth/pin") and not path.startswith("/static/css/"):
            cfg = config_manager.load_config()
            net = cfg.get("network") or {}
            real_pin = str(net.get("pin", "")).strip()
            salt = str(net.get("cookie_salt", ""))
            expected = _pin_cookie_token(real_pin, salt) if real_pin else ""
            cookie_val = request.cookies.get("kaw_lan_auth", "")
            if not expected or not hmac.compare_digest(cookie_val, expected):
                if path.startswith("/api/"):
                    return JSONResponse({"detail": "LAN PIN authentication required"}, status_code=401)
                return RedirectResponse(url="/lan-auth", status_code=302)

    try:
        response = await call_next(request)
    except Exception as exc:
        log.exception("Unhandled exception on %s %s: %s", request.method, path, exc)
        return JSONResponse({"detail": f"Internal Server Error: {exc}"}, status_code=500)
    if response.status_code >= 400 and path != "/api/system/client-log":
        log.warning("HTTP %s on %s %s", response.status_code, request.method, path)
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _probe_audio_ffprobe(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {}
    cmd = [
        ffprobe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            **subproc_kwargs(),
        )
        if proc.returncode != 0:
            return {}
        data = json.loads(proc.stdout)
        audio_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
        fmt = data.get("format", {})
        return {
            "duration_sec": float(fmt.get("duration") or audio_stream.get("duration") or 0.0),
            "sample_rate": int(audio_stream.get("sample_rate") or 0),
            "channels": int(audio_stream.get("channels") or 0),
            "codec": audio_stream.get("codec_name", ""),
            "bit_depth": audio_stream.get("bits_per_raw_sample") or audio_stream.get("bits_per_sample") or "",
            "bit_rate": int(fmt.get("bit_rate") or audio_stream.get("bit_rate") or 0),
            "format_tags": fmt.get("tags", {}),
        }
    except Exception:
        return {}


def _extract_audio_and_subs_from_video(video_path: Path, out_dir: Path) -> tuple[Path, str, str]:
    """Safely extract first audio track (and optional text subtitles) from a video container.

    Video stream is completely discarded. Uses zero-reencode stream copy when safe (<=2ch standard codec),
    otherwise downmixes to 2-channel FLAC so X-Ray/Web Audio stay predictable and lightweight.
    Returns (extracted_audio_path, audio_ext, extracted_kaw_lyrics).
    """
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("ffmpeg/ffprobe are required to extract audio from video containers")

    probe_proc = subprocess.run(
        [ffprobe, "-v", "quiet", "-print_format", "json", "-show_streams", str(video_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        **subproc_kwargs(),
    )
    if probe_proc.returncode != 0:
        raise ValueError("Failed to inspect video container via ffprobe")

    streams = json.loads(probe_proc.stdout or "{}").get("streams", [])
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not audio_stream:
        raise ValueError("No audio stream found in video container")

    codec = str(audio_stream.get("codec_name") or "").lower()
    channels = int(audio_stream.get("channels") or 2)
    copy_map = {
        "aac": ".m4a",
        "opus": ".opus",
        "mp3": ".mp3",
        "flac": ".flac",
        "vorbis": ".ogg",
        "pcm_s16le": ".wav",
        "pcm_s24le": ".wav",
    }

    if channels <= 2 and codec in copy_map:
        out_ext = copy_map[codec]
        out_audio = out_dir / f"extracted{out_ext}"
        cmd = [ffmpeg, "-y", "-v", "error", "-i", str(video_path), "-map", "0:a:0", "-vn", "-sn", "-c:a", "copy", str(out_audio)]
    else:
        out_ext = ".flac"
        out_audio = out_dir / "extracted.flac"
        cmd = [
            ffmpeg, "-y", "-v", "error", "-i", str(video_path),
            "-map", "0:a:0", "-vn", "-sn", "-ac", "2", "-c:a", "flac", "-compression_level", "3", str(out_audio),
        ]

    ext_proc = subprocess.run(cmd, capture_output=True, timeout=180, **subproc_kwargs())
    if ext_proc.returncode != 0 or not out_audio.exists() or out_audio.stat().st_size == 0:
        err = ext_proc.stderr.decode("utf-8", errors="replace").strip()[-300:]
        raise ValueError(f"Audio extraction failed: {err or 'unknown ffmpeg error'}")

    # Optional: extract first text-based subtitle stream (never raster PGS/VobSub)
    extracted_lyrics = ""
    text_sub = next(
        (s for s in streams if s.get("codec_type") == "subtitle" and str(s.get("codec_name") or "").lower() in TEXT_SUBTITLE_CODECS),
        None,
    )
    if text_sub is not None:
        sub_idx = text_sub.get("index")
        try:
            sub_proc = subprocess.run(
                [ffmpeg, "-v", "error", "-i", str(video_path), "-map", f"0:{sub_idx}", "-f", "srt", "pipe:1"],
                capture_output=True,
                timeout=30,
                **subproc_kwargs(),
            )
            if sub_proc.returncode == 0 and sub_proc.stdout:
                raw_srt = sub_proc.stdout.decode("utf-8", errors="replace")
                # Strip ASS/SSA inline style tags like {\pos(x,y)} or {\i1}
                raw_srt = re.sub(r"\{\\[^}]*\}", "", raw_srt)
                extracted_lyrics = subtitles.import_subtitles_to_kaw(raw_srt, "srt").strip()
        except Exception:
            extracted_lyrics = ""

    return out_audio, out_ext, extracted_lyrics


def _is_garbled_text(text: str) -> bool:
    """Detect Latin-1 placeholder corruption like '····· ········· ····' or '?????'."""
    stripped = text.strip()
    if not stripped:
        return True
    non_space = [ch for ch in stripped if not ch.isspace()]
    if not non_space:
        return True
    bad = sum(1 for ch in non_space if ch in ("·", "\u00b7", "?", "\ufffd", "\x00"))
    return (bad / len(non_space)) > 0.5


def _pick_best_text(candidates: list[str]) -> str:
    """Pick the best non-garbled text candidate, preferring clean Unicode strings."""
    cleaned = [c.strip() for c in candidates if c and c.strip()]
    if not cleaned:
        return ""
    valid = [c for c in cleaned if not _is_garbled_text(c)]
    pool = valid if valid else cleaned
    return max(pool, key=len)


def _format_sylt_to_lrc(frame: Any) -> str:
    """Convert an ID3 SYLT frame into LRC timestamped lyrics."""
    lines: list[str] = []
    entries = getattr(frame, "text", None) or []
    fmt = getattr(frame, "format", 2)  # 2 = milliseconds
    for item in entries:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        seg_text, ts = str(item[0]), item[1]
        if fmt == 2 and isinstance(ts, (int, float)):
            total_sec = ts / 1000.0
            mins = int(total_sec // 60)
            secs = total_sec % 60
            lines.append(f"[{mins:02d}:{secs:05.2f}] {seg_text.strip()}")
        else:
            lines.append(seg_text.strip())
    return "\n".join(line for line in lines if line)


_ID3_FRAME_MAP: dict[str, str] = {
    "TIT2": "title",
    "TPE1": "artist",
    "TPE2": "albumartist",
    "TALB": "album",
    "TDRC": "date",
    "TYER": "date",
    "TCON": "genre",
    "TRCK": "tracknumber",
    "TIT3": "version",
    "TSSE": "encoder",
    "TBPM": "bpm",
    "TKEY": "initialkey",
    "TCOM": "composer",
    "TEXT": "lyricist",
    "TPUB": "publisher",
    "TCOP": "copyright",
    "TLAN": "language",
}

_MP4_ATOM_MAP: dict[str, str] = {
    "\u00a9nam": "title",
    "\u00a9ART": "artist",
    "aART": "albumartist",
    "\u00a9alb": "album",
    "\u00a9day": "date",
    "\u00a9gen": "genre",
    "\u00a9too": "encoder",
    "\u00a9wrt": "composer",
    "cprt": "copyright",
    "tmpo": "bpm",
}


def _extract_mutagen_tags(path: Path) -> dict[str, Any]:
    """Extract normalized tags, lyrics (USLT/SYLT/©lyr/LYRICS), comments, and cover info."""
    tags: dict[str, Any] = {}
    comments: list[str] = []
    lyrics_candidates: list[str] = []
    sylt_candidates: list[str] = []

    # 1) Easy mode first for standard Vorbis/FLAC/ID3 normalized names
    try:
        mf_easy = MutagenFile(str(path), easy=True)
        if mf_easy is not None:
            for k, v in (mf_easy.tags or {}).items():
                kl = str(k).strip()
                # Skip raw ID3 frame names (e.g. WAV ID3) here; handle them cleanly in raw pass
                if kl in _ID3_FRAME_MAP or kl.startswith(("COMM", "USLT", "SYLT", "APIC", "TXXX")):
                    continue
                val = ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)
                if val.strip():
                    tags[kl.lower()] = val.strip()
            if mf_easy.info:
                tags.setdefault("_length", round(float(getattr(mf_easy.info, "length", 0.0)), 3))
                tags.setdefault("_sample_rate", int(getattr(mf_easy.info, "sample_rate", 0)))
                tags.setdefault("_channels", int(getattr(mf_easy.info, "channels", 0)))
    except Exception:
        pass

    # 2) Raw mode for full ID3 (USLT, SYLT, COMM, TXXX, APIC), MP4 (©lyr, ©cmt, covr), WAV ID3, etc.
    try:
        mf_raw = MutagenFile(str(path), easy=False)
        if mf_raw is not None:
            if mf_raw.info:
                tags.setdefault("_length", round(float(getattr(mf_raw.info, "length", 0.0)), 3))
                tags.setdefault("_sample_rate", int(getattr(mf_raw.info, "sample_rate", 0)))
                tags.setdefault("_channels", int(getattr(mf_raw.info, "channels", 0)))

            # FLAC embedded pictures
            pictures = getattr(mf_raw, "pictures", None)
            if pictures:
                pic = pictures[0]
                tags["_has_cover"] = True
                tags["_cover_mime"] = getattr(pic, "mime", "image/jpeg")
                tags["_cover_size"] = len(getattr(pic, "data", b"") or b"")

            for raw_k, raw_v in (mf_raw.tags or {}).items():
                k = str(raw_k)
                k_base = k.split(":", 1)[0]

                # Cover art: ID3 APIC or MP4 covr
                if k_base == "APIC":
                    tags["_has_cover"] = True
                    tags["_cover_mime"] = getattr(raw_v, "mime", "image/jpeg")
                    tags["_cover_size"] = len(getattr(raw_v, "data", b"") or b"")
                    continue
                if k == "covr":
                    tags["_has_cover"] = True
                    if isinstance(raw_v, list) and raw_v:
                        tags["_cover_size"] = len(bytes(raw_v[0]))
                    continue

                # Unsynchronized lyrics (ID3 USLT)
                if k_base == "USLT":
                    txt = getattr(raw_v, "text", str(raw_v))
                    if isinstance(txt, list):
                        txt = "\n".join(str(x) for x in txt)
                    if str(txt).strip():
                        lyrics_candidates.append(str(txt))
                    continue

                # Synchronized lyrics (ID3 SYLT)
                if k_base == "SYLT":
                    lrc = _format_sylt_to_lrc(raw_v)
                    if lrc:
                        sylt_candidates.append(lrc)
                    continue

                # Comments (ID3 COMM or MP4 ©cmt)
                if k_base == "COMM":
                    txt = getattr(raw_v, "text", str(raw_v))
                    if isinstance(txt, list):
                        txt = "\n".join(str(x) for x in txt)
                    if str(txt).strip():
                        comments.append(str(txt))
                    continue
                if k == "\u00a9cmt":
                    vals = raw_v if isinstance(raw_v, list) else [raw_v]
                    for item in vals:
                        if str(item).strip():
                            comments.append(str(item))
                    continue

                # MP4 lyrics (©lyr)
                if k == "\u00a9lyr":
                    vals = raw_v if isinstance(raw_v, list) else [raw_v]
                    txt = "\n".join(str(x) for x in vals if str(x).strip())
                    if txt:
                        lyrics_candidates.append(txt)
                    continue

                # User-defined text (ID3 TXXX)
                if k_base == "TXXX":
                    desc = str(getattr(raw_v, "desc", "") or "").strip()
                    txt_val = getattr(raw_v, "text", str(raw_v))
                    if isinstance(txt_val, list):
                        txt_val = "\n".join(str(x) for x in txt_val)
                    txt_str = str(txt_val).strip()
                    if not txt_str:
                        continue
                    desc_l = desc.lower()
                    if desc_l in ("lyrics", "unsyncedlyrics", "unsynced lyrics", "lyric", "text", "syncedlyrics"):
                        lyrics_candidates.append(txt_str)
                    elif desc_l:
                        tags.setdefault(desc_l, txt_str)
                    continue

                # Standard ID3 text frames
                if k_base in _ID3_FRAME_MAP:
                    norm_key = _ID3_FRAME_MAP[k_base]
                    txt_val = getattr(raw_v, "text", raw_v)
                    val = ", ".join(str(x) for x in txt_val) if isinstance(txt_val, list) else str(txt_val)
                    if val.strip() and not _is_garbled_text(val):
                        tags.setdefault(norm_key, val.strip())
                    continue

                # Standard MP4 atoms
                if k in _MP4_ATOM_MAP:
                    norm_key = _MP4_ATOM_MAP[k]
                    val = ", ".join(str(x) for x in raw_v) if isinstance(raw_v, list) else str(raw_v)
                    if val.strip():
                        tags.setdefault(norm_key, val.strip())
                    continue

                # MP4 track number tuple [(track, total)]
                if k == "trkn" and isinstance(raw_v, list) and raw_v:
                    first = raw_v[0]
                    if isinstance(first, tuple) and first:
                        tags.setdefault("tracknumber", f"{first[0]}/{first[1]}" if len(first) > 1 and first[1] else str(first[0]))
                    continue

                # Vorbis/FLAC/OGG lyrics fields
                kl = k.lower()
                if kl in ("lyrics", "unsyncedlyrics", "unsynced lyrics", "lyric"):
                    vals = raw_v if isinstance(raw_v, list) else [raw_v]
                    txt = "\n".join(str(x) for x in vals if str(x).strip())
                    if txt:
                        lyrics_candidates.append(txt)
                    continue
    except Exception:
        pass

    best_comment = _pick_best_text(comments)
    if best_comment:
        tags["comment"] = best_comment

    # Prefer synchronized lyrics (LRC) if available, otherwise unsynchronized lyrics
    best_lyrics = _pick_best_text(sylt_candidates) or _pick_best_text(lyrics_candidates)
    if best_lyrics:
        tags["_lyrics"] = best_lyrics
        tags.pop("lyrics", None)
        tags.pop("unsyncedlyrics", None)

    return tags


def _check_gpu_info() -> dict[str, Any]:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return {"available": False, "name": "None", "vram_total_mb": 0, "vram_used_mb": 0}
    try:
        proc = subprocess.run(
            [
                smi,
                "--query-gpu=name,memory.total,memory.used",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
            **subproc_kwargs(),
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parts = [p.strip() for p in proc.stdout.strip().splitlines()[0].split(",")]
            return {
                "available": True,
                "name": parts[0],
                "vram_total_mb": int(float(parts[1])) if len(parts) > 1 else 0,
                "vram_used_mb": int(float(parts[2])) if len(parts) > 2 else 0,
            }
    except Exception:
        pass
    return {"available": False, "name": "Error", "vram_total_mb": 0, "vram_used_mb": 0}


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/system/health")
async def system_health() -> dict[str, Any]:
    gpu = await asyncio.to_thread(_check_gpu_info)
    return {
        "status": "ok",
        "boot_id": SERVER_BOOT_ID,
        "tools": {
            "uv": bool(shutil.which("uv")),
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "ffprobe": bool(shutil.which("ffprobe")),
        },
        "gpu": gpu,
        "ws_clients": len(ws_manager.active),
    }


@app.post("/api/system/shutdown")
async def system_shutdown() -> dict[str, str]:
    await plugin_manager.close_all_editors()
    await bot_manager.stop()

    async def _terminate() -> None:
        await asyncio.sleep(0.35)
        os._exit(0)

    asyncio.create_task(_terminate())
    return {"status": "shutting_down"}


@app.post("/api/system/restart")
async def system_restart() -> dict[str, str]:
    await plugin_manager.close_all_editors()
    await bot_manager.stop()
    py_exe = venv_python(BASE_DIR / "env_core", windowless=True)
    cur_pid = os.getpid()
    cfg = config_manager.load_config()
    lan_enabled = bool(cfg.get("network", {}).get("lan_enabled", False))
    port = config_manager.get_server_port(cfg)
    bind_host = "0.0.0.0" if lan_enabled else "127.0.0.1"
    log.info("System restart requested (pid=%s, host=%s, port=%s, exe=%s)", cur_pid, bind_host, port, py_exe.name)
    helper_code = (
        "import os, subprocess, sys, time; "
        "time.sleep(0.9); "
        "kw = {'creationflags': 0x08000000} if os.name == 'nt' else {'start_new_session': True}; "
        "subprocess.Popen([sys.argv[1], '-m', 'uvicorn', 'app:app', '--app-dir', sys.argv[2], "
        "'--host', sys.argv[3], '--port', sys.argv[5], '--log-level', 'warning'], "
        "cwd=sys.argv[4], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)"
    )

    async def _do_restart() -> None:
        await asyncio.sleep(0.25)
        subprocess.Popen(
            [str(py_exe), "-c", helper_code, str(py_exe), str(CORE_DIR), bind_host, str(BASE_DIR), str(port)],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **subproc_kwargs(new_session=True),
        )
        await asyncio.sleep(0.15)
        os._exit(0)

    asyncio.create_task(_do_restart())
    return {"status": "restarting", "old_boot_id": SERVER_BOOT_ID, "pid": str(cur_pid), "new_port": str(port)}


class ClientLogRequest(BaseModel):
    level: str = "ERROR"
    source: str = "frontend"
    message: str = ""
    detail: str = ""


@app.post("/api/system/client-log")
async def record_client_log(body: ClientLogRequest) -> dict[str, str]:
    lvl = (body.level or "INFO").upper()
    msg = f"[{body.source}] {body.message} {body.detail}".strip()
    if lvl == "ERROR":
        log.error(msg)
    elif lvl == "WARNING":
        log.warning(msg)
    else:
        log.info(msg)
    return {"status": "logged"}


@app.post("/api/assets/import")
async def import_asset(
    file: UploadFile = File(...),
    project_group: str = Form(""),
    source: str = Form("desktop"),
    auto_xray: bool = Form(True),
) -> dict[str, Any]:
    orig_name = Path(file.filename or "untitled.wav").name
    ext = Path(orig_name).suffix.lower()
    src_norm = (source or "desktop").strip().lower()
    is_video = ext in ALLOWED_VIDEO_EXTS

    if is_video and src_norm == "telegram":
        raise HTTPException(status_code=400, detail="Video containers are not supported via Telegram bot")
    if ext not in ALLOWED_AUDIO_EXTS and not is_video:
        raise HTTPException(status_code=400, detail=f"Unsupported media format: {ext}")

    tmp_dir = CACHE_DIR / f"_upload_{os.urandom(8).hex()}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"upload{ext}"
    extracted_video_lyrics = ""
    size_bytes = 0
    try:
        if is_video:
            with tmp_path.open("wb") as out:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            try:
                audio_tmp, ext, extracted_video_lyrics = await asyncio.to_thread(
                    _extract_audio_and_subs_from_video, tmp_path, tmp_dir
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            finally:
                tmp_path.unlink(missing_ok=True)

            hasher = hashlib.sha256()
            with audio_tmp.open("rb") as af:
                while True:
                    chunk = af.read(1024 * 1024)
                    if not chunk:
                        break
                    hasher.update(chunk)
                    size_bytes += len(chunk)
            sha256 = hasher.hexdigest()
            work_audio = audio_tmp
        else:
            hasher = hashlib.sha256()
            with tmp_path.open("wb") as out:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    hasher.update(chunk)
                    out.write(chunk)
                    size_bytes += len(chunk)
            sha256 = hasher.hexdigest()
            work_audio = tmp_path

        existing = await database.get_asset(sha256)
        if existing:
            return {"asset": existing, "deduplicated": True}

        dest_path = MEDIA_POOL_DIR / f"{sha256}{ext}"
        shutil.move(str(work_audio), str(dest_path))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    probe = await asyncio.to_thread(_probe_audio_ffprobe, dest_path)
    mutagen_tags = await asyncio.to_thread(_extract_mutagen_tags, dest_path)

    duration_sec = probe.get("duration_sec") or mutagen_tags.get("_length") or 0.0
    sample_rate = probe.get("sample_rate") or mutagen_tags.get("_sample_rate") or 0
    channels = probe.get("channels") or mutagen_tags.get("_channels") or 0

    # Merge ffprobe format_tags (e.g. WAV RIFF INFO chunks like Suno comment/encoder)
    # without overriding higher-quality Unicode tags from mutagen
    probe_tags_raw = probe.get("format_tags") or {}
    merged_tags: dict[str, Any] = {k: v for k, v in mutagen_tags.items() if not k.startswith("_")}
    probe_lyrics = ""
    for pk, pv in probe_tags_raw.items():
        pkl = str(pk).strip().lower()
        pvs = str(pv).strip()
        if not pvs or _is_garbled_text(pvs):
            continue
        if pkl in ("lyrics", "unsyncedlyrics", "unsynced lyrics"):
            if not probe_lyrics:
                probe_lyrics = pvs
            continue
        if pkl in ("major_brand", "minor_version", "compatible_brands"):
            continue
        if pkl == "tit3":
            merged_tags.setdefault("version", pvs)
        else:
            merged_tags.setdefault(pkl, pvs)

    meta: dict[str, Any] = {
        "original_filename": orig_name,
        "size_bytes": size_bytes,
        "codec": probe.get("codec", ext.lstrip(".")),
        "bit_depth": probe.get("bit_depth", ""),
        "bit_rate": probe.get("bit_rate", 0),
        "source": src_norm,
        "tags": merged_tags,
    }
    if is_video:
        meta["extracted_from_video"] = True
    if mutagen_tags.get("_has_cover"):
        meta["has_cover"] = True
        if mutagen_tags.get("_cover_mime"):
            meta["cover_mime"] = mutagen_tags["_cover_mime"]
        if mutagen_tags.get("_cover_size"):
            meta["cover_size_bytes"] = mutagen_tags["_cover_size"]

    # Extract embedded lyrics from USLT / SYLT / ©lyr / LYRICS / TXXX:LYRICS or video subtitle stream
    initial_lyrics = str(extracted_video_lyrics or mutagen_tags.get("_lyrics") or probe_lyrics or "").strip()
    if not initial_lyrics:
        # Only fall back to comment if it actually looks like multi-line lyrics (not Suno/credit metadata)
        cmt = str(merged_tags.get("comment") or "").strip()
        if "\n" in cmt and len(cmt) >= 80 and not cmt.lower().startswith("made with suno"):
            initial_lyrics = cmt

    stem_name = Path(orig_name).stem
    resolved_group = project_group.strip() if project_group and project_group.strip() and project_group != "Default Project" else stem_name
    asset = await database.upsert_asset(
        sha256=sha256,
        display_name=stem_name,
        file_path=str(dest_path.relative_to(BASE_DIR)).replace("\\", "/"),
        duration_sec=float(duration_sec),
        sample_rate=int(sample_rate),
        channels=int(channels),
        metadata=meta,
        lyrics_text=initial_lyrics,
        project_group=resolved_group,
    )
    await ws_manager.broadcast("asset_imported", {"sha256": sha256, "display_name": asset["display_name"]})
    # Auto-trigger X-Ray in background if engine is ready and auto_xray is enabled
    if auto_xray:
        try:
            await worker_manager.run_xray(sha256)
        except Exception:
            pass
    return {"asset": asset, "deduplicated": False, "extracted_from_video": is_video, "has_subtitles": bool(initial_lyrics)}


@app.get("/api/assets")
async def get_assets() -> dict[str, Any]:
    assets = await database.list_assets()
    for a in assets:
        a["abs_file_path"] = str((BASE_DIR / a["file_path"]).resolve())
    return {
        "assets": assets,
        "storage_dirs": {
            "media_pool": str(MEDIA_POOL_DIR.resolve()),
            "renders": str(RENDERS_DIR.resolve()),
            "export_dir": str(config_manager.resolve_dir(config_manager.load_config()["paths"]["export_dir"], "./renders")),
        },
    }


@app.get("/api/library/timeline-tree")
async def get_library_timeline_tree() -> dict[str, Any]:
    """Build strict per-track chronological project trees:
    ROOT AUDIO -> X-Ray Report -> Lyrics -> Render Version -> Render X-Ray Report -> ...
    """
    all_assets = await database.list_assets()
    by_sha = {a["sha256"]: a for a in all_assets}

    # Map each asset to its root original ancestor
    def find_root(sha: str) -> str:
        seen: set[str] = set()
        cur = sha
        while cur and cur not in seen:
            seen.add(cur)
            p = by_sha.get(cur, {}).get("parent_sha256")
            if p and p in by_sha:
                cur = p
            else:
                return cur
        return sha

    project_buckets: dict[str, list[dict[str, Any]]] = {}
    for a in all_assets:
        root_sha = find_root(a["sha256"])
        project_buckets.setdefault(root_sha, []).append(a)

    projects: list[dict[str, Any]] = []
    # Sort projects by newest activity descending
    for root_sha, members in project_buckets.items():
        root_asset = by_sha[root_sha]
        events: list[dict[str, Any]] = []

        # Sort members chronologically (root first, then renders in creation order)
        members_sorted = sorted(members, key=lambda x: (0 if x["sha256"] == root_sha else 1, x["created_at"]))

        for m in members_sorted:
            m_sha = m["sha256"]
            is_root = m_sha == root_sha
            msum = (m.get("metadata") or {}).get("master_summary") or {}
            events.append(
                {
                    "kind": "audio",
                    "role": "root" if is_root else "render",
                    "sha256": m_sha,
                    "root_sha256": root_sha,
                    "parent_sha256": m.get("parent_sha256"),
                    "title": m["display_name"],
                    "subtitle": (
                        f"{msum.get('input_lufs', '--')} → {msum.get('output_lufs', '--')} LUFS · {msum.get('output_true_peak_dbtp', '--')} dBTP"
                        if msum
                        else f"{m.get('sample_rate', 0)} Hz · {round(m.get('duration_sec', 0), 1)}s"
                    ),
                    "duration_sec": m.get("duration_sec", 0),
                    "created_at": m["created_at"],
                }
            )

            # Analyses (X-Ray Reports) attached to this exact version
            analyses = await database.list_analyses_for_asset(m_sha)
            for an in sorted(analyses, key=lambda x: x["created_at"]):
                if an["task_type"] == "xray":
                    s = an.get("summary") or {}
                    events.append(
                        {
                            "kind": "report",
                            "sha256": m_sha,
                            "root_sha256": root_sha,
                            "title": f"Отчёт X-Ray: {m['display_name']}",
                            "subtitle": f"LUFS {s.get('integrated_lufs', '--')} · TP {s.get('true_peak_dbtp', '--')} dBTP · {s.get('bpm', '--')} BPM · {s.get('key', '--')}",
                            "created_at": an["created_at"],
                            "report_url": f"/api/assets/{m_sha}/report?format=html&inline=true",
                        }
                    )

            # Lyrics attached to this version (show once for root or if differs from parent)
            ltxt = (m.get("lyrics_text") or "").strip()
            parent_ltxt = (by_sha.get(m.get("parent_sha256") or "", {}).get("lyrics_text") or "").strip()
            if ltxt and (is_root or ltxt != parent_ltxt):
                first_line = ltxt.splitlines()[0][:55]
                events.append(
                    {
                        "kind": "lyrics",
                        "sha256": m_sha,
                        "root_sha256": root_sha,
                        "title": f"Лирика / Субтитры: {m['display_name']}",
                        "subtitle": first_line,
                        "created_at": m["created_at"],
                    }
                )

        latest_ts = max((e["created_at"] for e in events), default=root_asset["created_at"])
        versions_count = sum(1 for e in events if e["kind"] == "audio" and e.get("role") == "render")
        reports_count = sum(1 for e in events if e["kind"] == "report")
        has_lyrics = any(e["kind"] == "lyrics" for e in events)
        root_meta = root_asset.get("metadata") or {}
        from_telegram = (
            root_meta.get("source") == "telegram"
            or (root_asset.get("project_group") or "").strip().lower() == "telegram inbox"
            or any("[TG " in (m.get("display_name") or "") for m in members)
        )
        projects.append(
            {
                "root_sha256": root_sha,
                "name": root_asset["display_name"],
                "project_group": root_asset.get("project_group") or root_asset["display_name"],
                "duration_sec": root_asset.get("duration_sec", 0),
                "latest_at": latest_ts,
                "versions_count": versions_count,
                "reports_count": reports_count,
                "has_lyrics": has_lyrics,
                "from_telegram": from_telegram,
                "events": events,
            }
        )

    projects.sort(key=lambda p: p["latest_at"], reverse=True)
    return {"projects": projects}


@app.get("/api/assets/{sha256}")
async def get_asset_detail(sha256: str) -> dict[str, Any]:
    asset = await database.get_asset(sha256)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    asset["abs_file_path"] = str((BASE_DIR / asset["file_path"]).resolve())
    return {"asset": asset}


class AssetMetadataUpdate(BaseModel):
    display_name: str | None = None
    project_group: str | None = None
    tags: dict[str, str] | None = None


@app.put("/api/assets/{sha256}/metadata")
async def save_asset_metadata(sha256: str, body: AssetMetadataUpdate) -> dict[str, Any]:
    updated = await database.update_asset_metadata(
        sha256,
        display_name=body.display_name,
        project_group=body.project_group,
        tags=body.tags,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Asset not found")
    updated["abs_file_path"] = str((BASE_DIR / updated["file_path"]).resolve())
    await ws_manager.broadcast("asset_updated", {"sha256": sha256})
    return {"status": "saved", "asset": updated}


class LyricsUpdate(BaseModel):
    lyrics_text: str


@app.put("/api/assets/{sha256}/lyrics")
async def save_lyrics(sha256: str, body: LyricsUpdate) -> dict[str, Any]:
    ok = await database.update_lyrics(sha256, body.lyrics_text)
    if not ok:
        raise HTTPException(status_code=404, detail="Asset not found")
    return {"status": "saved", "sha256": sha256}


# --- Subtitles / Karaoke (.srt, .lrc, .vtt) & Beat Grid API ---

@app.get("/api/assets/{sha256}/subtitles/export")
async def export_subtitles_file(
    sha256: str,
    format: str = Query("srt", pattern="^(srt|lrc|vtt)$"),
):
    asset = await database.get_asset(sha256)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    text = asset.get("lyrics_text") or ""
    dur = float(asset.get("duration_sec") or 0.0)
    tags = (asset.get("metadata") or {}).get("tags") or {}

    if format == "srt":
        out = subtitles.export_srt(text, dur)
        mime = "application/x-subrip; charset=utf-8"
    elif format == "vtt":
        out = subtitles.export_vtt(text, dur)
        mime = "text/vtt; charset=utf-8"
    else:
        out = subtitles.export_lrc(text, dur, title=tags.get("title") or asset["display_name"], artist=tags.get("artist") or "")
        mime = "text/plain; charset=utf-8"

    safe_stem = _safe_unicode_stem(asset["display_name"], fallback=sha256[:8])
    filename = f"{safe_stem}.{format}"
    return PlainTextResponse(
        content=out,
        media_type=mime,
        headers={"Content-Disposition": _content_disposition_utf8(filename)},
    )


@app.post("/api/assets/{sha256}/subtitles/import")
async def import_subtitles_file(sha256: str, file: UploadFile = File(...)) -> dict[str, Any]:
    asset = await database.get_asset(sha256)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    ext = Path(file.filename or "sub.srt").suffix.lower().lstrip(".")
    raw = (await file.read()).decode("utf-8", errors="replace")
    converted = subtitles.import_subtitles_to_kaw(raw, ext)
    await database.update_lyrics(sha256, converted)
    return {"status": "imported", "lyrics_text": converted}


class BeatGridUpdate(BaseModel):
    bpm: float = 0.0
    offset_sec: float = 0.0
    multiplier: float = 1.0
    beats: list[float] = []
    markers: list[dict[str, Any]] = []


@app.get("/api/assets/{sha256}/beatgrid")
async def get_asset_beatgrid(sha256: str) -> dict[str, Any]:
    grid = await database.get_beat_grid(sha256)
    if grid:
        return {"saved": True, "grid": grid}
    # Fallback to X-Ray auto-detected BPM & beat_times_sec if available
    analyses = await database.list_analyses_for_asset(sha256)
    xray = next((a for a in analyses if a["task_type"] == "xray"), None)
    bpm = 0.0
    beats: list[float] = []
    if xray:
        bpm = float(xray.get("summary", {}).get("bpm") or 0.0)
        m_path = BASE_DIR / xray["artifact_path"] / "xray_metrics.json"
        if m_path.exists():
            try:
                beats = json.loads(m_path.read_text(encoding="utf-8")).get("timeline", {}).get("beat_times_sec", [])
            except Exception:
                beats = []
    return {
        "saved": False,
        "grid": {
            "asset_sha256": sha256,
            "bpm": bpm,
            "offset_sec": beats[0] if beats else 0.0,
            "multiplier": 1.0,
            "beats": beats,
            "markers": [],
        },
    }


@app.put("/api/assets/{sha256}/beatgrid")
async def save_asset_beatgrid(sha256: str, body: BeatGridUpdate) -> dict[str, Any]:
    asset = await database.get_asset(sha256)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    grid = await database.upsert_beat_grid(
        asset_sha256=sha256,
        bpm=body.bpm,
        offset_sec=body.offset_sec,
        multiplier=body.multiplier,
        beats=body.beats,
        markers=body.markers,
    )
    return {"status": "saved", "grid": grid}


@app.delete("/api/assets/{sha256}")
async def remove_asset(sha256: str) -> dict[str, Any]:
    if worker_manager.is_asset_busy(sha256):
        raise HTTPException(
            status_code=409,
            detail="Файл занят активным воркером (Stems/X-Ray/Master/MIDI). Дождитесь завершения или отмените задачу.",
        )
    deleted = await database.delete_asset(sha256)
    if not deleted:
        raise HTTPException(status_code=404, detail="Asset not found")
    file_path = BASE_DIR / deleted["file_path"]
    file_path.unlink(missing_ok=True)
    cache_dir = CACHE_DIR / sha256
    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)
    await ws_manager.broadcast("asset_deleted", {"sha256": sha256})
    return {"status": "deleted", "sha256": sha256}


@app.get("/api/audio/{sha256}")
async def stream_audio(sha256: str, request: Request):
    asset = await database.get_asset(sha256)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    file_path = BASE_DIR / asset["file_path"]
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Audio file missing on disk")

    file_size = file_path.stat().st_size
    content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(file_path, media_type=content_type, headers={"Accept-Ranges": "bytes"})

    match = re.match(r"bytes=(\d+)-(\d*)", range_header)
    if not match:
        raise HTTPException(status_code=416, detail="Invalid Range header")
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else file_size - 1
    end = min(end, file_size - 1)
    if start > end or start >= file_size:
        raise HTTPException(status_code=416, detail="Range not satisfiable")

    chunk_len = end - start + 1

    def iter_file():
        with file_path.open("rb") as f:
            f.seek(start)
            remaining = chunk_len
            while remaining > 0:
                data = f.read(min(65536, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(chunk_len),
    }
    return StreamingResponse(iter_file(), status_code=206, media_type=content_type, headers=headers)


# --- Theme Sandbox API ---

def _sanitize_theme_filename(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_\-]", "_", name.strip().replace(".json", ""))
    if not clean:
        raise HTTPException(status_code=400, detail="Invalid theme name")
    return f"{clean}.json"


@app.get("/api/themes")
async def list_themes() -> dict[str, Any]:
    themes: list[dict[str, Any]] = []
    for p in sorted(THEMES_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        themes.append(
            {
                "filename": p.name,
                "name": data.get("name", p.stem),
                "description": data.get("description", ""),
                "readonly": p.name in PROTECTED_THEMES,
            }
        )
    active_path = THEMES_DIR / USER_DEFAULT_THEME_FILE
    if not active_path.exists():
        active_path = THEMES_DIR / FACTORY_THEME_FILE
    active_theme = json.loads(active_path.read_text(encoding="utf-8")) if active_path.exists() else {}
    return {"themes": themes, "active": active_theme}


@app.get("/api/themes/{filename}")
async def get_theme(filename: str) -> JSONResponse:
    safe_name = _sanitize_theme_filename(filename)
    path = THEMES_DIR / safe_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Theme not found")
    return JSONResponse(json.loads(path.read_text(encoding="utf-8")))


class ThemeSaveRequest(BaseModel):
    filename: str = USER_DEFAULT_THEME_FILE
    theme: dict[str, Any]


@app.post("/api/themes/save")
async def save_theme(body: ThemeSaveRequest) -> dict[str, Any]:
    safe_name = _sanitize_theme_filename(body.filename)
    if safe_name in PROTECTED_THEMES:
        raise HTTPException(status_code=403, detail="Factory theme is read-only")
    target = THEMES_DIR / safe_name
    target.write_text(json.dumps(body.theme, indent=2, ensure_ascii=False), encoding="utf-8")
    # Also update active user_default.json so reloads keep it
    if safe_name != USER_DEFAULT_THEME_FILE:
        (THEMES_DIR / USER_DEFAULT_THEME_FILE).write_text(
            json.dumps(body.theme, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    await ws_manager.broadcast("theme_updated", {"filename": safe_name})
    return {"status": "saved", "filename": safe_name}


@app.post("/api/themes/reset")
async def reset_theme() -> dict[str, Any]:
    factory = THEMES_DIR / FACTORY_THEME_FILE
    if not factory.exists():
        raise HTTPException(status_code=404, detail="Factory theme missing")
    data = json.loads(factory.read_text(encoding="utf-8"))
    (THEMES_DIR / USER_DEFAULT_THEME_FILE).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"status": "reset", "theme": data}


@app.get("/api/engines")
async def get_engines() -> dict[str, Any]:
    engines = await database.list_engines()
    return {"engines": engines}


class EngineToggleRequest(BaseModel):
    enabled: bool


@app.post("/api/engines/{engine_id}/toggle")
async def toggle_engine(engine_id: str, body: EngineToggleRequest) -> dict[str, Any]:
    ok = await database.set_engine_enabled(engine_id, body.enabled)
    if not ok:
        raise HTTPException(status_code=404, detail="Engine not found")
    await ws_manager.broadcast("engine_toggled", {"engine_id": engine_id, "enabled": body.enabled})
    return {"status": "ok", "engine_id": engine_id, "enabled": body.enabled}


@app.post("/api/engines/{engine_id}/install")
async def install_engine(engine_id: str) -> dict[str, Any]:
    try:
        return await engine_manager.install_engine(engine_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/engines/{engine_id}")
async def remove_engine(engine_id: str) -> dict[str, Any]:
    try:
        return await engine_manager.remove_engine(engine_id)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --- Mastering Rack & Export API ---

@app.get("/api/master/presets")
async def get_master_presets() -> dict[str, Any]:
    return {"presets": MASTER_PRESETS}


class MasterRequest(BaseModel):
    recipe: dict[str, Any]
    label: str = "Master"
    reference_sha256: str | None = None


@app.post("/api/assets/{sha256}/master")
async def trigger_master(sha256: str, body: MasterRequest) -> dict[str, Any]:
    # Strictly sanitize VST3 chain paths & untrusted reference_path (prevents RCE / UNC NTLM leak)
    recipe = json.loads(json.dumps(body.recipe or {}))
    if isinstance(recipe.get("reference"), dict):
        recipe["reference"].pop("reference_path", None)
    if isinstance(recipe.get("vst3_chain"), list):
        clean_chain = []
        for slot in recipe["vst3_chain"]:
            if not isinstance(slot, dict) or slot.get("bypass"):
                continue
            try:
                valid_p = plugin_manager.validate_vst3_path(str(slot.get("path") or ""))
                clean_chain.append({**slot, "path": str(valid_p)})
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid VST3 plugin path: {exc}")
        recipe["vst3_chain"] = clean_chain
    try:
        return await worker_manager.run_master(
            sha256=sha256,
            recipe=recipe,
            label=body.label,
            reference_sha256=body.reference_sha256,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _safe_unicode_stem(name: str, fallback: str = "kaw_asset") -> str:
    """Keep all Unicode letters (Ukrainian, Cyrillic, Georgian, Latin, etc.), strip only OS-forbidden chars."""
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return clean[:80] if clean else fallback


def _content_disposition_utf8(filename: str) -> str:
    """RFC 5987 Content-Disposition preserving full UTF-8 filename in all modern browsers."""
    ascii_fallback = re.sub(r"[^A-Za-z0-9._\- ]", "_", filename).strip(" ._")
    if not ascii_fallback or ascii_fallback.startswith("."):
        ext = Path(filename).suffix or ""
        ascii_fallback = f"kaw_export{ext}"
    encoded = urllib.parse.quote(filename, safe="")
    return f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'


@app.get("/api/assets/{sha256}/export")
async def export_audio_file(
    sha256: str,
    format: str = Query("wav24", pattern="^(wav24|wav16|flac|mp3_320)$"),
    save_to_disk: bool = Query(False),
):
    asset = await database.get_asset(sha256)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    src_path = BASE_DIR / asset["file_path"]
    if not src_path.exists():
        raise HTTPException(status_code=404, detail="Audio file missing on disk")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HTTPException(status_code=500, detail="ffmpeg not found in PATH")

    safe_stem = _safe_unicode_stem(asset["display_name"], fallback=sha256[:8])
    ext_map = {"wav24": "wav", "wav16": "wav", "flac": "flac", "mp3_320": "mp3"}
    ext = ext_map[format]
    dl_name = f"{safe_stem}.{ext}"

    if save_to_disk:
        export_dir = config_manager.resolve_dir(config_manager.load_config()["paths"]["export_dir"], "./renders")
        export_dir.mkdir(parents=True, exist_ok=True)
        out_path = export_dir / dl_name
    else:
        out_path = CACHE_DIR / f"_export_{sha256[:8]}_{os.urandom(4).hex()}.{ext}"

    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(src_path)]

    # Embed edited metadata tags directly into the exported file
    tags = (asset.get("metadata") or {}).get("tags") or {}
    tag_map = {
        "title": tags.get("title") or asset["display_name"],
        "artist": tags.get("artist") or "",
        "album": tags.get("album") or asset.get("project_group") or "",
        "genre": tags.get("genre") or "",
        "date": tags.get("date") or "",
        "comment": tags.get("comment") or "",
    }
    for k, v in tag_map.items():
        if v:
            cmd += ["-metadata", f"{k}={v}"]

    if format == "wav24":
        cmd += ["-c:a", "pcm_s24le"]
    elif format == "wav16":
        cmd += ["-ar", "44100", "-af", "aresample=dither_method=triangular", "-c:a", "pcm_s16le"]
    elif format == "flac":
        cmd += ["-c:a", "flac", "-compression_level", "5"]
    elif format == "mp3_320":
        cmd += ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"]
    cmd.append(str(out_path))

    proc = await asyncio.to_thread(
        lambda: subprocess.run(
            cmd,
            capture_output=True,
            **subproc_kwargs(),
        )
    )
    if proc.returncode != 0 or not out_path.exists():
        if not save_to_disk:
            out_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="ffmpeg export failed")

    if save_to_disk:
        return JSONResponse({"status": "saved", "path": str(out_path.resolve()), "filename": dl_name})

    data = out_path.read_bytes()
    out_path.unlink(missing_ok=True)
    mime = {"wav": "audio/wav", "flac": "audio/flac", "mp3": "audio/mpeg"}[ext]
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": _content_disposition_utf8(dl_name)},
    )


# --- Settings, Storage, Backup, Perf & Package SemVer Auditor ---

@app.get("/api/config")
async def get_config(request: Request) -> dict[str, Any]:
    cfg = config_manager.load_config()
    if not _is_local_request(request):
        masked = json.loads(json.dumps(cfg))
        masked.setdefault("network", {})["pin"] = None
        masked["network"].pop("cookie_salt", None)
        masked.setdefault("modules", {}).setdefault("telegram_bot", {})["owner_telegram_id"] = ""
        return masked
    return cfg


@app.put("/api/config")
async def update_config(body: dict[str, Any]) -> dict[str, Any]:
    saved = config_manager.save_config(body)
    await ws_manager.broadcast("config_updated", {"modules": saved.get("modules", {})})
    return saved


@app.get("/api/system/storage")
async def system_storage() -> dict[str, Any]:
    return await asyncio.to_thread(config_manager.get_storage_stats)


@app.post("/api/system/backup")
async def system_backup() -> dict[str, Any]:
    return await asyncio.to_thread(config_manager.backup_sqlite_wal, database.DB_PATH)


@app.post("/api/system/clear-cache")
async def clear_cache() -> dict[str, Any]:
    removed = 0
    protected = {"bot.pid", "_master_tmp"}
    for item in CACHE_DIR.iterdir():
        if item.name in protected:
            continue
        try:
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
            removed += 1
        except Exception:
            pass
    return {"status": "ok", "removed_entries": removed}


@app.get("/api/system/perf")
async def system_perf() -> dict[str, Any]:
    runs = await database.list_worker_runs(30)
    return {"runs": runs}


@app.get("/api/system/packages")
async def system_packages(check_updates: bool = Query(False)) -> dict[str, Any]:
    pkgs = await asyncio.to_thread(config_manager.inspect_packages, check_updates)
    return {"packages": pkgs, "checked_updates": check_updates}


class OpenExternalRequest(BaseModel):
    path: str


@app.post("/api/system/open-external")
async def open_external_file(body: OpenExternalRequest) -> dict[str, str]:
    target = Path(body.path).resolve()
    cfg = config_manager.load_config()
    allowed_roots = [
        BASE_DIR.resolve(),
        config_manager.resolve_dir(cfg["paths"]["export_dir"], "./renders"),
        config_manager.resolve_dir(cfg["paths"]["import_dir"], "./media_pool"),
        config_manager.resolve_dir(cfg["paths"]["backup_dir"], "./backups"),
    ]
    if not any(target == r or r in target.parents for r in allowed_roots):
        raise HTTPException(status_code=403, detail="Path outside allowed KAW directories")
    if not target.exists():
        raise HTTPException(status_code=404, detail="File does not exist on disk")
    if target.is_file() and target.suffix.lower() not in SAFE_EXTERNAL_EXTS:
        raise HTTPException(status_code=403, detail=f"Opening executable/unsupported file type '{target.suffix}' is forbidden")
    open_in_os(target)
    return {"status": "opened", "path": str(target)}


@app.post("/api/system/reveal-in-explorer")
async def reveal_in_explorer(body: OpenExternalRequest) -> dict[str, str]:
    target = Path(body.path).resolve()
    cfg = config_manager.load_config()
    allowed_roots = [
        BASE_DIR.resolve(),
        config_manager.resolve_dir(cfg["paths"]["export_dir"], "./renders"),
        config_manager.resolve_dir(cfg["paths"]["import_dir"], "./media_pool"),
        config_manager.resolve_dir(cfg["paths"]["backup_dir"], "./backups"),
    ]
    if not any(target == r or r in target.parents for r in allowed_roots):
        raise HTTPException(status_code=403, detail="Path outside allowed KAW directories")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Path does not exist on disk")
    reveal_in_os(target)
    return {"status": "revealed", "path": str(target)}


@app.get("/api/project-fs")
async def get_project_fs() -> dict[str, Any]:
    """Build virtual single-column project filesystem for Studio Explorer."""
    all_assets = await database.list_assets()
    by_sha = {a["sha256"]: a for a in all_assets}
    children_map: dict[str, list[dict[str, Any]]] = {}
    groups: dict[str, list[dict[str, Any]]] = {}

    for a in all_assets:
        p = a.get("parent_sha256")
        if p and p in by_sha:
            children_map.setdefault(p, []).append(a)
        else:
            grp = a.get("project_group") or "Default Project"
            groups.setdefault(grp, []).append(a)

    tree: dict[str, Any] = {"name": "PROJECTS", "type": "dir", "children": []}
    for grp_name, root_assets in sorted(groups.items()):
        grp_node: dict[str, Any] = {"name": grp_name, "type": "dir", "children": []}
        for ra in root_assets:
            sha = ra["sha256"]
            analyses = await database.list_analyses_for_asset(sha)
            has_xray = any(x["task_type"] == "xray" for x in analyses)
            track_dir: dict[str, Any] = {
                "name": ra["display_name"],
                "type": "dir",
                "sha256": sha,
                "children": [
                    {
                        "name": ra.get("metadata", {}).get("original_filename") or f"{ra['display_name']}.wav",
                        "type": "audio",
                        "sha256": sha,
                        "is_version": False,
                        "disk_path": str((BASE_DIR / ra["file_path"]).resolve()),
                    },
                    {"name": "*metadata", "type": "virtual_meta", "sha256": sha, "virtual": True},
                    {"name": "*lyrics", "type": "virtual_lyrics", "sha256": sha, "virtual": True},
                    {
                        "name": "*xray" if has_xray else "*xray (not run)",
                        "type": "virtual_xray",
                        "sha256": sha,
                        "virtual": True,
                        "ready": has_xray,
                    },
                ],
            }
            # Add child versions (renders)
            for ch in children_map.get(sha, []):
                track_dir["children"].append(
                    {
                        "name": f"{ch['display_name']} [v:{ch['sha256'][:6]}]",
                        "type": "audio",
                        "sha256": ch["sha256"],
                        "is_version": True,
                        "disk_path": str((BASE_DIR / ch["file_path"]).resolve()),
                    }
                )
                track_dir["children"].append(
                    {
                        "name": f"*recipe ({ch['display_name']})",
                        "type": "virtual_recipe",
                        "sha256": ch["sha256"],
                        "virtual": True,
                    }
                )
            # Attach generated spectrogram png as real file if exists
            for x in analyses:
                spec = BASE_DIR / x["artifact_path"] / "spectrogram.png"
                if spec.exists():
                    track_dir["children"].append(
                        {
                            "name": "spectrogram.png",
                            "type": "external_image",
                            "sha256": sha,
                            "disk_path": str(spec.resolve()),
                        }
                    )
            grp_node["children"].append(track_dir)
        tree["children"].append(grp_node)

    return {"root": tree}


# --- X-Ray Worker, Spectrogram & Report Export API ---

@app.post("/api/assets/{sha256}/xray")
async def trigger_xray(sha256: str, force: bool = Query(False)) -> dict[str, Any]:
    try:
        return await worker_manager.run_xray(sha256, force=force)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/assets/{sha256}/xray")
async def get_xray_data(sha256: str) -> dict[str, Any]:
    analyses = await database.list_analyses_for_asset(sha256)
    xray = next((a for a in analyses if a["task_type"] == "xray"), None)
    if not xray:
        return {"ready": False}
    metrics_path = BASE_DIR / xray["artifact_path"] / "xray_metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.exists() else {}
    spec_exists = (BASE_DIR / xray["artifact_path"] / "spectrogram.png").exists()
    return {
        "ready": True,
        "summary": xray.get("summary", {}),
        "timeline": metrics.get("timeline", {}),
        "spectrogram_url": f"/api/assets/{sha256}/spectrogram.png?v={xray['created_at']}" if spec_exists else None,
        "created_at": xray["created_at"],
    }


@app.get("/api/assets/{sha256}/spectrogram.png")
async def get_spectrogram_png(sha256: str) -> FileResponse:
    analyses = await database.list_analyses_for_asset(sha256)
    xray = next((a for a in analyses if a["task_type"] == "xray"), None)
    if not xray:
        raise HTTPException(status_code=404, detail="X-Ray not computed yet")
    spec_path = BASE_DIR / xray["artifact_path"] / "spectrogram.png"
    if not spec_path.exists():
        raise HTTPException(status_code=404, detail="Spectrogram file missing")
    return FileResponse(spec_path, media_type="image/png")


@app.get("/api/assets/{sha256}/report")
async def export_asset_report(
    sha256: str,
    format: str = Query("md", pattern="^(md|json|html)$"),
    inline: bool = Query(False),
):
    asset = await database.get_asset(sha256)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    analyses = await database.list_analyses_for_asset(sha256)
    children = await database.list_children(sha256)
    parent = await database.get_asset(asset["parent_sha256"]) if asset.get("parent_sha256") else None
    lineage = await database.get_asset_lineage(sha256)
    data = report_generator.collect_report_data(asset, analyses, children, parent, lineage=lineage)

    safe_stem = _safe_unicode_stem(asset["display_name"], fallback=sha256[:8])
    filename = f"KAW_Report_{safe_stem}_{sha256[:8]}.{format}"
    cd_header = _content_disposition_utf8(filename)
    if inline:
        cd_header = cd_header.replace("attachment;", "inline;", 1)

    if format == "json":
        content = report_generator.render_json_report(data)
        return Response(
            content=content,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": cd_header},
        )
    if format == "html":
        content = report_generator.render_html_report(data)
        return Response(
            content=content,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": cd_header},
        )
    content = report_generator.render_markdown_report(data)
    return PlainTextResponse(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": cd_header},
    )


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str) -> dict[str, Any]:
    ok = await worker_manager.cancel_job(job_id)
    return {"cancelled": ok, "job_id": job_id}


# --- GPU Stems & MIDI Decomposition API (Phase 4) ---

class StemsRequest(BaseModel):
    engine_id: str = "stems_demucs_v4"
    force: bool = False


@app.post("/api/assets/{sha256}/stems")
async def trigger_stems(sha256: str, body: StemsRequest) -> dict[str, Any]:
    try:
        return await worker_manager.run_stems(sha256, engine_id=body.engine_id, force=body.force)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/assets/{sha256}/stems")
async def get_asset_stems(sha256: str) -> dict[str, Any]:
    analyses = await database.list_analyses_for_asset(sha256)
    stem_sets: list[dict[str, Any]] = []
    for a in analyses:
        if a["task_type"] != "stems":
            continue
        art_dir = BASE_DIR / a["artifact_path"]
        stems = []
        for s in a.get("summary", {}).get("stems", []):
            fname = s.get("filename")
            if fname and (art_dir / fname).exists():
                stems.append(
                    {
                        "name": s["name"],
                        "filename": fname,
                        "size_bytes": s.get("size_bytes", 0),
                        "url": f"/api/assets/{sha256}/stems/{a['engine_id']}/{fname}",
                    }
                )
        if stems:
            stem_sets.append(
                {
                    "engine_id": a["engine_id"],
                    "device": a.get("summary", {}).get("device", ""),
                    "model": a.get("summary", {}).get("model", ""),
                    "created_at": a["created_at"],
                    "stems": stems,
                }
            )
    return {"ready": bool(stem_sets), "sets": stem_sets}


@app.get("/api/assets/{sha256}/stems/{engine_id}/{filename}")
async def serve_stem_audio(sha256: str, engine_id: str, filename: str, download: bool = Query(False)):
    safe_fname = Path(filename).name
    stem_path = (CACHE_DIR / sha256 / f"stems_{engine_id}" / safe_fname).resolve()
    if CACHE_DIR.resolve() not in stem_path.parents or not stem_path.exists():
        raise HTTPException(status_code=404, detail="Stem file not found")
    headers = {"Accept-Ranges": "bytes"}
    if download:
        asset = await database.get_asset(sha256)
        base_stem = _safe_unicode_stem(asset["display_name"], fallback=sha256[:8]) if asset else sha256[:8]
        dl_name = f"{base_stem} [{Path(safe_fname).stem}].wav"
        headers["Content-Disposition"] = _content_disposition_utf8(dl_name)
    return FileResponse(stem_path, media_type="audio/wav", headers=headers)


class MidiRequest(BaseModel):
    stem_engine: str | None = None
    stem_name: str | None = None
    force: bool = False


@app.post("/api/assets/{sha256}/midi")
async def trigger_midi(sha256: str, body: MidiRequest) -> dict[str, Any]:
    try:
        return await worker_manager.run_midi(
            sha256,
            stem_engine=body.stem_engine,
            stem_name=body.stem_name,
            force=body.force,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/assets/{sha256}/midi")
async def get_asset_midi(sha256: str) -> dict[str, Any]:
    analyses = await database.list_analyses_for_asset(sha256)
    midi_a = next((a for a in analyses if a["task_type"] == "midi"), None)
    if not midi_a:
        return {"ready": False, "notes": []}
    notes_file = BASE_DIR / midi_a["artifact_path"] / "notes.json"
    notes = json.loads(notes_file.read_text(encoding="utf-8")).get("notes", []) if notes_file.exists() else []
    return {
        "ready": True,
        "summary": midi_a.get("summary", {}),
        "notes": notes,
        "download_url": f"/api/assets/{sha256}/midi/download",
    }


@app.get("/api/assets/{sha256}/midi/download")
async def download_asset_midi(sha256: str):
    analyses = await database.list_analyses_for_asset(sha256)
    midi_a = next((a for a in analyses if a["task_type"] == "midi"), None)
    if not midi_a:
        raise HTTPException(status_code=404, detail="MIDI not extracted yet")
    midi_path = BASE_DIR / midi_a["artifact_path"] / "notes.mid"
    if not midi_path.exists():
        raise HTTPException(status_code=404, detail="MIDI file missing")
    asset = await database.get_asset(sha256)
    safe_stem = _safe_unicode_stem(asset["display_name"], fallback=sha256[:8]) if asset else sha256[:8]
    return FileResponse(
        midi_path,
        media_type="audio/midi",
        headers={"Content-Disposition": _content_disposition_utf8(f"{safe_stem}.mid")},
    )


@app.get("/lan-auth")
async def lan_auth_page() -> HTMLResponse:
    return HTMLResponse(
        """<!DOCTYPE html>
<html lang="ru"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>KAW LAN Access PIN</title>
<style>
  body{background:#111318;color:#D8E0EC;font-family:Consolas,monospace;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:16px;}
  .box{background:#161920;border:1px solid #00E5FF;padding:20px;width:100%;max-width:320px;display:flex;flex-direction:column;gap:12px;}
  h1{font-size:13px;letter-spacing:0.12em;color:#00E5FF;margin:0;text-transform:uppercase;}
  input{background:#000;color:#00E5FF;border:1px solid #262C38;padding:12px;font-size:22px;letter-spacing:0.3em;text-align:center;font-family:Consolas,monospace;}
  button{background:#0A1C24;color:#00E5FF;border:1px solid #00E5FF;padding:10px;font-size:12px;letter-spacing:0.1em;cursor:pointer;text-transform:uppercase;}
  #err{color:#E04F5F;font-size:11px;min-height:14px;}
</style></head>
<body><div class="box">
  <h1>KAW // LAN ACCESS PIN</h1>
  <div style="font-size:11px;color:#6E788A;">Введите 6-значный PIN из раздела «Настройки» на ПК:</div>
  <input id="pin" type="password" inputmode="numeric" maxlength="6" placeholder="••••••" autofocus/>
  <button id="btn">ПОДКЛЮЧИТЬСЯ</button>
  <div id="err"></div>
</div>
<script>
  async function go(){
    const pin = document.getElementById('pin').value.trim();
    const r = await fetch('/api/auth/pin', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({pin})});
    if(r.ok){ window.location.replace('/'); } else { document.getElementById('err').textContent = 'Неверный PIN'; }
  }
  document.getElementById('btn').onclick = go;
  document.getElementById('pin').onkeydown = (e) => { if(e.key === 'Enter') go(); };
</script></body></html>"""
    )


class PinAuthRequest(BaseModel):
    pin: str


@app.post("/api/auth/pin")
async def verify_lan_pin(body: PinAuthRequest, request: Request) -> JSONResponse:
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    recent = [ts for ts in _PIN_FAILS.get(ip, []) if now - ts < 60.0]
    if len(recent) >= 5:
        raise HTTPException(status_code=429, detail="Too many failed PIN attempts. Wait 60 seconds.")

    cfg = config_manager.load_config()
    net = cfg.get("network") or {}
    real_pin = str(net.get("pin", "")).strip()
    salt = str(net.get("cookie_salt", ""))
    if not real_pin or not hmac.compare_digest(body.pin.strip(), real_pin):
        recent.append(now)
        _PIN_FAILS[ip] = recent
        raise HTTPException(status_code=401, detail="Invalid PIN")

    _PIN_FAILS.pop(ip, None)
    resp = JSONResponse({"status": "authenticated"})
    resp.set_cookie(
        key="kaw_lan_auth",
        value=_pin_cookie_token(real_pin, salt),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return resp


@app.get("/api/network/info")
async def get_network_info(request: Request) -> dict[str, Any]:
    cfg = config_manager.load_config()
    net = cfg.get("network", {})
    is_local = _is_local_request(request)
    lan_ip = await asyncio.to_thread(config_manager.get_lan_ip)
    port = config_manager.get_server_port(cfg)
    return {
        "is_local": is_local,
        "lan_enabled": bool(net.get("lan_enabled", False)),
        "port": port,
        "lan_ip": lan_ip,
        "lan_url": f"http://{lan_ip}:{port}",
        "pin": net.get("pin", "") if is_local else None,
    }


@app.post("/api/network/regenerate-pin")
async def regenerate_lan_pin() -> dict[str, str]:
    cfg = config_manager.load_config()
    new_pin = config_manager.generate_pin()
    cfg.setdefault("network", {})["pin"] = new_pin
    config_manager.save_config(cfg)
    return {"status": "ok", "pin": new_pin}


@app.get("/api/jobs/active")
async def get_active_jobs() -> dict[str, Any]:
    return {"jobs": worker_manager.get_active_jobs_list()}


class ControlClaimRequest(BaseModel):
    client_id: str
    label: str = "Client"


@app.get("/api/control/status")
async def get_control_status(request: Request) -> dict[str, Any]:
    return {
        "controller_id": CONTROL_LEASE["controller_id"],
        "label": CONTROL_LEASE["label"],
        "is_local": _is_local_request(request),
    }


@app.post("/api/control/claim")
async def claim_control(body: ControlClaimRequest) -> dict[str, Any]:
    CONTROL_LEASE["controller_id"] = body.client_id
    CONTROL_LEASE["label"] = body.label
    await ws_manager.broadcast("control_changed", dict(CONTROL_LEASE))
    return {"status": "claimed", **CONTROL_LEASE}


# --- Telegram Bot Manager API (Phase 4.5B) ---

@app.get("/api/bot/status")
async def get_bot_status() -> dict[str, Any]:
    return bot_manager.get_status()


class BotTokenRequest(BaseModel):
    token: str


@app.post("/api/bot/token")
async def set_bot_token(body: BotTokenRequest) -> dict[str, Any]:
    bot_mod.save_bot_token(body.token)
    return {"status": "saved", "token_configured": bool(bot_mod.read_bot_token())}


@app.post("/api/bot/start")
async def start_bot() -> dict[str, Any]:
    try:
        return await bot_manager.start()
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/bot/stop")
async def stop_bot() -> dict[str, Any]:
    return await bot_manager.stop()


@app.post("/api/bot/pair-code")
async def generate_bot_pair_code() -> dict[str, Any]:
    return bot_manager.generate_pair_code()


class VerifyPairRequest(BaseModel):
    code: str
    telegram_id: str


@app.post("/api/bot/verify-pair")
async def verify_bot_pair(body: VerifyPairRequest, request: Request) -> dict[str, Any]:
    if request.headers.get("X-KAW-Internal-Token") != bot_manager.internal_token:
        raise HTTPException(status_code=403, detail="Invalid internal token")
    ok = bot_manager.verify_and_consume_pair_code(body.code, body.telegram_id)
    return {"paired": ok}


class BotEventRequest(BaseModel):
    status: str | None = None
    message: str | None = None


@app.post("/api/bot/event")
async def receive_bot_event(body: BotEventRequest, request: Request) -> dict[str, str]:
    if request.headers.get("X-KAW-Internal-Token") != bot_manager.internal_token:
        raise HTTPException(status_code=403, detail="Invalid internal token")
    await bot_manager.handle_bot_event(body.status, body.message)
    return {"status": "ok"}


# --- VST3 Plugins API (Portable & System) ---

class Vst3ToggleRequest(BaseModel):
    plugin_id: str
    enabled: bool


class Vst3ModuleToggleRequest(BaseModel):
    enabled: bool


class Vst3InstallRequest(BaseModel):
    catalog_id: str


class Vst3EditorRequest(BaseModel):
    path: str
    params: dict[str, Any] = {}
    raw_state_b64: str | None = None


class Vst3EditorCloseRequest(BaseModel):
    path: str


@app.post("/api/plugins/vst3/editor")
async def open_vst3_native_editor(body: Vst3EditorRequest, request: Request) -> dict[str, Any]:
    if not _is_local_request(request):
        raise HTTPException(status_code=403, detail="VST3 native UI can only be opened on the local host")
    try:
        return await plugin_manager.open_vst3_editor(
            plugin_path=body.path,
            params=body.params,
            raw_state_b64=body.raw_state_b64,
        )
    except Exception as exc:
        log.error("VST3 editor error (%s): %s", body.path, exc)
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/plugins/vst3/editor/close")
async def close_vst3_native_editor(body: Vst3EditorCloseRequest, request: Request) -> dict[str, Any]:
    if not _is_local_request(request):
        raise HTTPException(status_code=403, detail="Local-only endpoint")
    closed = await plugin_manager.close_vst3_editor(body.path)
    return {"closed": closed}


@app.get("/api/plugins/vst3")
async def list_vst3_plugins() -> dict[str, Any]:
    cfg = config_manager.load_config()
    mod_enabled = bool((cfg.get("modules") or {}).get("vst3_plugins", {}).get("enabled", True))
    data = plugin_manager.scan_vst3_plugins()
    data["module_enabled"] = mod_enabled
    return data


@app.post("/api/plugins/vst3/module")
async def toggle_vst3_module(body: Vst3ModuleToggleRequest) -> dict[str, Any]:
    cfg = config_manager.load_config()
    cfg.setdefault("modules", {}).setdefault("vst3_plugins", {})["enabled"] = bool(body.enabled)
    config_manager.save_config(cfg)
    return {"module_enabled": bool(body.enabled)}


@app.post("/api/plugins/vst3/toggle")
async def toggle_vst3_plugin(body: Vst3ToggleRequest) -> dict[str, Any]:
    return plugin_manager.set_vst3_enabled(body.plugin_id, body.enabled)


@app.get("/api/plugins/vst3/params")
async def get_vst3_plugin_params(path: str = Query(...)) -> dict[str, Any]:
    try:
        return await plugin_manager.inspect_vst3_parameters(path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/plugins/vst3/install")
async def install_vst3_from_catalog(body: Vst3InstallRequest) -> dict[str, Any]:
    try:
        res = await plugin_manager.install_catalog_vst3(body.catalog_id)
        return res
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/plugins/vst3/{plugin_id}")
async def remove_local_vst3(plugin_id: str) -> dict[str, Any]:
    ok = plugin_manager.uninstall_local_vst3(plugin_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Local KAW VST3 plugin not found")
    return {"deleted": True, "plugin_id": plugin_id}


# --- Built-in Dynamic Help & User Guide API ---

class HelpConfigRequest(BaseModel):
    enabled: bool = True
    tooltip_delay_ms: int = 700


def _classify_guide_section(title: str, idx: int) -> str:
    t = title.lower()
    if "навигация" in t or "транспорт" in t:
        return "transport"
    if "горячие клавиши" in t:
        return "hotkeys"
    if "библиотек" in t:
        return "library"
    if "таймлайн" in t or "audit" in t or "explorer" in t:
        return "studio"
    if "vst3" in t or "panel 07" in t:
        return "vst3"
    if "мастер-рэк" in t or "panel 05" in t:
        return "master"
    if "караоке" in t or "panel 04" in t:
        return "lyrics"
    if "beat grid" in t or "panel 06" in t:
        return "beatgrid"
    if "stems" in t or "midi" in t or "panel 03" in t:
        return "stems"
    if "lan" in t or "mobile" in t:
        return "lan"
    if "telegram" in t:
        return "telegram"
    return f"sec_{idx}"


@app.get("/api/docs/guide")
async def get_user_guide_sections() -> dict[str, Any]:
    guide_path = BASE_DIR / "docs" / "USER_GUIDE.md"
    cfg = config_manager.load_config()
    help_cfg = (cfg.get("modules") or {}).get("help_system") or {"enabled": True, "tooltip_delay_ms": 700}

    sections: list[dict[str, Any]] = []
    if guide_path.exists():
        lines = guide_path.read_text(encoding="utf-8", errors="replace").splitlines()
        cur_title = "Обзор KAW"
        cur_level = 1
        cur_buf: list[str] = []
        idx = 0
        for ln in lines:
            m = re.match(r"^(#{2,3})\s+(.+)$", ln.strip())
            if m:
                body = "\n".join(cur_buf).strip()
                if body:
                    sections.append(
                        {
                            "id": _classify_guide_section(cur_title, idx),
                            "title": cur_title,
                            "level": cur_level,
                            "markdown": body,
                        }
                    )
                    idx += 1
                cur_level = len(m.group(1))
                cur_title = m.group(2).strip()
                cur_buf = []
            else:
                cur_buf.append(ln)
        tail = "\n".join(cur_buf).strip()
        if tail:
            sections.append(
                {
                    "id": _classify_guide_section(cur_title, idx),
                    "title": cur_title,
                    "level": cur_level,
                    "markdown": tail,
                }
            )
    return {"sections": sections, "config": help_cfg}


@app.post("/api/help/config")
async def update_help_config(body: HelpConfigRequest) -> dict[str, Any]:
    cfg = config_manager.load_config()
    delay = max(0, min(3000, int(body.tooltip_delay_ms)))
    cfg.setdefault("modules", {})["help_system"] = {
        "enabled": bool(body.enabled),
        "tooltip_delay_ms": delay,
    }
    config_manager.save_config(cfg)
    return cfg["modules"]["help_system"]


class DesktopConfigRequest(BaseModel):
    tray_enabled: bool = False
    minimize_to_tray_on_close: bool = True


@app.get("/api/desktop/config")
async def get_desktop_config() -> dict[str, Any]:
    cfg = config_manager.load_config()
    return cfg.get("desktop") or {"tray_enabled": False, "minimize_to_tray_on_close": True}


@app.post("/api/desktop/config")
async def update_desktop_config(body: DesktopConfigRequest) -> dict[str, Any]:
    cfg = config_manager.load_config()
    cfg["desktop"] = {
        "tray_enabled": bool(body.tray_enabled),
        "minimize_to_tray_on_close": bool(body.minimize_to_tray_on_close),
    }
    config_manager.save_config(cfg)
    await ws_manager.broadcast("desktop_config_changed", cfg["desktop"])
    return cfg["desktop"]


class UiConfigRequest(BaseModel):
    language: str = "en"


@app.get("/api/ui/config")
async def get_ui_config() -> dict[str, Any]:
    cfg = config_manager.load_config()
    return cfg.get("ui") or {"language": "en"}


@app.post("/api/ui/config")
async def update_ui_config(body: UiConfigRequest) -> dict[str, Any]:
    lang = body.language if body.language in ("en", "uk", "ru") else "en"
    cfg = config_manager.load_config()
    cfg["ui"] = {"language": lang}
    config_manager.save_config(cfg)
    return cfg["ui"]


class BotPresetsUpdateRequest(BaseModel):
    allowed_presets: list[str]


@app.get("/api/bot/presets")
async def get_bot_presets() -> dict[str, Any]:
    cfg = config_manager.load_config()
    tg_cfg = (cfg.get("modules") or {}).get("telegram_bot") or {}
    saved = tg_cfg.get("allowed_presets")
    all_ids = list(MASTER_PRESETS.keys())
    if isinstance(saved, list):
        allowed = [pid for pid in saved if pid in MASTER_PRESETS]
    else:
        allowed = all_ids
    items = [
        {"id": pid, "name": pdata.get("name", pid), "enabled": pid in allowed}
        for pid, pdata in MASTER_PRESETS.items()
    ]
    return {
        "allowed_presets": allowed,
        "items": items,
        "presets": {pid: MASTER_PRESETS[pid] for pid in allowed},
    }


@app.post("/api/bot/presets")
async def save_bot_presets(body: BotPresetsUpdateRequest) -> dict[str, Any]:
    allowed = [pid for pid in body.allowed_presets if pid in MASTER_PRESETS]
    cfg = config_manager.load_config()
    cfg.setdefault("modules", {}).setdefault("telegram_bot", {})["allowed_presets"] = allowed
    config_manager.save_config(cfg)
    return {"allowed_presets": allowed}


@app.websocket("/ws/events")
async def websocket_events(ws: WebSocket) -> None:
    host = ws.client.host if ws.client else None
    is_local = host in ("127.0.0.1", "::1", "localhost")
    origin = ws.headers.get("origin", "")
    req_host = ws.headers.get("host", "")
    if origin and req_host and not (origin.endswith(f"://{req_host}") or origin.startswith("http://127.0.0.1") or origin.startswith("http://localhost")):
        await ws.close(code=1008)
        return
    if not is_local:
        cfg = config_manager.load_config()
        net = cfg.get("network") or {}
        real_pin = str(net.get("pin", "")).strip()
        expected = _pin_cookie_token(real_pin, str(net.get("cookie_salt", ""))) if real_pin else ""
        if not expected or not hmac.compare_digest(ws.cookies.get("kaw_lan_auth", ""), expected):
            await ws.close(code=1008)
            return
    await ws_manager.connect(ws)
    try:
        bot_st = bot_manager.get_status()
        if not is_local:
            bot_st = {
                "running": bot_st.get("running", False),
                "status": bot_st.get("status", "STOPPED"),
                "enabled_in_config": bot_st.get("enabled_in_config", False),
            }
        # State Sync on connect: immediately push active jobs, control lease & live bot status
        await ws.send_text(
            json.dumps(
                {
                    "event": "jobs_snapshot",
                    "payload": {
                        "jobs": worker_manager.get_active_jobs_list(),
                        "control": CONTROL_LEASE,
                        "bot": bot_st,
                    },
                },
                ensure_ascii=False,
            )
        )
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text('{"event":"pong","payload":{}}')
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)
