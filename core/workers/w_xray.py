"""Isolated Audio X-Ray Worker (w_xray.py).

CLI contract:
    python w_xray.py --input <audio_path> --output-dir <dir> [--params <json_path>]

Outputs inside <output-dir>:
    - spectrogram.png      (borderless log-frequency spectrogram aligned 1:1 with timeline)
    - waveform_peaks.bin   (float32 interleaved min/max peaks, 4000 buckets)
    - xray_metrics.json    (full metrics + timeline curves)
    - result.json          (manifest + compact summary for SQLite `analyses.summary_json`)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import librosa
import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy import signal

# Krumhansl-Schmuckler key profiles
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
PITCH_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

BANDS = [
    ("SUB", 20.0, 60.0),
    ("BASS", 60.0, 250.0),
    ("LMID", 250.0, 800.0),
    ("HMID", 800.0, 3500.0),
    ("PRES", 3500.0, 8000.0),
    ("AIR", 8000.0, 20000.0),
]


def emit(progress: int, stage: str) -> None:
    print(json.dumps({"progress": progress, "stage": stage}, ensure_ascii=False), flush=True)


def _load_via_ffmpeg(path: Path) -> tuple[np.ndarray, int]:
    """Decode any ffmpeg-supported format (.m4a, .aac, .opus, etc.) to float32 stereo/mono."""
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("ffmpeg/ffprobe required to decode this format")
    no_win_kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}

    probe = subprocess.run(
        [
            ffprobe,
            "-v",
            "quiet",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate,channels",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        **no_win_kw,
    )
    info = json.loads(probe.stdout)["streams"][0]
    sr = int(info.get("sample_rate") or 44100)
    ch = int(info.get("channels") or 2)

    proc = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "-ar",
            str(sr),
            "-ac",
            str(ch),
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        **no_win_kw,
    )
    raw = np.frombuffer(proc.stdout, dtype=np.float32)
    frames = raw.size // ch
    data = raw[: frames * ch].reshape(frames, ch)
    return np.ascontiguousarray(data), sr


def load_audio_stereo(path: Path) -> tuple[np.ndarray, int]:
    """Returns float32 array of shape (samples, channels) and sample_rate."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return np.ascontiguousarray(data), int(sr)
    except Exception:
        try:
            return _load_via_ffmpeg(path)
        except Exception:
            y, sr = librosa.load(str(path), sr=None, mono=False)
            if y.ndim == 1:
                data = y[:, np.newaxis]
            else:
                data = y.T
            return np.ascontiguousarray(data.astype(np.float32)), int(sr)


def compute_true_peak_dbtp(audio: np.ndarray, sr: int) -> float:
    """4x oversampled True Peak computed in 10s chunks to keep RAM low."""
    chunk_len = max(sr * 10, 44100)
    max_abs = 1e-9
    n = audio.shape[0]
    for start in range(0, n, chunk_len):
        chunk = audio[start : min(n, start + chunk_len)]
        if chunk.shape[0] < 16:
            peak = float(np.max(np.abs(chunk)))
        else:
            up = signal.resample_poly(chunk, up=4, down=1, axis=0)
            peak = float(np.max(np.abs(up)))
        if peak > max_abs:
            max_abs = peak
    return round(20.0 * math.log10(max(max_abs, 1e-9)), 2)


def estimate_key(mono: np.ndarray, sr: int) -> str:
    chroma = librosa.feature.chroma_cqt(y=mono, sr=sr)
    chroma_mean = np.mean(chroma, axis=1)
    best_score = -1e9
    best_key = "Unknown"
    for i in range(12):
        maj_corr = float(np.corrcoef(chroma_mean, np.roll(MAJOR_PROFILE, i))[0, 1])
        if maj_corr > best_score:
            best_score = maj_corr
            best_key = f"{PITCH_NAMES[i]} Major"
        min_corr = float(np.corrcoef(chroma_mean, np.roll(MINOR_PROFILE, i))[0, 1])
        if min_corr > best_score:
            best_score = min_corr
            best_key = f"{PITCH_NAMES[i]} Minor"
    return best_key


def compute_band_energies(mono: np.ndarray, sr: int) -> dict[str, dict[str, float]]:
    n_fft = 4096
    stft_mag = np.abs(librosa.stft(mono, n_fft=n_fft, hop_length=1024))
    power = np.mean(stft_mag ** 2, axis=1)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)

    total_p = float(np.sum(power)) + 1e-12
    result: dict[str, dict[str, float]] = {}
    for name, fmin, fmax in BANDS:
        mask = (freqs >= fmin) & (freqs < min(fmax, sr / 2.0))
        if np.any(mask):
            bp = float(np.mean(power[mask]))
            share = float(np.sum(power[mask])) / total_p * 100.0
            db = 10.0 * math.log10(max(bp, 1e-12))
        else:
            share = 0.0
            db = -120.0
        result[name] = {"db": round(db, 1), "pct": round(share, 1)}
    return result


def build_verdict(summary: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    tp = summary["true_peak_dbtp"]
    lufs = summary["integrated_lufs"]
    crest = summary["crest_factor_db"]
    corr = summary["phase_correlation"]
    init_spike = summary.get("initial_transient_spike_db", 0.0)

    if tp > -1.0:
        notes.append(f"True Peak {tp} dBTP превышает стандарт стриминга (-1.0 dBTP) — возможен ISP-клиппинг в MP3/AAC.")
    else:
        notes.append(f"True Peak ({tp} dBTP) в безопасной зоне.")

    if lufs < -16.5:
        notes.append(f"Низкая интегральная громкость ({lufs} LUFS) — рекомендуется лимитирование/мастеринг.")
    elif lufs > -7.5:
        notes.append(f"Очень высокая громкость ({lufs} LUFS) — риск перекомпрессии и потери динамики.")

    if crest < 6.0:
        notes.append(f"Низкий Crest Factor ({crest} dB) — микс сильно зажат («кирпич»).")
    elif crest > 15.0:
        notes.append(f"Высокий Crest Factor ({crest} dB) — выраженная динамика (подойдёт мягкий Glue-компрессор).")

    if corr < 0.15:
        notes.append(f"Низкая корреляция фазы ({corr}) — проверьте трек в MONO, возможна противофаза.")

    if init_spike > 6.0:
        notes.append(f"Обнаружен резкий пик в первые 2 сек (+{init_spike} dB к среднему) — рекомендуется Pre-Clipper/Fade-In.")

    return notes


def render_spectrogram(mono: np.ndarray, sr: int, out_path: Path) -> None:
    S = librosa.feature.melspectrogram(
        y=mono,
        sr=sr,
        n_fft=2048,
        hop_length=512,
        n_mels=256,
        fmin=20,
        fmax=min(20000, sr // 2),
    )
    S_db = librosa.power_to_db(S, ref=np.max, top_db=90.0)

    fig = plt.figure(figsize=(18, 3.2), dpi=100, facecolor="black")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.imshow(
        S_db,
        origin="lower",
        aspect="auto",
        cmap="magma",
        interpolation="bilinear",
        vmin=-90.0,
        vmax=0.0,
    )
    fig.savefig(str(out_path), dpi=100, facecolor="black", pad_inches=0)
    plt.close(fig)


def write_waveform_peaks(mono: np.ndarray, out_path: Path, buckets: int = 4000) -> None:
    n = mono.shape[0]
    block = max(1, n // buckets)
    actual_buckets = min(buckets, max(1, n // block))
    trimmed = mono[: actual_buckets * block].reshape(actual_buckets, block)
    mins = trimmed.min(axis=1).astype(np.float32)
    maxs = trimmed.max(axis=1).astype(np.float32)
    interleaved = np.empty(actual_buckets * 2, dtype=np.float32)
    interleaved[0::2] = mins
    interleaved[1::2] = maxs
    interleaved.tofile(str(out_path))


def run(input_path: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    emit(5, "Loading audio...")
    audio, sr = load_audio_stereo(input_path)
    duration = float(audio.shape[0] / sr)
    channels = int(audio.shape[1])
    mono = np.ascontiguousarray(np.mean(audio, axis=1, dtype=np.float32))

    emit(18, "Computing waveform peaks...")
    peaks_path = output_dir / "waveform_peaks.bin"
    write_waveform_peaks(mono, peaks_path)

    emit(32, "Measuring LUFS & dynamics...")
    meter = pyln.Meter(sr)
    if duration >= 0.5:
        integrated_lufs = float(meter.integrated_loudness(audio))
        if not math.isfinite(integrated_lufs):
            integrated_lufs = -60.0
    else:
        integrated_lufs = -60.0

    # Timeline Short-Term LUFS (3s window, 0.5s hop) & Crest Factor
    hop_sec = 0.5
    win_sec = 3.0
    hop_samples = max(1, int(hop_sec * sr))
    win_samples = max(1, int(win_sec * sr))
    st_times: list[float] = []
    st_lufs: list[float] = []
    crest_curve: list[float] = []

    for start in range(0, audio.shape[0], hop_samples):
        t = round(start / sr, 2)
        st_times.append(t)

        seg_l = audio[start : min(audio.shape[0], start + win_samples)]
        if seg_l.shape[0] >= int(0.45 * sr):
            try:
                val = float(meter.integrated_loudness(seg_l))
                st_lufs.append(round(val, 2) if math.isfinite(val) else -60.0)
            except Exception:
                st_lufs.append(-60.0)
        else:
            st_lufs.append(round(integrated_lufs, 2))

        seg_c = mono[start : min(mono.shape[0], start + hop_samples)]
        rms_c = float(np.sqrt(np.mean(seg_c ** 2))) + 1e-9
        pk_c = float(np.max(np.abs(seg_c))) + 1e-9
        crest_curve.append(round(20.0 * math.log10(pk_c / rms_c), 2))

    sample_peak_db = round(20.0 * math.log10(max(float(np.max(np.abs(audio))), 1e-9)), 2)
    rms_total = float(np.sqrt(np.mean(mono ** 2))) + 1e-9
    rms_db = round(20.0 * math.log10(rms_total), 2)
    crest_factor_db = round(sample_peak_db - rms_db, 2)

    # First 2 sec transient spike diagnostic
    first_2s = mono[: min(mono.shape[0], sr * 2)]
    first_2s_pk_db = 20.0 * math.log10(max(float(np.max(np.abs(first_2s))), 1e-9)) if first_2s.size else rms_db
    initial_spike_db = round(max(0.0, first_2s_pk_db - rms_db - crest_factor_db), 2)

    # Phase correlation
    if channels >= 2:
        L = audio[:, 0]
        R = audio[:, 1]
        denom = float(np.sqrt(np.sum(L * L) * np.sum(R * R))) + 1e-12
        phase_corr = round(float(np.sum(L * R)) / denom, 3)
    else:
        phase_corr = 1.0

    emit(52, "Computing 4x True Peak (ISP)...")
    true_peak_dbtp = compute_true_peak_dbtp(audio, sr)

    emit(66, "Analyzing 6-band spectrum, BPM, Beats & Key...")
    bands = compute_band_energies(mono, sr)
    beat_times_sec: list[float] = []
    try:
        tempo, beat_frames = librosa.beat.beat_track(y=mono, sr=sr)
        bpm = round(float(np.asarray(tempo).reshape(-1)[0]), 1)
        beat_times_sec = [round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr)]
    except Exception:
        bpm = 0.0
    musical_key = estimate_key(mono, sr)

    emit(82, "Rendering high-res spectrogram.png...")
    spec_path = output_dir / "spectrogram.png"
    render_spectrogram(mono, sr, spec_path)

    summary: dict[str, Any] = {
        "duration_sec": round(duration, 3),
        "sample_rate": sr,
        "channels": channels,
        "integrated_lufs": round(integrated_lufs, 2),
        "true_peak_dbtp": true_peak_dbtp,
        "sample_peak_dbfs": sample_peak_db,
        "rms_dbfs": rms_db,
        "crest_factor_db": crest_factor_db,
        "phase_correlation": phase_corr,
        "bpm": bpm,
        "key": musical_key,
        "initial_transient_spike_db": initial_spike_db,
        "bands": bands,
    }
    summary["verdict"] = build_verdict(summary)

    metrics = {
        "summary": summary,
        "timeline": {
            "times_sec": st_times,
            "short_term_lufs": st_lufs,
            "crest_db": crest_curve,
            "beat_times_sec": beat_times_sec,
        },
        "artifacts": {
            "spectrogram_png": "spectrogram.png",
            "waveform_peaks_bin": "waveform_peaks.bin",
        },
    }

    (output_dir / "xray_metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (output_dir / "result.json").write_text(
        json.dumps({"status": "ok", "summary": summary, "artifacts": metrics["artifacts"]}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    emit(100, "X-Ray complete")


def main() -> None:
    parser = argparse.ArgumentParser(description="KAW Audio X-Ray Worker")
    parser.add_argument("--input", required=True, help="Path to input audio file")
    parser.add_argument("--output-dir", required=True, help="Output cache directory")
    parser.add_argument("--params", required=False, default="", help="Optional params JSON path")
    args = parser.parse_args()
    run(Path(args.input), Path(args.output_dir))


if __name__ == "__main__":
    main()
