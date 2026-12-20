"""KaAnubis Audio Workbench (KAW) — VST3 Plugin Manager (Portable & System).

Features:
- Scans portable `./plugins/vst3/` and system `C:/Program Files/Common Files/VST3`
- Isolated parameter inspection via `engines/master_pedalboard_v1` (crash-safe)
- Curated 1-click free open-source Windows VST3 catalog (Dragonfly Reverb, Airwindows, DPF)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import config_manager
import kaw_logger
from platform_utils import IS_LINUX, IS_MACOS, IS_WINDOWS, subproc_kwargs, venv_python

log = kaw_logger.get_logger("vst3")

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
LOCAL_VST3_DIR = BASE_DIR / "plugins" / "vst3"

if IS_WINDOWS:
    SYSTEM_VST3_DIRS = [
        Path(r"C:\Program Files\Common Files\VST3"),
    ]
elif IS_MACOS:
    SYSTEM_VST3_DIRS = [
        Path("/Library/Audio/Plug-Ins/VST3"),
        Path.home() / "Library" / "Audio" / "Plug-Ins" / "VST3",
    ]
else:
    SYSTEM_VST3_DIRS = [
        Path.home() / ".vst3",
        Path("/usr/lib/vst3"),
        Path("/usr/local/lib/vst3"),
        Path("/usr/lib/x86_64-linux-gnu/vst3"),
    ]

MASTER_PYTHON = venv_python(BASE_DIR / "engines" / "master_pedalboard_v1")
MASTER_PYTHONW = venv_python(BASE_DIR / "engines" / "master_pedalboard_v1", windowless=True)

# In-memory cache of inspected parameter schemas keyed by resolved plugin path
_PARAMS_CACHE: dict[str, dict[str, Any]] = {}
# Active native VST3 editor subprocesses keyed by resolved plugin path
_ACTIVE_EDITORS: dict[str, dict[str, Any]] = {}

VST3_CATALOG: list[dict[str, Any]] = [
    {
        "id": "dragonfly_reverb",
        "name": "Dragonfly Reverb 3.2.10",
        "author": "Michael Willis (GPL-3.0)",
        "category": "Reverb (Hall, Room, Plate, Early Reflections)",
        "size_mb": 21.4 if IS_WINDOWS else 24.0,
        "url": (
            "https://github.com/michaelwillis/dragonfly-reverb/releases/download/3.2.10/dragonfly-reverb-3.2.10-win64.zip"
            if IS_WINDOWS
            else "https://github.com/michaelwillis/dragonfly-reverb/releases/download/3.2.10/dragonfly-reverb-3.2.10-linux-x86_64.tar.xz"
        ),
        "expected_files": ["DragonflyHallReverb.vst3", "DragonflyRoomReverb.vst3", "DragonflyPlateReverb.vst3"],
    },
    {
        "id": "airwindows_consolidated",
        "name": "Airwindows Consolidated",
        "author": "Chris Johnson / BaconPaul (MIT)",
        "category": "Mastering / Analog / Tape / EQ / 300+ DSP",
        "size_mb": 13.4,
        "url": (
            "https://github.com/baconpaul/airwin2rack/releases/download/DAWPlugin/AirwindowsConsolidated-2026-12-13-c20efdd-Windows.zip"
            if IS_WINDOWS
            else "https://github.com/baconpaul/airwin2rack/releases/download/DAWPlugin/AirwindowsConsolidated-2026-12-13-c20efdd-Linux.zip"
        ),
        "expected_files": ["Airwindows Consolidated.vst3"],
    },
    {
        "id": "dpf_plugins",
        "name": "DISTRHO DPF Plugins v1.7",
        "author": "DISTRHO (ISC / GPL)",
        "category": "3-Band EQ, MVerb, PingPongPan, Modulators",
        "size_mb": 71.1 if IS_WINDOWS else 48.0,
        "url": (
            "https://github.com/DISTRHO/DPF-Plugins/releases/download/v1.7/DPF-Plugins-v1.7-win64.zip"
            if IS_WINDOWS
            else "https://github.com/DISTRHO/DPF-Plugins/releases/download/v1.7/DPF-Plugins-v1.7-linux-x86_64.tar.xz"
        ),
        "expected_files": ["3BandEQ.vst3", "MVerb.vst3"],
    },
]

SKIP_PARAM_KEYS = {"buffer_size_frames", "sample_rate_frames"}


def validate_vst3_path(plugin_path: str) -> Path:
    """Strictly validate that a VST3 path resides inside allowed local/system VST3 roots (prevents RCE / UNC)."""
    raw = str(plugin_path or "").strip()
    if not raw or raw.startswith("\\\\") or raw.startswith("//"):
        raise ValueError("UNC or empty VST3 paths are forbidden")
    p = Path(raw).resolve()
    if p.suffix.lower() != ".vst3" or not p.exists():
        raise FileNotFoundError(f"Valid .vst3 plugin not found: {raw}")
    allowed_roots = [LOCAL_VST3_DIR.resolve(), *[d.resolve() for d in SYSTEM_VST3_DIRS if d.exists()]]
    if not any(r in p.parents for r in allowed_roots):
        raise ValueError("VST3 plugin path is outside allowed KAW/System VST3 directories")
    return p


def _plugin_id(path: Path) -> str:
    return hashlib.sha1(str(path.resolve()).lower().encode("utf-8")).hexdigest()[:12]


def _collect_vst3_entries(root: Path, source: str) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    found: list[dict[str, Any]] = []
    seen_resolved: set[str] = set()

    def _walk(cur: Path, depth: int = 0) -> None:
        if depth > 3:
            return
        try:
            items = sorted(cur.iterdir(), key=lambda x: x.name.lower())
        except OSError:
            return
        for item in items:
            if item.name.lower().endswith(".vst3"):
                res = str(item.resolve())
                if res.lower() in seen_resolved:
                    continue
                seen_resolved.add(res.lower())
                rel = None
                try:
                    rel = str(item.resolve().relative_to(BASE_DIR)).replace("\\", "/")
                except ValueError:
                    rel = None
                found.append(
                    {
                        "id": _plugin_id(item),
                        "name": item.stem,
                        "path": res,
                        "rel_path": rel,
                        "source": source,
                        "removable": source == "kaw",
                    }
                )
                # Do NOT descend into .vst3 bundle directories (avoids inner Contents/x86_64-win/*.vst3)
                continue
            if item.is_dir():
                _walk(item, depth + 1)

    _walk(root)
    return found


def scan_vst3_plugins() -> dict[str, Any]:
    LOCAL_VST3_DIR.mkdir(parents=True, exist_ok=True)
    cfg = config_manager.load_config()
    disabled_ids = set((cfg.get("plugins") or {}).get("disabled_vst3", []))

    plugins = _collect_vst3_entries(LOCAL_VST3_DIR, "kaw")
    for sys_dir in SYSTEM_VST3_DIRS:
        plugins.extend(_collect_vst3_entries(sys_dir, "system"))

    for p in plugins:
        p["enabled"] = p["id"] not in disabled_ids

    local_names = {p["name"].lower() + ".vst3" for p in plugins if p["source"] == "kaw"}
    catalog_view = []
    for item in VST3_CATALOG:
        is_installed = any(ef.lower() in local_names for ef in item["expected_files"])
        catalog_view.append({**item, "installed": is_installed})

    return {
        "local_dir": str(LOCAL_VST3_DIR.resolve()),
        "plugins": plugins,
        "catalog": catalog_view,
    }


def set_vst3_enabled(plugin_id: str, enabled: bool) -> dict[str, Any]:
    cfg = config_manager.load_config()
    plug_cfg = cfg.setdefault("plugins", {})
    disabled = set(plug_cfg.get("disabled_vst3", []))
    if enabled:
        disabled.discard(plugin_id)
    else:
        disabled.add(plugin_id)
    plug_cfg["disabled_vst3"] = sorted(disabled)
    config_manager.save_config(cfg)
    return {"id": plugin_id, "enabled": enabled}


def uninstall_local_vst3(plugin_id: str) -> bool:
    data = scan_vst3_plugins()
    target = next((p for p in data["plugins"] if p["id"] == plugin_id and p["source"] == "kaw"), None)
    if not target:
        return False
    p = Path(target["path"])
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    elif p.exists():
        p.unlink(missing_ok=True)
    _PARAMS_CACHE.pop(target["path"], None)
    return True


def _download_and_extract_sync(url: str) -> list[str]:
    LOCAL_VST3_DIR.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    low_url = url.lower().split("?", 1)[0]
    with tempfile.TemporaryDirectory(prefix="kaw_vst3_") as tmp:
        tmp_path = Path(tmp)
        if low_url.endswith(".tar.gz") or low_url.endswith(".tgz"):
            pkg_path = tmp_path / "pkg.tar.gz"
        elif low_url.endswith(".tar.xz"):
            pkg_path = tmp_path / "pkg.tar.xz"
        elif low_url.endswith(".tar.bz2"):
            pkg_path = tmp_path / "pkg.tar.bz2"
        else:
            pkg_path = tmp_path / "pkg.zip"

        req = urllib.request.Request(url, headers={"User-Agent": "KAW-Plugin-Installer/0.1"})
        with urllib.request.urlopen(req, timeout=120) as resp, pkg_path.open("wb") as out:
            shutil.copyfileobj(resp, out)

        ext_dir = tmp_path / "extracted"
        ext_dir.mkdir(parents=True, exist_ok=True)
        if pkg_path.name.endswith(".zip"):
            with zipfile.ZipFile(pkg_path, "r") as zf:
                zf.extractall(ext_dir)
        else:
            with tarfile.open(pkg_path, "r:*") as tf:
                try:
                    tf.extractall(ext_dir, filter="data")
                except TypeError:
                    tf.extractall(ext_dir)

        # Walk top-down and copy outermost .vst3 bundles/files (never inner x86_64-win DLLs separately)
        def _extract_vst3(cur: Path) -> None:
            for item in sorted(cur.iterdir(), key=lambda x: x.name.lower()):
                if item.name.lower().endswith(".vst3"):
                    dest = LOCAL_VST3_DIR / item.name
                    if dest.exists():
                        if dest.is_dir():
                            shutil.rmtree(dest, ignore_errors=True)
                        else:
                            dest.unlink(missing_ok=True)
                    if item.is_dir():
                        shutil.copytree(item, dest)
                    else:
                        shutil.copy2(item, dest)
                    installed.append(item.name)
                    continue
                if item.is_dir():
                    _extract_vst3(item)

        _extract_vst3(ext_dir)
    return installed


async def install_catalog_vst3(catalog_id: str) -> dict[str, Any]:
    entry = next((c for c in VST3_CATALOG if c["id"] == catalog_id), None)
    if not entry:
        raise ValueError(f"Unknown VST3 catalog id: {catalog_id}")
    url = entry["url"]
    if catalog_id == "airwindows_consolidated":
        # Resolve latest OS x64 archive from DAWPlugin tag so rolling builds never 404
        try:
            def _resolve_aw() -> str:
                req = urllib.request.Request(
                    "https://api.github.com/repos/baconpaul/airwin2rack/releases/tags/DAWPlugin",
                    headers={"User-Agent": "KAW-Plugin-Installer/0.1"},
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    rel = json.loads(resp.read().decode("utf-8"))
                for a in rel.get("assets", []):
                    nm = a.get("name", "")
                    low = nm.lower()
                    if IS_WINDOWS:
                        if nm.endswith("-Windows.zip") and "arm64" not in low and "windows7" not in low:
                            return a["browser_download_url"]
                    elif IS_LINUX:
                        if ("linux" in low) and (low.endswith(".zip") or low.endswith(".tar.gz")) and "arm" not in low and "aarch64" not in low:
                            return a["browser_download_url"]
                    elif IS_MACOS:
                        if "macos" in low and low.endswith(".dmg"):
                            return a["browser_download_url"]
                return url
            url = await asyncio.to_thread(_resolve_aw)
        except Exception:
            pass
    installed = await asyncio.to_thread(_download_and_extract_sync, url)
    return {"catalog_id": catalog_id, "name": entry["name"], "installed_files": installed}


async def inspect_vst3_parameters(plugin_path: str) -> dict[str, Any]:
    res_path = str(validate_vst3_path(plugin_path))
    if res_path in _PARAMS_CACHE:
        return _PARAMS_CACHE[res_path]
    if not MASTER_PYTHON.exists():
        raise RuntimeError("master_pedalboard_v1 engine is not installed")

    code = r"""
import json, sys, pedalboard
p = sys.argv[1]
pl = pedalboard.load_plugin(p)
params = []
for k, param in pl.parameters.items():
    if k in ("buffer_size_frames", "sample_rate_frames"):
        continue
    val = getattr(pl, k, None)
    try:
        raw = float(param.raw_value)
    except Exception:
        raw = 0.0
    min_v = getattr(param, "min_value", None)
    max_v = getattr(param, "max_value", None)
    step = getattr(param, "step_size", None)
    valid = list(getattr(param, "valid_values", []) or [])
    if len(valid) > 40:
        valid = valid[:40]
    p_type = "choice" if valid else ("bool" if isinstance(val, bool) else "float")
    if p_type == "float":
        try:
            fval = float(val) if val is not None else raw
            fmin = float(min_v) if min_v is not None else 0.0
            fmax = float(max_v) if max_v is not None else 1.0
        except Exception:
            fval, fmin, fmax = raw, 0.0, 1.0
        params.append({
            "key": k,
            "label": getattr(param, "name", k) or k,
            "type": "float",
            "value": round(fval, 4),
            "min": round(fmin, 4),
            "max": round(fmax, 4),
            "step": round(float(step), 4) if step and float(step) > 0 else round((fmax - fmin) / 100.0, 4) or 0.01,
        })
    elif p_type == "bool":
        params.append({
            "key": k,
            "label": getattr(param, "name", k) or k,
            "type": "bool",
            "value": bool(val),
        })
    else:
        params.append({
            "key": k,
            "label": getattr(param, "name", k) or k,
            "type": "choice",
            "value": str(val),
            "choices": [str(v) for v in valid],
        })
print(json.dumps({"name": pl.name, "path": p, "parameters": params[:24]}, ensure_ascii=False))
"""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    proc = await asyncio.create_subprocess_exec(
        str(MASTER_PYTHON),
        "-c",
        code,
        res_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        **subproc_kwargs(),
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=20.0)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except Exception:
            pass
        raise RuntimeError("VST3 parameter inspection timed out (20s)")
    if proc.returncode != 0:
        err = stderr.decode("utf-8", errors="replace").strip()[-400:]
        raise RuntimeError(f"VST3 inspection failed: {err}")
    # Take the last JSON line in case VST3 printed benign stdout/stderr warnings
    lines = [ln.strip() for ln in stdout.decode("utf-8", errors="replace").splitlines() if ln.strip().startswith("{")]
    if not lines:
        raise RuntimeError("VST3 returned no parameter metadata")
    schema = json.loads(lines[-1])
    _PARAMS_CACHE[res_path] = schema
    return schema


async def close_vst3_editor(plugin_path: str) -> bool:
    res_path = str(Path(plugin_path).resolve())
    entry = _ACTIVE_EDITORS.get(res_path)
    if not entry:
        return False
    log.info("Requesting graceful close of VST3 editor: %s", res_path)
    close_flag: Path = entry["close_flag"]
    try:
        close_flag.write_text("close", encoding="utf-8")
    except Exception:
        pass
    proc = entry.get("proc")
    if proc and proc.returncode is None:
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.5)
        except asyncio.TimeoutError:
            log.warning("VST3 editor did not exit in 2.5s, terminating: %s", res_path)
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=1.5)
            except asyncio.TimeoutError:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
            except Exception:
                pass
    return True


async def close_all_editors() -> None:
    for path in list(_ACTIVE_EDITORS.keys()):
        try:
            await close_vst3_editor(path)
        except Exception:
            pass


async def open_vst3_editor(
    plugin_path: str,
    params: dict[str, Any] | None = None,
    raw_state_b64: str | None = None,
) -> dict[str, Any]:
    """Open native Windows VST3 GUI in an isolated subprocess, positioned cleanly on primary monitor,
    supporting graceful close via both native X and KAW close button, and returning updated raw_state + params."""
    res_path = str(validate_vst3_path(plugin_path))
    if not MASTER_PYTHON.exists():
        raise RuntimeError("master_pedalboard_v1 engine is not installed")

    # If a previous instance for this plugin is still alive, close it cleanly first so reopen always works
    if res_path in _ACTIVE_EDITORS:
        await close_vst3_editor(res_path)

    log.info("Opening VST3 native editor: %s", res_path)

    code = r"""
import base64, ctypes, json, os, sys, threading, time, pedalboard
from pathlib import Path

in_file = Path(sys.argv[1])
out_file = Path(sys.argv[2])
close_flag = Path(sys.argv[3])
req = json.loads(in_file.read_text(encoding="utf-8"))

pl = pedalboard.load_plugin(req["path"])
restored_raw = False
if req.get("raw_state_b64"):
    try:
        pl.raw_state = base64.b64decode(req["raw_state_b64"])
        restored_raw = True
    except Exception:
        pass
if not restored_raw:
    for k, v in (req.get("params") or {}).items():
        if k in pl.parameters:
            try:
                setattr(pl, k, v)
            except Exception:
                pass

close_ev = threading.Event()

# 1. Watch close_flag file so KAW's [CLOSE UI] button can gracefully close show_editor()
def _watch_close():
    while not close_ev.is_set():
        if close_flag.exists():
            close_ev.set()
            break
        time.sleep(0.1)

# 2. Reposition VST3 native window neatly onto primary monitor at (140, 90) so titlebar & X are always visible
def _reposition_window():
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    pid = os.getpid()
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    moved = set()

    for _ in range(35):
        if close_ev.is_set():
            break
        found = []
        def _cb(hwnd, lparam):
            if user32.IsWindowVisible(hwnd):
                wpid = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value == pid and hwnd not in moved:
                    found.append(hwnd)
            return True
        user32.EnumWindows(EnumWindowsProc(_cb), 0)
        for hwnd in found:
            # SWP_NOSIZE (0x0001) | SWP_NOZORDER (0x0004) | SWP_SHOWWINDOW (0x0040)
            user32.SetWindowPos(hwnd, 0, 140, 90, 0, 0, 0x0001 | 0x0004 | 0x0040)
            user32.SetForegroundWindow(hwnd)
            moved.add(hwnd)
        if moved:
            break
        time.sleep(0.12)

threading.Thread(target=_watch_close, daemon=True).start()
threading.Thread(target=_reposition_window, daemon=True).start()

pl.show_editor(close_ev)
close_ev.set()

new_state_b64 = ""
try:
    rs = pl.raw_state
    if rs:
        new_state_b64 = base64.b64encode(rs).decode("ascii")
except Exception:
    pass

updated_params = {}
for k, param in pl.parameters.items():
    if k in ("buffer_size_frames", "sample_rate_frames"):
        continue
    val = getattr(pl, k, None)
    if isinstance(val, (bool, int, float, str)):
        updated_params[k] = round(val, 4) if isinstance(val, float) else val
    elif val is not None:
        updated_params[k] = str(val)

out_file.write_text(
    json.dumps(
        {"name": pl.name, "raw_state_b64": new_state_b64, "params": updated_params},
        ensure_ascii=False,
    ),
    encoding="utf-8",
)
"""
    with tempfile.TemporaryDirectory(prefix="kaw_vst_ui_") as tmp:
        in_file = Path(tmp) / "in.json"
        out_file = Path(tmp) / "out.json"
        close_flag = Path(tmp) / "close.flag"
        in_file.write_text(
            json.dumps(
                {"path": res_path, "params": params or {}, "raw_state_b64": raw_state_b64 or ""},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        py_bin = MASTER_PYTHONW if MASTER_PYTHONW.exists() else MASTER_PYTHON
        proc = await asyncio.create_subprocess_exec(
            str(py_bin),
            "-c",
            code,
            str(in_file),
            str(out_file),
            str(close_flag),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            **subproc_kwargs(),
        )
        _ACTIVE_EDITORS[res_path] = {"proc": proc, "close_flag": close_flag}
        try:
            _, stderr = await proc.communicate()
        finally:
            if _ACTIVE_EDITORS.get(res_path, {}).get("proc") is proc:
                _ACTIVE_EDITORS.pop(res_path, None)

        if out_file.exists():
            log.info("VST3 editor closed cleanly with saved state: %s", res_path)
            return json.loads(out_file.read_text(encoding="utf-8"))
        # If user force-closed the window externally, return benign cancelled state so reopening still works!
        err = stderr.decode("utf-8", errors="replace").strip()[-400:]
        log.warning("VST3 editor exited without state file (rc=%s): %s | %s", proc.returncode, res_path, err)
        return {"name": Path(res_path).stem, "raw_state_b64": raw_state_b64 or "", "params": params or {}, "closed_externally": True}

