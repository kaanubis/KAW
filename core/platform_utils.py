"""Cross-platform OS helpers for KaAnubis Audio Workbench (KAW).

Centralizes Windows / Linux / macOS differences:
- Virtual environment Python executables (`Scripts/python.exe` vs `bin/python`)
- Hidden / detached subprocess kwargs (`CREATE_NO_WINDOW` on Windows, `start_new_session` on POSIX)
- Process-tree termination (`taskkill /F /T` on Windows, `os.killpg` on POSIX)
- Opening files and revealing paths in the OS file manager
- Executable names (`uv` / `ffmpeg` / `ffprobe` with `.exe` on Windows)
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

IS_WINDOWS: bool = os.name == "nt"
IS_LINUX: bool = sys.platform.startswith("linux")
IS_MACOS: bool = sys.platform == "darwin"

CREATE_NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def venv_python(venv_dir: Path, windowless: bool = False) -> Path:
    """Return the Python interpreter path inside a virtual environment.

    On Windows: `<venv>/Scripts/pythonw.exe` (when `windowless=True` and present)
    or `<venv>/Scripts/python.exe`.
    On POSIX (Linux/macOS): `<venv>/bin/python` (fallback `<venv>/bin/python3`).
    """
    if IS_WINDOWS:
        if windowless:
            pyw = venv_dir / "Scripts" / "pythonw.exe"
            if pyw.exists():
                return pyw
        return venv_dir / "Scripts" / "python.exe"
    py = venv_dir / "bin" / "python"
    if py.exists():
        return py
    py3 = venv_dir / "bin" / "python3"
    return py3 if py3.exists() else py


def bin_exe(base_dir: Path, name: str) -> Path:
    """Return path to a bundled tool in `<base_dir>/bin/` (adds `.exe` on Windows)."""
    fname = f"{name}.exe" if IS_WINDOWS and not name.lower().endswith(".exe") else name
    return base_dir / "bin" / fname


def subproc_kwargs(new_session: bool = False) -> dict[str, Any]:
    """Return platform-safe kwargs for `subprocess.Popen` / `asyncio.create_subprocess_exec`.

    Never passes `creationflags` on POSIX (which would raise ValueError/TypeError).
    """
    kw: dict[str, Any] = {}
    if IS_WINDOWS:
        if CREATE_NO_WINDOW:
            kw["creationflags"] = CREATE_NO_WINDOW
    elif new_session:
        kw["start_new_session"] = True
    return kw


def kill_process_tree(pid: int) -> None:
    """Force-terminate a process and all its children on Windows or POSIX."""
    if not pid or pid <= 0:
        return
    if IS_WINDOWS:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                **subproc_kwargs(),
            )
        except Exception:
            pass
    else:
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except Exception:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass
        # Follow up with SIGKILL if still alive
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except Exception:
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass


def open_in_os(target: Path) -> None:
    """Open a file or directory with the default OS application."""
    if IS_WINDOWS:
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif IS_MACOS:
        subprocess.Popen(["open", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        opener = shutil.which("xdg-open")
        if not opener:
            raise RuntimeError("xdg-open is not installed")
        subprocess.Popen([opener, str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reveal_in_os(target: Path) -> None:
    """Reveal a file or open a directory in the OS file manager."""
    if IS_WINDOWS:
        if target.is_file():
            subprocess.Popen(["explorer.exe", f"/select,{target}"])
        else:
            subprocess.Popen(["explorer.exe", str(target)])
    elif IS_MACOS:
        if target.is_file():
            subprocess.Popen(["open", "-R", str(target)])
        else:
            subprocess.Popen(["open", str(target)])
    else:
        # On Linux, try FreeDesktop FileManager1 ShowItems via dbus-send, else open parent folder
        if target.is_file() and shutil.which("dbus-send"):
            try:
                uri = target.resolve().as_uri()
                subprocess.Popen(
                    [
                        "dbus-send",
                        "--session",
                        "--dest=org.freedesktop.FileManager1",
                        "--type=method_call",
                        "/org/freedesktop/FileManager1",
                        "org.freedesktop.FileManager1.ShowItems",
                        f"array:string:{uri}",
                        "string:",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
            except Exception:
                pass
        folder = target.parent if target.is_file() else target
        open_in_os(folder)
