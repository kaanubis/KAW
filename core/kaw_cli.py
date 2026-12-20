"""KaAnubis Audio Workbench (KAW) — Command-Line & Batch Processing Interface.

Features:
- Process single files, directories, or batch lists (`--batch-file` / `batch`)
- Use named presets (`--preset streaming_14` or `./presets/my.json`) or manual DSP flags
- Strict KAW-directory scope check:
    * Paths INSIDE KAW directories (`BASE_DIR`, `import_dir`, `export_dir`, `media_pool`, `renders`)
      are registered/updated in `catalog.db`.
    * Paths OUTSIDE KAW directories are processed purely on disk WITHOUT touching `catalog.db`.
- Automatic report generation (`.md` by default, plus `.json` / `.html`)
- Query existing DB assets & reports strictly by short SHA-256 hash (`report <hash>`, `info <hash>`)
- Resilient execution: any error logs `[ERROR] [module=<name>] <message>` and continues to the next item/line.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CORE_DIR = Path(__file__).resolve().parent
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

import config_manager
import presets_manager
import report_generator
from platform_utils import subproc_kwargs, venv_python

BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
BIN_DIR = BASE_DIR / "bin"
WORKERS_DIR = CORE_DIR / "workers"
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".aiff", ".opus"}

if BIN_DIR.exists():
    os.environ["PATH"] = str(BIN_DIR) + os.pathsep + os.environ.get("PATH", "")


class ModuleError(Exception):
    """Structured error carrying the failing module name."""

    def __init__(self, module: str, message: str) -> None:
        super().__init__(message)
        self.module = module
        self.message = message


def _kaw_managed_roots() -> list[Path]:
    cfg = config_manager.load_config()
    paths = cfg.get("paths") or {}
    roots = [
        BASE_DIR.resolve(),
        (BASE_DIR / "media_pool").resolve(),
        (BASE_DIR / "renders").resolve(),
        config_manager.resolve_dir(paths.get("import_dir", "./media_pool"), "./media_pool"),
        config_manager.resolve_dir(paths.get("export_dir", "./renders"), "./renders"),
    ]
    return roots


def is_inside_kaw_dirs(target: Path) -> bool:
    """Return True if `target` resides inside KAW's program or configured media/export directories."""
    res = target.resolve()
    for root in _kaw_managed_roots():
        if res == root or root in res.parents:
            return True
    return False


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _probe_audio(path: Path) -> dict[str, Any]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {}
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            **subproc_kwargs(),
        )
        if proc.returncode != 0:
            return {}
        data = json.loads(proc.stdout or "{}")
        st = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
        fmt = data.get("format") or {}
        return {
            "duration_sec": float(fmt.get("duration") or st.get("duration") or 0.0),
            "sample_rate": int(st.get("sample_rate") or 0),
            "channels": int(st.get("channels") or 0),
            "codec": st.get("codec_name", path.suffix.lstrip(".")),
        }
    except Exception:
        return {}


def _run_worker(engine_id: str, script_name: str, input_path: Path, out_dir: Path, params: dict[str, Any]) -> dict[str, Any]:
    vpy = venv_python(BASE_DIR / "engines" / engine_id)
    if not vpy.exists():
        raise ModuleError(engine_id, f"Engine '{engine_id}' is not installed (expected {vpy})")
    script = WORKERS_DIR / script_name
    if not script.exists():
        raise ModuleError(script_name, f"Worker script not found: {script}")

    out_dir.mkdir(parents=True, exist_ok=True)
    params_file = out_dir / "_params.json"
    params_file.write_text(json.dumps(params, indent=2, ensure_ascii=False), encoding="utf-8")

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if BIN_DIR.exists():
        env["PATH"] = str(BIN_DIR) + os.pathsep + env.get("PATH", "")

    proc = subprocess.run(
        [str(vpy), str(script), "--input", str(input_path), "--output-dir", str(out_dir), "--params", str(params_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        **subproc_kwargs(),
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()[-500:]
        raise ModuleError(script_name.replace(".py", ""), err)

    res_file = out_dir / "result.json"
    if not res_file.exists():
        raise ModuleError(script_name.replace(".py", ""), "Worker finished without result.json")
    return json.loads(res_file.read_text(encoding="utf-8"))


def _export_audio(src_wav: Path, dest_path: Path, fmt: str) -> None:
    if fmt == "wav24" and src_wav.suffix.lower() == ".wav":
        shutil.copy2(src_wav, dest_path)
        return
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ModuleError("ffmpeg", "ffmpeg is required to transcode exported audio")
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(src_wav)]
    if fmt == "wav16":
        cmd += ["-ar", "44100", "-af", "aresample=dither_method=triangular", "-c:a", "pcm_s16le"]
    elif fmt == "flac":
        cmd += ["-c:a", "flac", "-compression_level", "5"]
    elif fmt == "mp3_320":
        cmd += ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"]
    else:
        cmd += ["-c:a", "pcm_s24le"]
    cmd.append(str(dest_path))
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **subproc_kwargs())
    if proc.returncode != 0 or not dest_path.exists():
        raise ModuleError("ffmpeg", (proc.stderr or "ffmpeg transcode failed").strip()[-300:])


def _write_report_file(
    out_path: Path,
    fmt: str,
    asset: dict[str, Any],
    xray: dict[str, Any] | None,
    spec_png: Path | None = None,
    lineage: list[dict[str, Any]] | None = None,
) -> Path:
    fmt_l = fmt.lower()
    if fmt_l == "json":
        content = report_generator.build_json_report(asset, xray, None, None, lineage=lineage)
    elif fmt_l == "html":
        content = report_generator.build_html_report(asset, xray, None, None, spec_png, lineage=lineage)
    else:
        content = report_generator.build_markdown_report(asset, xray, None, None, lineage=lineage)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    return out_path


def _resolve_asset_by_short_hash(short_hash: str) -> dict[str, Any]:
    prefix = (short_hash or "").strip().lower()
    if len(prefix) < 4 or not all(c in "0123456789abcdef" for c in prefix):
        raise ModuleError("database", f"Short hash must be at least 4 hex characters (got '{short_hash}')")
    db_path = BASE_DIR / "catalog.db"
    if not db_path.exists():
        raise ModuleError("database", f"Database not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM assets WHERE sha256 LIKE ?", (f"{prefix}%",)).fetchall()
    finally:
        conn.close()

    if not rows:
        raise ModuleError("database", f"No asset found matching short hash '{prefix}'")
    if len(rows) > 1:
        candidates = ", ".join(r["sha256"][:10] for r in rows[:5])
        raise ModuleError("database", f"Ambiguous short hash '{prefix}' matches multiple assets: {candidates}")
    d = dict(rows[0])
    try:
        d["metadata"] = json.loads(d.get("metadata_json") or "{}")
    except json.JSONDecodeError:
        d["metadata"] = {}
    return d


async def _register_in_db(
    file_path: Path,
    sha256: str,
    display_name: str,
    parent_sha: str | None = None,
    recipe_meta: dict[str, Any] | None = None,
    xray_result: dict[str, Any] | None = None,
    xray_dir: Path | None = None,
) -> dict[str, Any]:
    import database
    await database.init_db()
    probe = _probe_audio(file_path)
    try:
        rel_path = str(file_path.resolve().relative_to(BASE_DIR.resolve())).replace("\\", "/")
    except ValueError:
        rel_path = str(file_path.resolve())
    meta: dict[str, Any] = {
        "original_filename": file_path.name,
        "size_bytes": file_path.stat().st_size,
        "codec": probe.get("codec", file_path.suffix.lstrip(".")),
        "source": "cli",
    }
    if recipe_meta:
        meta.update(recipe_meta)

    asset = await database.upsert_asset(
        sha256=sha256,
        display_name=display_name,
        file_path=rel_path,
        duration_sec=float(probe.get("duration_sec") or 0.0),
        sample_rate=int(probe.get("sample_rate") or 0),
        channels=int(probe.get("channels") or 0),
        parent_sha256=parent_sha,
        metadata=meta,
        project_group=display_name if not parent_sha else None,
    )
    if xray_result and xray_dir is not None:
        try:
            art_rel = str(xray_dir.resolve().relative_to(BASE_DIR.resolve())).replace("\\", "/")
        except ValueError:
            art_rel = str(xray_dir.resolve())
        await database.save_analysis(
            asset_sha256=sha256,
            task_type="xray",
            engine_id="xray_librosa_010",
            params_hash="cli_default",
            artifact_path=art_rel,
            summary=xray_result.get("summary") or {},
        )
    return asset


def _collect_input_files(raw_inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for item in raw_inputs:
        p = Path(item)
        if not p.exists():
            print(f"[ERROR] [module=kaw_cli.input] Path does not exist: {item}", file=sys.stderr)
            continue
        if p.is_file():
            if p.suffix.lower() in AUDIO_EXTS:
                files.append(p)
            else:
                print(f"[ERROR] [module=kaw_cli.input] Unsupported audio extension: {p.name}", file=sys.stderr)
        elif p.is_dir():
            for sub in sorted(p.rglob("*")):
                if sub.is_file() and sub.suffix.lower() in AUDIO_EXTS:
                    files.append(sub)
    return files


def _build_recipe_from_args(args: argparse.Namespace) -> tuple[str, dict[str, Any]]:
    if getattr(args, "preset", None):
        try:
            label, recipe = presets_manager.resolve_preset_spec(args.preset)
            recipe = json.loads(json.dumps(recipe))
        except Exception as exc:
            raise ModuleError("presets_manager", str(exc)) from exc
    else:
        label = "CLI Custom"
        recipe = json.loads(json.dumps(presets_manager.BUILTIN_PRESETS["streaming_14"]["recipe"]))

    if getattr(args, "lufs", None) is not None:
        recipe.setdefault("limiter", {})["target_lufs"] = float(args.lufs)
    if getattr(args, "tp", None) is not None:
        recipe.setdefault("limiter", {})["ceiling_dbtp"] = float(args.tp)
    if getattr(args, "hpf", None) is not None:
        recipe.setdefault("eq", {})["hpf_hz"] = float(args.hpf)
    if getattr(args, "width", None) is not None:
        recipe.setdefault("ms", {})["stereo_width"] = float(args.width)
    if getattr(args, "drive", None) is not None:
        recipe.setdefault("glue", {})["sat_drive"] = float(args.drive)
    if getattr(args, "bit_depth", None) is not None:
        recipe["bit_depth"] = int(args.bit_depth)
    if getattr(args, "vst3", None):
        chain = recipe.setdefault("vst3_chain", [])
        for vp in args.vst3:
            chain.append({"path": vp, "enabled": True, "params": {}})
    return label, recipe


def _process_single_xray(inp: Path, out_dir: Path | None, report_fmt: str) -> None:
    inside = is_inside_kaw_dirs(inp) or (out_dir is not None and is_inside_kaw_dirs(out_dir))
    sha = _sha256_file(inp)
    probe = _probe_audio(inp)
    target_out = out_dir if out_dir else inp.parent

    if inside:
        xray_dir = BASE_DIR / ".cache" / sha / "xray_xray_librosa_010"
    else:
        xray_dir = Path(tempfile.mkdtemp(prefix="kaw_cli_xray_"))

    try:
        res = _run_worker("xray_librosa_010", "w_xray.py", inp, xray_dir, {})
        summary = res.get("summary") or {}
        asset_stub = {
            "sha256": sha,
            "display_name": inp.stem,
            "file_path": str(inp.resolve()),
            "duration_sec": probe.get("duration_sec") or summary.get("duration_sec") or 0.0,
            "sample_rate": probe.get("sample_rate") or summary.get("sample_rate") or 0,
            "channels": probe.get("channels") or summary.get("channels") or 0,
            "metadata": {"original_filename": inp.name, "codec": probe.get("codec", ""), "source": "cli"},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if inside:
            asset_stub = asyncio.run(
                _register_in_db(inp, sha, inp.stem, xray_result=res, xray_dir=xray_dir)
            )
        rep_path = target_out / f"{inp.stem}.xray.{report_fmt}"
        _write_report_file(rep_path, report_fmt, asset_stub, {"summary": summary}, xray_dir / "spectrogram.png")
        db_flag = "DB+Disk" if inside else "Disk-Only (outside KAW dirs)"
        print(
            f"[OK] X-Ray '{inp.name}' [{db_flag}] -> {summary.get('integrated_lufs', '--')} LUFS | "
            f"{summary.get('true_peak_dbtp', '--')} dBTP | Report: {rep_path}"
        )
    finally:
        if not inside:
            shutil.rmtree(xray_dir, ignore_errors=True)


def _process_single_master(
    inp: Path,
    out_dir: Path | None,
    label: str,
    recipe: dict[str, Any],
    fmt: str,
    report_fmt: str | None,
) -> None:
    ext_map = {"wav24": ".wav", "wav16": ".wav", "flac": ".flac", "mp3_320": ".mp3"}
    out_ext = ext_map.get(fmt, ".wav")
    target_dir = out_dir if out_dir else inp.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    dest_audio = target_dir / f"{inp.stem} [{label}]{out_ext}"

    inside_in = is_inside_kaw_dirs(inp)
    inside_out = is_inside_kaw_dirs(dest_audio)
    save_to_db = inside_in or inside_out

    tmp_dir = Path(tempfile.mkdtemp(prefix="kaw_cli_master_"))
    try:
        m_res = _run_worker("master_pedalboard_v1", "w_master.py", inp, tmp_dir, recipe)
        m_sum = m_res.get("summary") or {}
        out_wav = Path(m_sum.get("output_wav") or (tmp_dir / "master_out.wav"))
        _export_audio(out_wav, dest_audio, fmt)

        out_sha = _sha256_file(dest_audio)
        in_sha = _sha256_file(inp) if inside_in else None

        xray_dir = (BASE_DIR / ".cache" / out_sha / "xray_xray_librosa_010") if save_to_db else (tmp_dir / "xray")
        x_res = _run_worker("xray_librosa_010", "w_xray.py", dest_audio, xray_dir, {})
        x_sum = x_res.get("summary") or {}

        asset_stub = {
            "sha256": out_sha,
            "display_name": dest_audio.stem,
            "file_path": str(dest_audio.resolve()),
            "duration_sec": x_sum.get("duration_sec") or 0.0,
            "sample_rate": x_sum.get("sample_rate") or 0,
            "channels": x_sum.get("channels") or 0,
            "metadata": {
                "original_filename": dest_audio.name,
                "source": "cli",
                "preset": label,
                "recipe": recipe,
                "master_summary": m_sum,
            },
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if save_to_db:
            if inside_in and in_sha:
                asyncio.run(_register_in_db(inp, in_sha, inp.stem))
            asset_stub = asyncio.run(
                _register_in_db(
                    dest_audio,
                    out_sha,
                    dest_audio.stem,
                    parent_sha=in_sha,
                    recipe_meta={"preset": label, "recipe": recipe, "master_summary": m_sum},
                    xray_result=x_res,
                    xray_dir=xray_dir,
                )
            )

        rep_msg = ""
        if report_fmt:
            rep_path = target_dir / f"{dest_audio.stem}.report.{report_fmt}"
            _write_report_file(rep_path, report_fmt, asset_stub, {"summary": x_sum}, xray_dir / "spectrogram.png")
            rep_msg = f" | Report: {rep_path}"

        db_flag = "DB+Disk" if save_to_db else "Disk-Only (outside KAW dirs)"
        print(
            f"[OK] Master '{inp.name}' [{db_flag}] -> {dest_audio} "
            f"({m_sum.get('output_lufs', '--')} LUFS, {m_sum.get('output_true_peak_dbtp', '--')} dBTP){rep_msg}"
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _cmd_report(args: argparse.Namespace) -> int:
    try:
        import database
        asset = _resolve_asset_by_short_hash(args.short_hash)
        sha = asset["sha256"]
        analyses = asyncio.run(database.list_analyses_for_asset(sha))
        xray = next((a for a in analyses if a.get("task_type") == "xray"), None)
        stems = next((a for a in analyses if a.get("task_type") == "stems"), None)
        midi = next((a for a in analyses if a.get("task_type") == "midi"), None)
        spec_png = None
        if xray and xray.get("artifact_path"):
            cand = BASE_DIR / xray["artifact_path"] / "spectrogram.png"
            if cand.exists():
                spec_png = cand

        fmt = args.format
        if args.out:
            out_p = Path(args.out)
            if out_p.is_dir() or str(args.out).endswith(("/", "\\")):
                out_p = out_p / f"{asset['display_name']}_{sha[:8]}.{fmt}"
        else:
            out_p = BASE_DIR / "renders" / f"{asset['display_name']}_{sha[:8]}.{fmt}"

        _write_report_file(out_p, fmt, asset, xray, spec_png)
        print(f"[OK] Report for {sha[:8]} ({asset['display_name']}) -> {out_p}")
        return 0
    except ModuleError as exc:
        print(f"[ERROR] [module={exc.module}] {exc.message}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[ERROR] [module=kaw_cli.report] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


def _cmd_info(args: argparse.Namespace) -> int:
    try:
        import database
        asset = _resolve_asset_by_short_hash(args.short_hash)
        sha = asset["sha256"]
        analyses = asyncio.run(database.list_analyses_for_asset(sha))
        xray = next((a for a in analyses if a.get("task_type") == "xray"), None)
        out = {
            "short_hash": sha[:8],
            "sha256": sha,
            "display_name": asset["display_name"],
            "file_path": asset["file_path"],
            "duration_sec": asset.get("duration_sec"),
            "sample_rate": asset.get("sample_rate"),
            "xray_summary": (xray or {}).get("summary"),
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except ModuleError as exc:
        print(f"[ERROR] [module={exc.module}] {exc.message}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[ERROR] [module=kaw_cli.info] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


USAGE = """USAGE EXAMPLES (Windows: kaw-cli.bat | Linux: ./kaw-cli.sh):

  1) List built-in and saved ./presets/*.json mastering presets:
       kaw-cli presets list

  2) Analyze a file or folder (X-Ray) and generate .md report (default):
       kaw-cli xray "D:/Music/album/" --out "D:/Music/reports/" --report-format md

  3) Batch master using a named preset (or custom ./presets/my.json):
       kaw-cli master "./media_pool/track.wav" --preset streaming_14 --format mp3_320

  4) Master with manual DSP parameters + VST3 plugin (outside KAW dirs = Disk-Only, no DB writes):
       kaw-cli master "D:/Raw/demo.wav" --lufs -13.5 --tp -1.0 --hpf 28 --width 1.08 --drive 0.20 --vst3 "./plugins/vst3/DragonflyHallReverb.vst3" --format flac --report-format html

  5) Export report or inspect metadata for an existing DB track by short SHA-256 hash:
       kaw-cli report 644e63ed --format html --out "./renders/"
       kaw-cli info 644e63ed

  6) Run a batch command script (on error: logs [ERROR] [module=...] and continues to next line):
       kaw-cli batch "./my_batch_jobs.txt"

NOTES:
  - Paths INSIDE KAW directories (BASE_DIR, media_pool, renders, import_dir, export_dir) update catalog.db.
  - Paths OUTSIDE KAW directories run purely on disk without modifying catalog.db.
  - Default report format is Markdown (.md); use --report-format json|html or --no-report.
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="kaw-cli",
        description="KaAnubis Audio Workbench (KAW) CLI & Batch Processor",
        epilog=USAGE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="command", required=True)

    # usage
    sub.add_parser("usage", help="Show built-in USAGE examples and directory/DB rules")

    # presets
    sp_pr = sub.add_parser("presets", help="List available built-in and saved ./presets/*.json mastering presets")
    sp_pr.add_argument("action", choices=["list"], default="list", nargs="?")

    # xray
    sp_xr = sub.add_parser("xray", help="Run X-Ray analysis and generate reports on files or directories")
    sp_xr.add_argument("inputs", nargs="+", help="Audio files or directories")
    sp_xr.add_argument("--out", help="Output directory for reports")
    sp_xr.add_argument("--report-format", choices=["md", "json", "html"], default="md", help="Report format (default: md)")

    # master
    sp_ms = sub.add_parser("master", help="Batch master audio files using a preset file/name or manual DSP flags")
    sp_ms.add_argument("inputs", nargs="+", help="Audio files or directories")
    sp_ms.add_argument("--preset", help="Preset ID, name, or path to .json file")
    sp_ms.add_argument("--lufs", type=float, help="Target Integrated LUFS (e.g. -14.0)")
    sp_ms.add_argument("--tp", type=float, help="True Peak ceiling dBTP (e.g. -1.0)")
    sp_ms.add_argument("--hpf", type=float, help="High-pass filter frequency Hz")
    sp_ms.add_argument("--width", type=float, help="Stereo width (e.g. 1.08)")
    sp_ms.add_argument("--drive", type=float, help="Harmonic saturator drive (0.0 - 1.0)")
    sp_ms.add_argument("--bit-depth", type=int, choices=[16, 24], help="Internal WAV bit depth")
    sp_ms.add_argument("--vst3", action="append", help="Path to VST3 plugin to append to Stage 6.5")
    sp_ms.add_argument("--format", choices=["wav24", "wav16", "flac", "mp3_320"], default="wav24", help="Output audio format")
    sp_ms.add_argument("--out", help="Output directory")
    sp_ms.add_argument("--report-format", choices=["md", "json", "html"], default="md", help="Report format (default: md)")
    sp_ms.add_argument("--no-report", action="store_true", help="Skip generating report files")

    # report (short hash lookup)
    sp_rp = sub.add_parser("report", help="Generate report for an existing DB asset by short SHA-256 hash")
    sp_rp.add_argument("short_hash", help="Short SHA-256 prefix (min 4 hex chars)")
    sp_rp.add_argument("--format", choices=["md", "json", "html"], default="md", help="Report format (default: md)")
    sp_rp.add_argument("--out", help="Output file or directory")

    # info (short hash lookup)
    sp_in = sub.add_parser("info", help="Show JSON metadata & X-Ray summary for a DB asset by short SHA-256 hash")
    sp_in.add_argument("short_hash", help="Short SHA-256 prefix (min 4 hex chars)")

    # batch
    sp_bt = sub.add_parser("batch", help="Execute a batch file (one CLI command line per line); errors continue to next line")
    sp_bt.add_argument("batch_file", help="Path to text file with one subcommand per line")

    return p


def dispatch(argv: list[str]) -> int:
    if not argv or argv[0] in ("usage", "help"):
        print(USAGE)
        return 0
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)

    if args.command == "usage":
        print(USAGE)
        return 0

    if args.command == "presets":
        for pid, pdata in presets_manager.get_all_presets().items():
            kind = "builtin" if pdata.get("builtin") else pdata.get("file", "user")
            print(f"{pid:24s} | {pdata.get('name', pid):36s} | {kind}")
        return 0

    if args.command == "report":
        return _cmd_report(args)

    if args.command == "info":
        return _cmd_info(args)

    if args.command == "xray":
        files = _collect_input_files(args.inputs)
        if not files:
            print("[ERROR] [module=kaw_cli.xray] No valid audio files found", file=sys.stderr)
            return 1
        out_dir = Path(args.out).resolve() if args.out else None
        errors = 0
        for f in files:
            try:
                _process_single_xray(f, out_dir, args.report_format)
            except ModuleError as exc:
                errors += 1
                print(f"[ERROR] [module={exc.module}] ({f.name}) {exc.message}", file=sys.stderr)
            except Exception as exc:
                errors += 1
                print(f"[ERROR] [module=kaw_cli.xray] ({f.name}) {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1 if errors else 0

    if args.command == "master":
        try:
            label, recipe = _build_recipe_from_args(args)
        except ModuleError as exc:
            print(f"[ERROR] [module={exc.module}] {exc.message}", file=sys.stderr)
            return 1
        files = _collect_input_files(args.inputs)
        if not files:
            print("[ERROR] [module=kaw_cli.master] No valid audio files found", file=sys.stderr)
            return 1
        out_dir = Path(args.out).resolve() if args.out else None
        rep_fmt = None if args.no_report else args.report_format
        errors = 0
        for f in files:
            try:
                _process_single_master(f, out_dir, label, recipe, args.format, rep_fmt)
            except ModuleError as exc:
                errors += 1
                print(f"[ERROR] [module={exc.module}] ({f.name}) {exc.message}", file=sys.stderr)
            except Exception as exc:
                errors += 1
                print(f"[ERROR] [module=kaw_cli.master] ({f.name}) {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1 if errors else 0

    if args.command == "batch":
        bf = Path(args.batch_file)
        if not bf.exists():
            print(f"[ERROR] [module=kaw_cli.batch] Batch file not found: {bf}", file=sys.stderr)
            return 1
        lines = bf.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        errors = 0
        for idx, raw_line in enumerate(lines, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                tokens = shlex.split(line, posix=(os.name != "nt"))
                rc = dispatch(tokens)
                if rc != 0:
                    errors += 1
            except Exception as exc:
                errors += 1
                print(f"[ERROR] [module=kaw_cli.batch] Line {idx}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1 if errors else 0

    return 0


def main() -> None:
    sys.exit(dispatch(sys.argv[1:]))


if __name__ == "__main__":
    main()
