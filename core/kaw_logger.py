"""KaAnubis Audio Workbench (KAW) — Rotating Debug & Event Logger (Beta Telemetry).

Writes all backend events, HTTP errors, worker/VST3 traces, and frontend JS errors
to `./logs/kaw_debug.log` (UTF-8, 5 MB x 3 rotating backups).
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
LOGS_DIR = BASE_DIR / "logs"
LOG_FILE = LOGS_DIR / "kaw_debug.log"

_CONFIGURED = False


def setup_logging() -> Path:
    global _CONFIGURED
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    if not _CONFIGURED:
        root = logging.getLogger("kaw")
        root.setLevel(logging.INFO)
        handler = RotatingFileHandler(
            str(LOG_FILE),
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
        handler.setFormatter(fmt)
        root.addHandler(handler)
        root.propagate = False
        _CONFIGURED = True
    return LOG_FILE


def get_logger(name: str = "kaw") -> logging.Logger:
    setup_logging()
    return logging.getLogger(name if name.startswith("kaw") else f"kaw.{name}")
