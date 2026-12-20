"""Portable Relocation Helper for KaAnubis Audio Workbench (KAW).

Updates `home = ...` in `env_core/pyvenv.cfg` and Python 3.12 `engines/*/pyvenv.cfg`
to point to `./python` in the current directory whenever the portable folder
is unpacked or moved to a new path/drive on Windows. Never touches Python 3.11 engines.
"""

from __future__ import annotations

from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent
LOCAL_PY_DIR = BASE_DIR / "python"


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
    return changed


def relocate_all() -> int:
    if not (LOCAL_PY_DIR / "python.exe").exists():
        return 0
    patched = 0
    if patch_pyvenv_cfg(BASE_DIR / "env_core" / "pyvenv.cfg", LOCAL_PY_DIR):
        patched += 1
    eng_dir = BASE_DIR / "engines"
    if eng_dir.exists():
        for sub in eng_dir.iterdir():
            if sub.is_dir() and patch_pyvenv_cfg(sub / "pyvenv.cfg", LOCAL_PY_DIR):
                patched += 1
    return patched


if __name__ == "__main__":
    relocate_all()
