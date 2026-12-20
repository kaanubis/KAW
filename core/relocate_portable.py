"""Portable Relocation Helper for KaAnubis Audio Workbench (KAW).

Updates `home = ...` in `env_core/pyvenv.cfg` and Python 3.12 `engines/*/pyvenv.cfg`
(plus `bin/python*` symlinks on POSIX) to point to `./python` in the current
directory whenever the portable folder is unpacked or moved to a new path/drive.
Never touches optional Python 3.11 AI engines.
"""

from __future__ import annotations

import os
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
LOCAL_PY_DIR = BASE_DIR / "python"
IS_WINDOWS = os.name == "nt"


def _local_python_home() -> Path | None:
    if IS_WINDOWS:
        return LOCAL_PY_DIR if (LOCAL_PY_DIR / "python.exe").exists() else None
    py_bin = LOCAL_PY_DIR / "bin"
    if (py_bin / "python3").exists() or (py_bin / "python").exists():
        return py_bin
    return None


def _relink_posix_python(venv_dir: Path, py_bin_dir: Path) -> bool:
    """Fix absolute symlinks inside `<venv>/bin/python*` on Linux/macOS."""
    target = py_bin_dir / "python3"
    if not target.exists():
        target = py_bin_dir / "python"
    if not target.exists():
        return False
    venv_bin = venv_dir / "bin"
    if not venv_bin.is_dir():
        return False
    changed = False
    for name in ("python", "python3", "python3.12"):
        link_path = venv_bin / name
        if link_path.is_symlink() or link_path.exists():
            try:
                if link_path.is_symlink() and os.readlink(link_path) == str(target):
                    continue
                link_path.unlink()
                link_path.symlink_to(target)
                changed = True
            except OSError:
                pass
    return changed


def patch_pyvenv_cfg(cfg_path: Path, target_home: Path) -> bool:
    if not cfg_path.exists():
        return False
    lines = cfg_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    # Only relocate Python 3.12 venvs (do not corrupt optional Python 3.11 AI engines)
    ver_lines = [l for l in lines if l.strip().lower().startswith(("version", "version_info"))]
    if ver_lines and not any("3.12" in l for l in ver_lines):
        return False

    new_home = f"home = {target_home}"
    changed = False
    out: list[str] = []
    for line in lines:
        if line.strip().lower().startswith("home ="):
            if line.strip() != new_home:
                out.append(new_home)
                changed = True
            else:
                out.append(line)
        else:
            out.append(line)
    if changed:
        cfg_path.write_text("\n".join(out) + "\n", encoding="utf-8")

    if not IS_WINDOWS:
        if _relink_posix_python(cfg_path.parent, target_home):
            changed = True
    return changed


def relocate_all() -> int:
    target_home = _local_python_home()
    if target_home is None:
        return 0
    patched = 0
    if patch_pyvenv_cfg(BASE_DIR / "env_core" / "pyvenv.cfg", target_home):
        patched += 1
    eng_dir = BASE_DIR / "engines"
    if eng_dir.exists():
        for sub in eng_dir.iterdir():
            if sub.is_dir() and patch_pyvenv_cfg(sub / "pyvenv.cfg", target_home):
                patched += 1
    return patched


if __name__ == "__main__":
    relocate_all()
