"""Isolated GPU Stem Separation Worker (w_stems.py).

Supports:
  - stems_demucs_v4   (Demucs v4 htdemucs with VRAM-safe --segment 7 --shifts 1 for RTX 3050 Ti 4GB)
  - stems_roformer_gpu (audio-separator BS-Roformer with batch_size=1)

CLI contract:
    python w_stems.py --input <audio_path> --output-dir <dir> --params <params.json>

Outputs inside <output-dir>:
    - <stem_name>.wav  (e.g. drums.wav, bass.wav, vocals.wav, other.wav)
    - result.json      (manifest with stem list & hardware used)
"""

from __future__ import annotations

import argparse
import json
import os
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_SUBPROC_KW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}


def emit(progress: int, stage: str) -> None:
    print(json.dumps({"progress": progress, "stage": stage}, ensure_ascii=False), flush=True)


def ensure_wav_input(input_path: Path, tmp_dir: Path) -> Path:
    """Convert non-WAV containers (.m4a, .opus, etc.) to temporary WAV via ffmpeg so Demucs/Roformer never choke."""
    if input_path.suffix.lower() in (".wav", ".flac", ".mp3"):
        return input_path
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return input_path
    out_wav = tmp_dir / "input_decoded.wav"
    emit(8, f"Decoding {input_path.suffix} via ffmpeg...")
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", str(input_path), "-c:a", "pcm_s24le", str(out_wav)],
        check=True,
        **_SUBPROC_KW,
    )
    return out_wav


def detect_cuda() -> bool:
    try:
        import torch  # type: ignore

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def run_demucs(input_path: Path, output_dir: Path, params: dict[str, Any]) -> dict[str, Any]:
    model = str(params.get("model") or "htdemucs")
    segment = int(params.get("segment") or 7)  # Safe for 4GB VRAM (RTX 3050 Ti)
    shifts = int(params.get("shifts") or 1)
    use_cuda = detect_cuda() and params.get("device", "auto") != "cpu"
    device = "cuda" if use_cuda else "cpu"

    emit(12, f"Starting Demucs ({model}) on {device.upper()} (segment={segment})...")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        wav_in = ensure_wav_input(input_path, td_path)
        demucs_out = td_path / "demucs_out"
        demucs_out.mkdir(parents=True, exist_ok=True)

        def _invoke(dev: str, seg: int) -> subprocess.CompletedProcess[str]:
            cmd = [
                sys.executable,
                "-m",
                "demucs",
                "-n",
                model,
                "-d",
                dev,
                "--segment",
                str(seg),
                "--shifts",
                str(shifts),
                "-o",
                str(demucs_out),
                str(wav_in),
            ]
            return subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                **_SUBPROC_KW,
            )

        proc = _invoke(device, segment)
        # Automatic fallback to smaller segment or CPU if CUDA OOM on 4GB VRAM
        if proc.returncode != 0 and device == "cuda" and "out of memory" in (proc.stderr + proc.stdout).lower():
            emit(25, "CUDA OOM at segment=7, retrying with segment=4...")
            proc = _invoke("cuda", 4)
            if proc.returncode != 0:
                emit(30, "CUDA OOM persists, falling back to CPU...")
                device = "cpu"
                proc = _invoke("cpu", segment)

        if proc.returncode != 0:
            raise RuntimeError(f"Demucs failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")

        emit(85, "Collecting separated stem WAVs...")
        stems_found: list[dict[str, Any]] = []
        # Demucs saves to demucs_out/<model>/<track_stem>/<stem>.wav
        for wav_file in sorted(demucs_out.rglob("*.wav")):
            stem_name = wav_file.stem.lower()
            dest = output_dir / f"{stem_name}.wav"
            shutil.move(str(wav_file), str(dest))
            stems_found.append(
                {
                    "name": stem_name,
                    "filename": dest.name,
                    "size_bytes": dest.stat().st_size,
                }
            )

        if not stems_found:
            raise RuntimeError("Demucs produced no WAV stems")

        return {"engine": "stems_demucs_v4", "model": model, "device": device, "stems": stems_found}


def run_roformer(input_path: Path, output_dir: Path, params: dict[str, Any]) -> dict[str, Any]:
    model_file = str(params.get("model") or "model_bs_roformer_ep_317_sdr_12.9755.ckpt")
    emit(12, f"Starting BS-Roformer ({model_file})...")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        wav_in = ensure_wav_input(input_path, td_path)
        sep_out = td_path / "sep_out"
        sep_out.mkdir(parents=True, exist_ok=True)

        sep_exe = Path(sys.executable).parent / ("audio-separator.exe" if os.name == "nt" else "audio-separator")
        cmd_base = [str(sep_exe)] if sep_exe.exists() else [sys.executable, "-m", "audio_separator.utils.cli"]
        cmd = [
            *cmd_base,
            str(wav_in),
            "--model_filename",
            model_file,
            "--output_dir",
            str(sep_out),
            "--output_format",
            "WAV",
            "--mdx_batch_size",
            "1",
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_SUBPROC_KW,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"audio-separator failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}")

        emit(85, "Collecting Roformer stems...")
        stems_found: list[dict[str, Any]] = []
        for idx, wav_file in enumerate(sorted(sep_out.glob("*.wav"))):
            low = wav_file.stem.lower()
            if "no_vocal" in low or "instrumental" in low:
                stem_name = "instrumental"
            elif "vocal" in low:
                stem_name = "vocals"
            else:
                stem_name = f"stem_{idx+1}"
            dest = output_dir / f"{stem_name}.wav"
            shutil.move(str(wav_file), str(dest))
            stems_found.append(
                {
                    "name": stem_name,
                    "filename": dest.name,
                    "size_bytes": dest.stat().st_size,
                }
            )

        if not stems_found:
            raise RuntimeError("BS-Roformer produced no WAV stems")

        return {"engine": "stems_roformer_gpu", "model": model_file, "device": "cuda", "stems": stems_found}


def run(input_path: Path, output_dir: Path, params_path: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    params = json.loads(params_path.read_text(encoding="utf-8")) if params_path.exists() else {}
    engine_id = params.get("engine_id", "stems_demucs_v4")

    if engine_id == "stems_roformer_gpu":
        summary = run_roformer(input_path, output_dir, params)
    else:
        summary = run_demucs(input_path, output_dir, params)

    (output_dir / "result.json").write_text(
        json.dumps({"status": "ok", "summary": summary}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    emit(100, "Stem separation complete")


def main() -> None:
    parser = argparse.ArgumentParser(description="KAW GPU Stem Separation Worker")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--params", required=True)
    args = parser.parse_args()
    run(Path(args.input), Path(args.output_dir), Path(args.params))


if __name__ == "__main__":
    main()
