"""Isolated 7-Stage Mastering Worker (w_master.py).

CLI contract:
    python w_master.py --input <audio_path> --output-dir <dir> --params <recipe.json>

Master Chain Order:
    1. Input Trim & DC-Offset Removal
    2. Subtractive EQ (HPF 24dB/oct + 2 surgical cuts + Low/High Shelf)
    3. Mid/Side Matrix & Bass Mono Maker (<100-130 Hz mono)
    4. 3-Band Multiband Dynamics (Linkwitz-Riley 4th-order crossovers + Pedalboard Compressors)
    5. Harmonic Saturator & Glue Compressor
    6. Reference Spectral Matching (Slot R, mix 0-100%)
    7. True Peak Brickwall Limiter (-1.0 dBTP, 4x ISP check) + Target LUFS + optional TPDF Dither
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from pedalboard import Compressor, HighShelfFilter, Limiter, LowShelfFilter, PeakFilter, Pedalboard, load_plugin
from scipy import signal


def emit(progress: int, stage: str) -> None:
    print(json.dumps({"progress": progress, "stage": stage}, ensure_ascii=False), flush=True)


def _load_via_ffmpeg(path: Path) -> tuple[np.ndarray, int]:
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
    return np.ascontiguousarray(raw[: frames * ch].reshape(frames, ch)), sr


def load_stereo(path: Path) -> tuple[np.ndarray, int]:
    """Returns float32 array of shape (samples, 2) and sample_rate."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except Exception:
        data, sr = _load_via_ffmpeg(path)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    return np.ascontiguousarray(data.astype(np.float32)), int(sr)


def db_to_lin(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def measure_true_peak_dbtp(audio: np.ndarray, sr: int) -> float:
    chunk_len = max(sr * 10, 44100)
    max_abs = 1e-9
    n = audio.shape[0]
    for start in range(0, n, chunk_len):
        chunk = audio[start : min(n, start + chunk_len)]
        if chunk.shape[0] < 16:
            pk = float(np.max(np.abs(chunk)))
        else:
            up = signal.resample_poly(chunk, up=4, down=1, axis=0)
            pk = float(np.max(np.abs(up)))
        if pk > max_abs:
            max_abs = pk
    return 20.0 * math.log10(max(max_abs, 1e-9))


def stage_trim_dc(audio: np.ndarray, sr: int, cfg: dict[str, Any]) -> np.ndarray:
    if cfg.get("bypass"):
        return audio
    # DC offset removal (10 Hz 2nd-order HPF)
    sos = signal.butter(2, 10.0 / (sr * 0.5), btype="highpass", output="sos")
    out = signal.sosfilt(sos, audio, axis=0).astype(np.float32)
    trim_db = float(cfg.get("input_trim_db", 0.0))
    if abs(trim_db) > 1e-3:
        out = out * db_to_lin(trim_db)
    return np.ascontiguousarray(out)


def stage_subtractive_eq(audio: np.ndarray, sr: int, cfg: dict[str, Any]) -> np.ndarray:
    if cfg.get("bypass"):
        return audio
    out = audio
    hpf_hz = float(cfg.get("hpf_hz", 26.0))
    if hpf_hz >= 15.0:
        sos = signal.butter(4, min(hpf_hz, sr * 0.45) / (sr * 0.5), btype="highpass", output="sos")
        out = signal.sosfilt(sos, out, axis=0).astype(np.float32)

    plugins = []
    cut1_db = float(cfg.get("cut1_db", 0.0))
    if abs(cut1_db) > 0.05:
        plugins.append(
            PeakFilter(
                cutoff_frequency_hz=float(cfg.get("cut1_hz", 300.0)),
                gain_db=cut1_db,
                q=float(cfg.get("cut1_q", 2.0)),
            )
        )
    cut2_db = float(cfg.get("cut2_db", 0.0))
    if abs(cut2_db) > 0.05:
        plugins.append(
            PeakFilter(
                cutoff_frequency_hz=float(cfg.get("cut2_hz", 4200.0)),
                gain_db=cut2_db,
                q=float(cfg.get("cut2_q", 2.5)),
            )
        )
    low_shelf_db = float(cfg.get("low_shelf_db", 0.0))
    if abs(low_shelf_db) > 0.05:
        plugins.append(LowShelfFilter(cutoff_frequency_hz=100.0, gain_db=low_shelf_db, q=0.707))
    high_shelf_db = float(cfg.get("high_shelf_db", 0.0))
    if abs(high_shelf_db) > 0.05:
        plugins.append(HighShelfFilter(cutoff_frequency_hz=10000.0, gain_db=high_shelf_db, q=0.707))

    if plugins:
        board = Pedalboard(plugins)
        out = board(out.T, sr).T.astype(np.float32)
    return np.ascontiguousarray(out)


def stage_ms_bass_mono(audio: np.ndarray, sr: int, cfg: dict[str, Any]) -> np.ndarray:
    if cfg.get("bypass"):
        return audio
    L = audio[:, 0]
    R = audio[:, 1]
    mid = 0.5 * (L + R)
    side = 0.5 * (L - R)

    bass_mono_hz = float(cfg.get("bass_mono_hz", 115.0))
    if bass_mono_hz >= 30.0:
        sos = signal.butter(4, min(bass_mono_hz, sr * 0.45) / (sr * 0.5), btype="highpass", output="sos")
        side = signal.sosfilt(sos, side).astype(np.float32)

    width = float(cfg.get("stereo_width", 1.0))
    side = side * width

    out = np.stack([mid + side, mid - side], axis=1).astype(np.float32)
    return np.ascontiguousarray(out)


def stage_multiband(audio: np.ndarray, sr: int, cfg: dict[str, Any]) -> np.ndarray:
    if cfg.get("bypass"):
        return audio
    nyq = sr * 0.5
    f_low = min(float(cfg.get("xover_low_hz", 200.0)), nyq * 0.4) / nyq
    f_high = min(float(cfg.get("xover_high_hz", 3500.0)), nyq * 0.85) / nyq

    # Zero-phase Linkwitz-Riley-like split using sosfiltfilt (butter 2nd order forward+backward = 4th order LR)
    sos_lp1 = signal.butter(2, f_low, btype="lowpass", output="sos")
    sos_hp1 = signal.butter(2, f_low, btype="highpass", output="sos")
    sos_lp2 = signal.butter(2, f_high, btype="lowpass", output="sos")
    sos_hp2 = signal.butter(2, f_high, btype="highpass", output="sos")

    low = signal.sosfiltfilt(sos_lp1, audio, axis=0).astype(np.float32)
    rest = signal.sosfiltfilt(sos_hp1, audio, axis=0).astype(np.float32)
    mid = signal.sosfiltfilt(sos_lp2, rest, axis=0).astype(np.float32)
    high = signal.sosfiltfilt(sos_hp2, rest, axis=0).astype(np.float32)

    def _comp(band: np.ndarray, thresh: float, ratio: float, atk: float, rel: float) -> np.ndarray:
        if ratio <= 1.01:
            return band
        b = Pedalboard([Compressor(threshold_db=thresh, ratio=ratio, attack_ms=atk, release_ms=rel)])
        return b(band.T, sr).T.astype(np.float32)

    low = _comp(low, float(cfg.get("low_thresh_db", -18.0)), float(cfg.get("low_ratio", 2.0)), 25.0, 140.0)
    mid = _comp(mid, float(cfg.get("mid_thresh_db", -18.0)), float(cfg.get("mid_ratio", 1.8)), 15.0, 100.0)
    high = _comp(high, float(cfg.get("high_thresh_db", -20.0)), float(cfg.get("high_ratio", 2.5)), 5.0, 60.0)

    return np.ascontiguousarray((low + mid + high).astype(np.float32))


def stage_saturator_glue(audio: np.ndarray, sr: int, cfg: dict[str, Any]) -> np.ndarray:
    if cfg.get("bypass"):
        return audio
    out = audio
    drive = float(cfg.get("sat_drive", 0.0))  # 0.0 .. 1.0
    if drive > 0.01:
        k = 1.0 + drive * 2.5
        # Soft warm saturation with subtle even-harmonic asymmetry, level-compensated
        warm = np.tanh(out * k + 0.04 * drive * (out ** 2)) / np.tanh(k)
        out = ((1.0 - drive * 0.5) * out + (drive * 0.5) * warm).astype(np.float32)

    glue_ratio = float(cfg.get("glue_ratio", 1.8))
    if glue_ratio > 1.01:
        board = Pedalboard(
            [
                Compressor(
                    threshold_db=float(cfg.get("glue_thresh_db", -14.0)),
                    ratio=glue_ratio,
                    attack_ms=30.0,
                    release_ms=150.0,
                )
            ]
        )
        out = board(out.T, sr).T.astype(np.float32)
    return np.ascontiguousarray(out)


def stage_reference_match(audio: np.ndarray, sr: int, cfg: dict[str, Any]) -> np.ndarray:
    ref_path_str = cfg.get("reference_path")
    mix = float(cfg.get("ref_mix", 0.0))  # 0..100
    if cfg.get("bypass") or not ref_path_str or mix <= 0.5:
        return audio
    ref_path = Path(ref_path_str)
    if not ref_path.exists():
        return audio

    ref_audio, ref_sr = load_stereo(ref_path)
    if ref_sr != sr:
        g = math.gcd(sr, ref_sr)
        ref_audio = signal.resample_poly(ref_audio, sr // g, ref_sr // g, axis=0).astype(np.float32)

    n_fft = 4096
    hop = 2048
    src_mono = np.mean(audio, axis=1)
    ref_mono = np.mean(ref_audio, axis=1)

    _, _, Z_src = signal.stft(src_mono, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
    _, _, Z_ref = signal.stft(ref_mono, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)

    mag_src = np.mean(np.abs(Z_src), axis=1) + 1e-7
    mag_ref = np.mean(np.abs(Z_ref), axis=1) + 1e-7

    # Smooth ratio curve across frequency bins and clamp to +-6 dB for musicality
    diff_db = 20.0 * np.log10(mag_ref / mag_src)
    diff_db = diff_db - np.median(diff_db)
    kernel = np.hanning(31)
    kernel /= np.sum(kernel)
    smooth_db = np.convolve(diff_db, kernel, mode="same")
    smooth_db = np.clip(smooth_db, -6.0, 6.0) * (mix / 100.0)
    gain_curve = (10.0 ** (smooth_db / 20.0)).astype(np.float32)

    # Apply zero-phase STFT spectral shaping per channel
    out_ch = []
    for ch in range(2):
        _, _, Z = signal.stft(audio[:, ch], fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
        Z_mod = Z * gain_curve[:, np.newaxis]
        _, y = signal.istft(Z_mod, fs=sr, nperseg=n_fft, noverlap=n_fft - hop)
        if y.shape[0] < audio.shape[0]:
            y = np.pad(y, (0, audio.shape[0] - y.shape[0]))
        out_ch.append(y[: audio.shape[0]].astype(np.float32))
    return np.ascontiguousarray(np.stack(out_ch, axis=1))


def stage_limiter_and_loudness(audio: np.ndarray, sr: int, cfg: dict[str, Any]) -> tuple[np.ndarray, float, float]:
    meter = pyln.Meter(sr)
    target_lufs = float(cfg.get("target_lufs", -14.0))
    ceiling_dbtp = float(cfg.get("ceiling_dbtp", -1.0))

    out = audio
    if not cfg.get("bypass") and out.shape[0] > sr * 0.5:
        lim = Pedalboard([Limiter(threshold_db=ceiling_dbtp - 0.15, release_ms=80.0)])

        # Up to 2 passes to lock integrated loudness accurately onto target_lufs
        for _ in range(2):
            cur_lufs = float(meter.integrated_loudness(out))
            if not math.isfinite(cur_lufs):
                break
            diff = target_lufs - cur_lufs
            if abs(diff) < 0.2:
                break
            if diff > 0:
                # Need louder -> push into limiter
                out = (out * db_to_lin(min(18.0, diff))).astype(np.float32)
                out = lim(out.T, sr).T.astype(np.float32)
            else:
                # Need quieter -> first limit peaks, then clean post-limiter attenuation
                out = lim(out.T, sr).T.astype(np.float32)
                post_lufs = float(meter.integrated_loudness(out))
                if math.isfinite(post_lufs) and post_lufs > target_lufs:
                    out = (out * db_to_lin(max(-24.0, target_lufs - post_lufs))).astype(np.float32)
                break

        # Final 4x oversampled True Peak ceiling guarantee
        tp = measure_true_peak_dbtp(out, sr)
        if tp > ceiling_dbtp:
            out = (out * db_to_lin(ceiling_dbtp - tp - 0.05)).astype(np.float32)

    final_lufs = float(meter.integrated_loudness(out)) if out.shape[0] > sr * 0.5 else -60.0
    if not math.isfinite(final_lufs):
        final_lufs = -60.0
    final_tp = measure_true_peak_dbtp(out, sr)
    return np.ascontiguousarray(out), round(final_lufs, 2), round(final_tp, 2)


def apply_tpdf_dither_16bit(audio: np.ndarray) -> np.ndarray:
    """Triangular Probability Density Function (TPDF) dither for clean 16-bit quantization."""
    lsb = 1.0 / 32768.0
    r1 = np.random.uniform(-0.5, 0.5, size=audio.shape).astype(np.float32)
    r2 = np.random.uniform(-0.5, 0.5, size=audio.shape).astype(np.float32)
    dithered = audio + (r1 + r2) * lsb
    return np.clip(dithered, -1.0, 1.0)


def stage_vst3_inserts(audio: np.ndarray, sr: int, vst3_chain: list[dict[str, Any]]) -> tuple[np.ndarray, list[str]]:
    """Run active third-party VST3 plugins via pedalboard.load_plugin()."""
    if not vst3_chain:
        return audio, []
    out = audio
    applied: list[str] = []
    for slot in vst3_chain:
        if not isinstance(slot, dict) or slot.get("bypass"):
            continue
        p_str = str(slot.get("path") or "").strip()
        if not p_str:
            continue
        p_path = Path(p_str)
        if not p_path.exists():
            continue
        try:
            pl = load_plugin(str(p_path))
            restored_raw = False
            if slot.get("raw_state_b64"):
                try:
                    pl.raw_state = base64.b64decode(slot["raw_state_b64"])
                    restored_raw = True
                except Exception:
                    pass
            if not restored_raw:
                user_params = slot.get("params") or {}
                for k, v in user_params.items():
                    if k in pl.parameters:
                        try:
                            setattr(pl, k, v)
                        except Exception:
                            pass
            processed = pl(out.T.astype(np.float32, copy=False), sr)
            if processed.ndim == 1:
                processed = np.stack([processed, processed], axis=0)
            out = np.ascontiguousarray(processed.T.astype(np.float32))
            applied.append(slot.get("name") or pl.name)
        except Exception as exc:
            emit(83, f"Warning: skipped broken VST3 '{p_path.name}': {exc}")
            continue
    return out, applied


def _blend_region_in_place(
    original: np.ndarray,
    processed_padded: np.ndarray,
    s0: int,
    s1: int,
    pad_left: int,
    sr: int,
    crossfade_ms: float = 40.0,
) -> np.ndarray:
    """Splice processed region back into original audio with smooth raised-cosine crossfades."""
    result = original.copy()
    region_len = s1 - s0
    proc_slice = processed_padded[pad_left : pad_left + region_len]
    if proc_slice.shape[0] < region_len:
        proc_slice = np.pad(proc_slice, ((0, region_len - proc_slice.shape[0]), (0, 0)))

    xfade = min(int(max(0.0, crossfade_ms) * sr / 1000.0), region_len // 3)
    blended = proc_slice.copy()

    if xfade > 1:
        # Raised-cosine fade-in at start of region (if not at sample 0)
        if s0 > 0:
            t = np.linspace(0.0, math.pi, xfade, dtype=np.float32)
            w_in = (0.5 * (1.0 - np.cos(t)))[:, np.newaxis]
            blended[:xfade] = original[s0 : s0 + xfade] * (1.0 - w_in) + proc_slice[:xfade] * w_in
        # Raised-cosine fade-out at end of region (if not at track end)
        if s1 < original.shape[0]:
            t = np.linspace(0.0, math.pi, xfade, dtype=np.float32)
            w_out = (0.5 * (1.0 + np.cos(t)))[:, np.newaxis]
            blended[-xfade:] = proc_slice[-xfade:] * w_out + original[s1 - xfade : s1] * (1.0 - w_out)

    result[s0:s1] = blended
    return np.ascontiguousarray(result)


def run(input_path: Path, output_dir: Path, params_path: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    params = json.loads(params_path.read_text(encoding="utf-8")) if params_path.exists() else {}

    emit(5, "Loading input audio...")
    full_audio, sr = load_stereo(input_path)
    total_samples = full_audio.shape[0]

    # Region handling:
    # - region_mode == "slice": render only [loop_start, loop_end] (quick preview)
    # - region_mode == "apply_in_place": process [loop_start, loop_end] with pre/post-roll and crossfade into full track
    loop_start = params.get("loop_start")
    loop_end = params.get("loop_end")
    region_mode = params.get("region_mode", "slice")
    crossfade_ms = float(params.get("crossfade_ms", 40.0))

    has_region = (
        loop_start is not None
        and loop_end is not None
        and float(loop_end) > float(loop_start) + 0.1
    )

    s0, s1, pad_left = 0, total_samples, 0
    if has_region:
        s0 = max(0, min(total_samples - 1, int(float(loop_start) * sr)))
        s1 = max(s0 + 1, min(total_samples, int(float(loop_end) * sr)))
        if region_mode == "apply_in_place":
            pad = int(0.25 * sr)  # 250ms pre/post-roll so filters & compressors settle cleanly
            p0 = max(0, s0 - pad)
            p1 = min(total_samples, s1 + pad)
            pad_left = s0 - p0
            audio = np.ascontiguousarray(full_audio[p0:p1])
        else:
            audio = np.ascontiguousarray(full_audio[s0:s1])
    else:
        audio = full_audio

    meter = pyln.Meter(sr)
    in_lufs = float(meter.integrated_loudness(audio)) if audio.shape[0] > sr * 0.5 else -60.0
    if not math.isfinite(in_lufs):
        in_lufs = -60.0

    emit(16, "Stage 1: Input Trim & DC Removal...")
    audio = stage_trim_dc(audio, sr, params.get("trim", {}))

    emit(28, "Stage 2: Subtractive EQ...")
    audio = stage_subtractive_eq(audio, sr, params.get("eq", {}))

    emit(40, "Stage 3: Mid/Side Matrix & Bass Mono Maker...")
    audio = stage_ms_bass_mono(audio, sr, params.get("ms", {}))

    emit(54, "Stage 4: 3-Band Multiband Dynamics...")
    audio = stage_multiband(audio, sr, params.get("multiband", {}))

    emit(68, "Stage 5: Harmonic Saturator & Glue Compressor...")
    audio = stage_saturator_glue(audio, sr, params.get("glue", {}))

    emit(76, "Stage 6: Reference Spectral Matching...")
    audio = stage_reference_match(audio, sr, params.get("reference", {}))

    vst3_chain = params.get("vst3_chain") or []
    applied_vst3: list[str] = []
    if vst3_chain:
        emit(82, f"Stage 6.5: VST3 Plugin Inserts ({len(vst3_chain)})...")
        audio, applied_vst3 = stage_vst3_inserts(audio, sr, vst3_chain)

    emit(88, "Stage 7: True Peak Limiter & Loudness Target...")
    audio, out_lufs, out_tp = stage_limiter_and_loudness(audio, sr, params.get("limiter", {}))

    if has_region and region_mode == "apply_in_place":
        emit(92, f"Splicing region [{float(loop_start):.2f}s - {float(loop_end):.2f}s] with {crossfade_ms:.0f}ms crossfade...")
        audio = _blend_region_in_place(full_audio, audio, s0, s1, pad_left, sr, crossfade_ms)
        # Re-measure overall track LUFS/TP after splice
        if audio.shape[0] > sr * 0.5:
            fl = float(meter.integrated_loudness(audio))
            out_lufs = round(fl, 2) if math.isfinite(fl) else out_lufs
        out_tp = round(measure_true_peak_dbtp(audio, sr), 2)

    bit_depth = int(params.get("bit_depth", 24))
    out_wav = output_dir / "master_out.wav"
    emit(95, f"Writing {bit_depth}-bit WAV...")
    if bit_depth == 16:
        dithered = apply_tpdf_dither_16bit(audio)
        sf.write(str(out_wav), dithered, sr, subtype="PCM_16")
    else:
        sf.write(str(out_wav), np.clip(audio, -1.0, 1.0), sr, subtype="PCM_24")

    summary = {
        "input_lufs": round(in_lufs, 2),
        "output_lufs": out_lufs,
        "output_true_peak_dbtp": out_tp,
        "sample_rate": sr,
        "bit_depth": bit_depth,
        "duration_sec": round(audio.shape[0] / sr, 3),
        "region_applied": [round(s0 / sr, 3), round(s1 / sr, 3)] if (has_region and region_mode == "apply_in_place") else None,
        "vst3_plugins_applied": applied_vst3,
        "output_wav": str(out_wav),
    }
    (output_dir / "result.json").write_text(
        json.dumps({"status": "ok", "summary": summary}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    emit(100, "Mastering complete")


def main() -> None:
    parser = argparse.ArgumentParser(description="KAW 7-Stage Mastering Worker")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--params", required=True)
    args = parser.parse_args()
    run(Path(args.input), Path(args.output_dir), Path(args.params))


if __name__ == "__main__":
    main()
