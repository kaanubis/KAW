"""Telegram Bot Process Manager (Detachable Thin Bot Adapter) for KAW."""

from __future__ import annotations

import asyncio
import os
import secrets
import subprocess
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Coroutine

import config_manager

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent
ENV_PATH = BASE_DIR / ".env"
BOT_SCRIPT = CORE_DIR / "integrations" / "telegram_bot" / "bot.py"
BOT_VENV_PY = BASE_DIR / "engines" / "bot_telegram" / "Scripts" / "python.exe"
BOT_PID_FILE = BASE_DIR / ".cache" / "bot.pid"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BroadcastFn = Callable[[str, dict[str, Any]], Coroutine[Any, Any, None]]


def read_bot_token() -> str:
    env_val = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if env_val:
        return env_val
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s.startswith("TELEGRAM_BOT_TOKEN="):
                return s.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def save_bot_token(token: str) -> None:
    lines: list[str] = []
    if ENV_PATH.exists():
        lines = [
            l for l in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
            if not l.strip().startswith("TELEGRAM_BOT_TOKEN=")
        ]
    if token.strip():
        lines.append(f"TELEGRAM_BOT_TOKEN={token.strip()}")
    ENV_PATH.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


class BotManager:
    def __init__(self, broadcast: BroadcastFn) -> None:
        self.broadcast = broadcast
        self.internal_token = secrets.token_hex(16)
        self.proc: asyncio.subprocess.Process | None = None
        self.status: str = "STOPPED"  # STOPPED | STARTING | IDLE | BUSY | ERROR
        self.status_detail: str = ""
        self.logs: deque[str] = deque(maxlen=160)
        self.pair_code: str | None = None
        self.pair_expires_at: float = 0.0
        self.pair_failed_attempts: int = 0

    def is_running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    def append_log(self, line: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] {line}")

    def generate_pair_code(self) -> dict[str, Any]:
        self.pair_code = f"{secrets.randbelow(900000) + 100000}"
        self.pair_expires_at = time.time() + 600  # 10 minutes
        self.pair_failed_attempts = 0
        self.append_log("Generated one-time /pair code (valid 10 min).")
        return {"pair_code": self.pair_code, "expires_in_sec": 600}

    def verify_and_consume_pair_code(self, code: str, telegram_id: str) -> bool:
        import hmac
        if not self.pair_code or time.time() > self.pair_expires_at:
            self.pair_code = None
            return False
        if not hmac.compare_digest(code.strip(), self.pair_code):
            self.pair_failed_attempts += 1
            if self.pair_failed_attempts >= 5:
                self.pair_code = None
                self.append_log("Pair code invalidated after 5 failed attempts.")
            return False
        self.pair_code = None
        self.pair_failed_attempts = 0
        cfg = config_manager.load_config()
        cfg.setdefault("modules", {}).setdefault("telegram_bot", {})["owner_telegram_id"] = str(telegram_id)
        config_manager.save_config(cfg)
        self.append_log(f"Owner paired successfully: telegram_id={telegram_id}")
        return True

    def get_status(self) -> dict[str, Any]:
        cfg = config_manager.load_config()
        tg_cfg = cfg.get("modules", {}).get("telegram_bot", {})
        running = self.is_running()
        if not running and self.status not in ("STOPPED", "ERROR"):
            self.status = "STOPPED"
        return {
            "running": running,
            "pid": self.proc.pid if running and self.proc else None,
            "status": self.status,
            "detail": self.status_detail,
            "engine_installed": BOT_VENV_PY.exists(),
            "token_configured": bool(read_bot_token()),
            "enabled_in_config": bool(tg_cfg.get("enabled", False)),
            "owner_telegram_id": str(tg_cfg.get("owner_telegram_id", "")),
            "pair_code": self.pair_code if (self.pair_code and time.time() < self.pair_expires_at) else None,
            "logs": list(self.logs),
        }

    async def handle_bot_event(self, status: str | None, message: str | None) -> None:
        if status in ("IDLE", "BUSY", "ERROR", "STARTING"):
            self.status = status
        if message:
            self.status_detail = message
            self.append_log(message)
            await self.broadcast("bot_log", {"line": self.logs[-1]})
        await self.broadcast("bot_status", self.get_status())

    async def start(self) -> dict[str, Any]:
        if self.is_running():
            return {"status": "already_running", **self.get_status()}
        if not BOT_VENV_PY.exists():
            raise RuntimeError("Engine 'bot_telegram' is not installed.")
        token = read_bot_token()
        if not token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured. Save your token in Settings -> Telegram Bot.")
        if not BOT_SCRIPT.exists():
            raise RuntimeError(f"Bot script not found: {BOT_SCRIPT}")

        self.status = "STARTING"
        self.status_detail = "Booting Telegram Bot..."
        self.append_log("Starting Telegram Bot (Thin Bot Adapter)...")

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["TELEGRAM_BOT_TOKEN"] = token
        env["KAW_API_URL"] = "http://127.0.0.1:8765"
        env["KAW_INTERNAL_TOKEN"] = self.internal_token

        # Kill any stale orphan bot process tree from a previous crash/restart
        if BOT_PID_FILE.exists():
            try:
                old_pid = int(BOT_PID_FILE.read_text(encoding="utf-8").strip())
                if old_pid > 0:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(old_pid)],
                        capture_output=True,
                        creationflags=CREATE_NO_WINDOW,
                    )
            except Exception:
                pass
            BOT_PID_FILE.unlink(missing_ok=True)

        self.proc = await asyncio.create_subprocess_exec(
            str(BOT_VENV_PY),
            str(BOT_SCRIPT),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=str(BASE_DIR),
            env=env,
            creationflags=CREATE_NO_WINDOW,
        )
        try:
            BOT_PID_FILE.parent.mkdir(parents=True, exist_ok=True)
            BOT_PID_FILE.write_text(str(self.proc.pid), encoding="utf-8")
        except Exception:
            pass
        asyncio.create_task(self._monitor_output(self.proc))
        await self.broadcast("bot_status", self.get_status())
        return {"status": "started", **self.get_status()}

    async def _monitor_output(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        try:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").rstrip()
                if text:
                    self.append_log(text)
                    await self.broadcast("bot_log", {"line": self.logs[-1]})
        except Exception:
            pass
        rc = await proc.wait()
        if self.proc is proc:
            self.proc = None
            if self.status != "STOPPED":
                self.status = "ERROR" if rc != 0 else "STOPPED"
                self.status_detail = f"Exited (code {rc})"
                self.append_log(f"Bot process exited with code {rc}")
            await self.broadcast("bot_status", self.get_status())

    async def stop(self) -> dict[str, Any]:
        proc = self.proc
        self.status = "STOPPED"
        self.status_detail = "Stopped by user"
        if proc and proc.returncode is None:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                proc.kill()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except Exception:
                pass
        self.proc = None
        BOT_PID_FILE.unlink(missing_ok=True)
        self.append_log("Telegram Bot stopped.")
        await self.broadcast("bot_status", self.get_status())
        return {"status": "stopped", **self.get_status()}
