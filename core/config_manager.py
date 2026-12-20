"""Configuration, Storage Telemetry, Atomic SQLite Backup & SemVer Package Auditor."""

from __future__ import annotations

import json
import os
import secrets
import socket
import sqlite3
import subprocess
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from platform_utils import subproc_kwargs, venv_python

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
CONFIG_PATH = BASE_DIR / "kaw_config.json"


def generate_pin() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        return "127.0.0.1"


DEFAULT_CONFIG: dict[str, Any] = {
    "paths": {
        "import_dir": "./media_pool",
        "export_dir": "./renders",
        "backup_dir": "./backups",
    },
    "network": {
        "lan_enabled": False,
        "port": 8765,
        "pin": "",
    },
    "modules": {
        "telegram_bot": {
            "enabled": False,
            "owner_telegram_id": "",
        },
        "vst3_plugins": {
            "enabled": True,
        },
        "help_system": {
            "enabled": True,
            "tooltip_delay_ms": 700,
        },
    },
    "plugins": {
        "disabled_vst3": [],
    },
    "desktop": {
        "tray_enabled": False,
        "minimize_to_tray_on_close": True,
    },
    "ui": {
        "language": "en",
    },
}

# Verified compatible major/minor ranges for SemVer risk warnings
COMPATIBLE_RANGES: dict[str, tuple[int, int]] = {
    "fastapi": (0, 200),
    "uvicorn": (0, 99),
    "aiosqlite": (0, 99),
    "mutagen": (1, 99),
    "numpy": (2, 5),
    "scipy": (1, 20),
    "librosa": (0, 2),
    "soundfile": (0, 20),
    "pyloudnorm": (0, 2),
    "matplotlib": (3, 15),
}


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(base))
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        data = json.loads(json.dumps(DEFAULT_CONFIG))
        data["network"]["pin"] = generate_pin()
        data["network"]["cookie_salt"] = secrets.token_hex(16)
        save_config(data, merge=False)
        return data
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        data = json.loads(json.dumps(DEFAULT_CONFIG))
    changed = False
    merged = _deep_merge(DEFAULT_CONFIG, data)
    if merged != data:
        data = merged
        changed = True
    if not data["network"].get("pin"):
        data["network"]["pin"] = generate_pin()
        changed = True
    if not data["network"].get("cookie_salt"):
        data["network"]["cookie_salt"] = secrets.token_hex(16)
        changed = True
    if changed:
        save_config(data, merge=False)
    return data


def get_server_port(cfg: dict[str, Any] | None = None) -> int:
    """Return validated TCP port for KAW web UI & internal API (1024..65535, default 8765)."""
    data = cfg if cfg is not None else load_config()
    raw = (data.get("network") or {}).get("port", 8765)
    try:
        p = int(raw)
        if 1024 <= p <= 65535:
            return p
    except (TypeError, ValueError):
        pass
    return 8765


def save_config(cfg: dict[str, Any], merge: bool = True) -> dict[str, Any]:
    if merge and CONFIG_PATH.exists():
        try:
            existing = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
            cfg = _deep_merge(existing, cfg)
        except Exception:
            pass
    if isinstance(cfg.get("network"), dict):
        cfg["network"]["port"] = get_server_port(cfg)
    for p in cfg.get("paths", {}).values():
        if p:
            resolve_dir(str(p)).mkdir(parents=True, exist_ok=True)
    tmp_path = CONFIG_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp_path), str(CONFIG_PATH))
    return cfg


def resolve_dir(path_str: str, fallback: str = ".") -> Path:
    raw = (path_str or fallback).strip()
    p = Path(raw)
    return p.resolve() if p.is_absolute() else (BASE_DIR / p).resolve()


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def get_storage_stats() -> dict[str, Any]:
    cfg = load_config()
    db_size = sum(
        (BASE_DIR / name).stat().st_size
        for name in ("catalog.db", "catalog.db-wal", "catalog.db-shm")
        if (BASE_DIR / name).exists()
    )
    media_size = _dir_size_bytes(BASE_DIR / "media_pool")
    renders_size = _dir_size_bytes(BASE_DIR / "renders")
    cache_size = _dir_size_bytes(BASE_DIR / ".cache")
    engines_size = _dir_size_bytes(BASE_DIR / "engines")
    backup_dir = resolve_dir(cfg["paths"]["backup_dir"], "./backups")
    backups_size = _dir_size_bytes(backup_dir)
    total = db_size + media_size + renders_size + cache_size + engines_size + backups_size

    return {
        "db_bytes": db_size,
        "media_pool_bytes": media_size,
        "renders_bytes": renders_size,
        "cache_bytes": cache_size,
        "engines_bytes": engines_size,
        "backups_bytes": backups_size,
        "total_bytes": total,
    }


def backup_sqlite_wal(db_path: Path) -> dict[str, Any]:
    """Atomic hot backup of SQLite WAL database using sqlite3.Connection.backup()."""
    cfg = load_config()
    backup_dir = resolve_dir(cfg["paths"]["backup_dir"], "./backups")
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"catalog_backup_{ts}.db"

    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    return {
        "status": "ok",
        "path": str(dest),
        "size_bytes": dest.stat().st_size,
    }


def _parse_ver_tuple(v: str) -> tuple[int, int, int]:
    parts: list[int] = []
    for token in v.split("."):
        num = ""
        for ch in token:
            if ch.isdigit():
                num += ch
            else:
                break
        if num:
            parts.append(int(num))
        if len(parts) == 3:
            break
    while len(parts) < 3:
        parts.append(0)
    return parts[0], parts[1], parts[2]


def _classify_update_risk(pkg: str, current: str, latest: str) -> tuple[str, str]:
    c = _parse_ver_tuple(current)
    l = _parse_ver_tuple(latest)
    if l <= c:
        return "up_to_date", "Актуальная версия"
    if l[0] > c[0]:
        return "breaking", f"Major-обновление ({current} -> {latest}): высокий риск несовместимости API!"
    rng = COMPATIBLE_RANGES.get(pkg.lower())
    if rng and (l[0] != rng[0] or l[1] > rng[1]):
        return "breaking", f"Выходит за проверенный диапазон ({rng[0]}.0..{rng[0]}.{rng[1]}): риск нестабильности."
    if l[1] > c[1]:
        return "caution", f"Minor-обновление ({current} -> {latest}): новые фичи, проверьте совместимость."
    return "safe", f"Patch-обновление ({current} -> {latest}): безопасные исправления."


def _fetch_pypi_latest(pkg: str) -> str | None:
    try:
        req = urllib.request.Request(
            f"https://pypi.org/pypi/{pkg}/json",
            headers={"User-Agent": "KAW-Package-Auditor/0.2"},
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            data = json.loads(r.read().decode("utf-8"))
            return data.get("info", {}).get("version")
    except Exception:
        return None


def inspect_packages(check_updates: bool = False) -> list[dict[str, Any]]:
    """Collect installed versions of key libraries across env_core and installed engines."""
    targets = [
        ("env_core", venv_python(BASE_DIR / "env_core"), ["fastapi", "uvicorn", "aiosqlite", "mutagen"]),
        (
            "xray_librosa_010",
            venv_python(BASE_DIR / "engines" / "xray_librosa_010"),
            ["librosa", "scipy", "numpy", "soundfile", "pyloudnorm", "matplotlib"],
        ),
        (
            "master_pedalboard_v1",
            venv_python(BASE_DIR / "engines" / "master_pedalboard_v1"),
            ["pedalboard", "scipy", "pyloudnorm", "soundfile"],
        ),
    ]

    results: list[dict[str, Any]] = []
    for env_name, py_exe, pkgs in targets:
        if not py_exe.exists():
            continue
        code = "\n".join(
            [
                "import importlib.metadata, json",
                f"pkgs = {json.dumps(pkgs)}",
                "out = {}",
                "for p in pkgs:",
                "    try: out[p] = importlib.metadata.version(p)",
                "    except Exception: out[p] = None",
                "print(json.dumps(out))",
            ]
        )
        try:
            proc = subprocess.run(
                [str(py_exe), "-c", code],
                capture_output=True,
                text=True,
                timeout=8,
                **subproc_kwargs(),
            )
            versions = json.loads(proc.stdout) if proc.returncode == 0 else {}
        except Exception:
            versions = {}

        for pkg, cur_ver in versions.items():
            if not cur_ver:
                continue
            item: dict[str, Any] = {
                "env": env_name,
                "package": pkg,
                "current": cur_ver,
                "latest": None,
                "risk": "unchecked",
                "note": "Нажмите «Проверить обновления»",
            }
            if check_updates:
                latest = _fetch_pypi_latest(pkg)
                if latest:
                    risk, note = _classify_update_risk(pkg, cur_ver, latest)
                    item["latest"] = latest
                    item["risk"] = risk
                    item["note"] = note
                else:
                    item["risk"] = "unknown"
                    item["note"] = "Нет ответа от PyPI"
            results.append(item)

    return results
