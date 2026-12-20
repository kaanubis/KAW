"""Named Mastering Presets Manager for KaAnubis Audio Workbench (KAW).

Combines built-in factory presets (`BUILTIN_PRESETS`) with user-saved JSON preset files
stored in `<BASE_DIR>/presets/<preset_id>.json`.
Used uniformly by FastAPI Core (Studio UI + Telegram Bot) and `kaw_cli.py`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
PRESETS_DIR = BASE_DIR / "presets"

BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "streaming_14": {
        "name": "Streaming Clean (-14 LUFS)",
        "builtin": True,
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
        "builtin": True,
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
        "builtin": True,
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
        "builtin": True,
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
        "builtin": True,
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
        "builtin": True,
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


def sanitize_preset_id(raw_name: str) -> str:
    """Convert any human preset name into a safe filesystem ID (`a-z0-9_-`)."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw_name or "").strip().lower()).strip("_-")
    if not cleaned:
        cleaned = "custom_preset"
    return cleaned[:48]


def get_all_presets() -> dict[str, dict[str, Any]]:
    """Return merged dictionary of built-in presets + user JSON presets from `./presets/`."""
    merged: dict[str, dict[str, Any]] = json.loads(json.dumps(BUILTIN_PRESETS))
    if not PRESETS_DIR.exists():
        return merged
    for pfile in sorted(PRESETS_DIR.glob("*.json"), key=lambda p: p.name.lower()):
        pid = sanitize_preset_id(pfile.stem)
        if pid in BUILTIN_PRESETS:
            continue
        try:
            data = json.loads(pfile.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("recipe"), dict):
                merged[pid] = {
                    "name": str(data.get("name") or pid).strip() or pid,
                    "builtin": False,
                    "file": str(pfile.relative_to(BASE_DIR)).replace("\\", "/"),
                    "recipe": data["recipe"],
                }
        except Exception:
            continue
    return merged


def save_user_preset(name: str, recipe: dict[str, Any], preset_id: str | None = None) -> dict[str, Any]:
    """Save a named preset into `<BASE_DIR>/presets/<preset_id>.json`."""
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Preset name cannot be empty")
    pid = sanitize_preset_id(preset_id or clean_name)
    if pid in BUILTIN_PRESETS:
        pid = f"{pid}_custom"
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = (PRESETS_DIR / f"{pid}.json").resolve()
    if PRESETS_DIR.resolve() not in out_file.parents:
        raise ValueError("Invalid preset path")

    payload = {
        "id": pid,
        "name": clean_name,
        "recipe": recipe,
    }
    out_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "id": pid,
        "name": clean_name,
        "builtin": False,
        "file": str(out_file.relative_to(BASE_DIR)).replace("\\", "/"),
        "recipe": recipe,
    }


def delete_user_preset(preset_id: str) -> bool:
    pid = sanitize_preset_id(preset_id)
    if pid in BUILTIN_PRESETS:
        raise ValueError("Built-in factory presets cannot be deleted")
    target = PRESETS_DIR / f"{pid}.json"
    if target.exists():
        target.unlink(missing_ok=True)
        return True
    return False


def resolve_preset_spec(preset_arg: str) -> tuple[str, dict[str, Any]]:
    """Resolve a preset by ID, display name, or path to a `.json` file (for CLI & API)."""
    raw = str(preset_arg or "").strip()
    if not raw:
        raise ValueError("Preset identifier or file path is empty")
    p = Path(raw)
    if p.exists() and p.is_file():
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        recipe = data.get("recipe") if isinstance(data.get("recipe"), dict) else data
        if not isinstance(recipe, dict):
            raise ValueError(f"Invalid preset JSON format in {p}")
        return str(data.get("name") or p.stem), recipe

    all_p = get_all_presets()
    if raw in all_p:
        return all_p[raw]["name"], all_p[raw]["recipe"]
    low = raw.lower()
    for pid, pdata in all_p.items():
        if pid.lower() == low or str(pdata.get("name") or "").lower() == low:
            return pdata["name"], pdata["recipe"]
    raise KeyError(f"Preset '{preset_arg}' not found in built-in presets, ./presets/, or as a file path")
