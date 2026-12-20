"""Declarative uv Engine Manager: one-click install / remove isolated Python venvs."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Coroutine

import database
from platform_utils import subproc_kwargs, venv_python

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
MANIFEST_PATH = CORE_DIR / "engines_manifest.json"
ENGINES_DIR = BASE_DIR / "engines"

BroadcastFn = Callable[[str, dict[str, Any]], Coroutine[Any, Any, None]]


class EngineManager:
    def __init__(self, broadcast: BroadcastFn) -> None:
        self.broadcast = broadcast
        self._installing: set[str] = set()

    def load_manifest(self) -> dict[str, Any]:
        if not MANIFEST_PATH.exists():
            return {}
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    async def install_engine(self, engine_id: str) -> dict[str, Any]:
        manifest = self.load_manifest()
        if engine_id not in manifest:
            raise ValueError(f"Unknown engine_id: {engine_id}")
        if engine_id in self._installing:
            return {"status": "already_installing", "engine_id": engine_id}
        if not shutil.which("uv"):
            raise RuntimeError("`uv` not found in PATH")

        self._installing.add(engine_id)
        await database.set_engine_status(engine_id, "INSTALLING")
        await self.broadcast("engine_status", {"engine_id": engine_id, "status": "INSTALLING"})

        asyncio.create_task(self._run_install(engine_id, manifest[engine_id]))
        return {"status": "started", "engine_id": engine_id}

    async def _stream_cmd(self, engine_id: str, cmd: list[str]) -> int:
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
            **subproc_kwargs(),
        )
        assert proc.stdout is not None
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                await self.broadcast("engine_log", {"engine_id": engine_id, "line": text})
        return await proc.wait()

    async def _run_install(self, engine_id: str, spec: dict[str, Any]) -> None:
        venv_dir = ENGINES_DIR / engine_id
        py_ver = spec.get("python", "3.12")
        packages = spec.get("packages", [])
        extra_args = spec.get("extra_args", [])

        try:
            await self.broadcast("engine_log", {"engine_id": engine_id, "line": f"Creating venv ({py_ver}) in {venv_dir}..."})
            rc1 = await self._stream_cmd(engine_id, ["uv", "venv", "--clear", "--python", str(py_ver), str(venv_dir)])
            if rc1 != 0:
                raise RuntimeError(f"uv venv failed with exit code {rc1}")

            py_exe = venv_python(venv_dir)
            cmd = ["uv", "pip", "install", "--python", str(py_exe), *extra_args, *packages]
            await self.broadcast("engine_log", {"engine_id": engine_id, "line": f"Installing: {' '.join(packages)}..."})
            rc2 = await self._stream_cmd(engine_id, cmd)
            if rc2 != 0:
                raise RuntimeError(f"uv pip install failed with exit code {rc2}")

            await database.set_engine_status(engine_id, "READY")
            (venv_dir / ".kaw_ready").write_text("ok", encoding="utf-8")
            await self.broadcast("engine_status", {"engine_id": engine_id, "status": "READY"})
            await self.broadcast("engine_log", {"engine_id": engine_id, "line": f"[OK] {engine_id} READY."})
        except Exception as exc:
            await database.set_engine_status(engine_id, "ERROR")
            await self.broadcast("engine_status", {"engine_id": engine_id, "status": "ERROR", "error": str(exc)})
            await self.broadcast("engine_log", {"engine_id": engine_id, "line": f"[ERROR] {exc}"})
        finally:
            self._installing.discard(engine_id)

    async def remove_engine(self, engine_id: str) -> dict[str, Any]:
        manifest = self.load_manifest()
        if engine_id not in manifest:
            raise ValueError(f"Unknown engine_id: {engine_id}")
        if engine_id in self._installing:
            raise RuntimeError("Cannot remove while installing")
        venv_dir = (ENGINES_DIR / engine_id).resolve()
        if ENGINES_DIR.resolve() not in venv_dir.parents:
            raise ValueError("Invalid engine path")
        if venv_dir.exists():
            await asyncio.to_thread(shutil.rmtree, venv_dir, True)
        await database.set_engine_status(engine_id, "MISSING")
        await self.broadcast("engine_status", {"engine_id": engine_id, "status": "MISSING"})
        return {"status": "removed", "engine_id": engine_id}
