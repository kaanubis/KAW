"""Isolated MIDI Transcription Worker (w_midi.py) using Spotify Basic Pitch.

CLI contract:
    python w_midi.py --input <audio_path> --output-dir <dir> --params <params.json>

Outputs inside <output-dir>:
    - notes.mid    (Standard MIDI file)
    - notes.json   (Lightweight note list [{start, end, pitch, velocity}] for Canvas Piano Roll)
    - result.json  (Summary manifest)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

_SUBPROC_KW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}


def emit(progress: int, stage: str) -> None:
    print(json.dumps({"progress": progress, "stage": stage}, ensure_ascii=False), flush=True)


def ensure_wav_input(input_path: Path, tmp_dir: Path) -> Path:
    if input_path.suffix.lower() in (".wav", ".mp3", ".flac", ".ogg"):
        return input_path
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return input_path
    out_wav = tmp_dir / "midi_input.wav"
    emit(10, f"Decoding {input_path.suffix} to WAV via ffmpeg...")
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", str(input_path), "-ar", "22050", "-ac", "1", str(out_wav)],
        check=True,
        **_SUBPROC_KW,
    )
    return out_wav


def run(input_path: Path, output_dir: Path, params_path: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    params = json.loads(params_path.read_text(encoding="utf-8")) if params_path.exists() else {}

    emit(15, "Loading Basic Pitch model...")
    from basic_pitch.inference import predict  # type: ignore

    onset_thresh = float(params.get("onset_threshold", 0.5))
    frame_thresh = float(params.get("frame_threshold", 0.3))
    min_note_len = float(params.get("minimum_note_length_ms", 58.0))

    with tempfile.TemporaryDirectory() as td:
        audio_in = ensure_wav_input(input_path, Path(td))
        emit(35, "Running polyphonic pitch transcription...")
        _model_out, midi_data, note_events = predict(
            str(audio_in),
            onset_threshold=onset_thresh,
            frame_threshold=frame_thresh,
            minimum_note_length=min_note_len,
        )

    emit(82, "Saving notes.mid & notes.json...")
    midi_path = output_dir / "notes.mid"
    midi_data.write(str(midi_path))

    notes: list[dict[str, Any]] = []
    for ev in note_events:
        # basic_pitch note_events tuple: (start_s, end_s, pitch_midi, amplitude, pitch_bends)
        start_s = round(float(ev[0]), 3)
        end_s = round(float(ev[1]), 3)
        pitch = int(ev[2])
        amp = round(float(ev[3]), 3)
        notes.append({"start": start_s, "end": end_s, "pitch": pitch, "velocity": amp})

    notes.sort(key=lambda n: (n["start"], n["pitch"]))
    (output_dir / "notes.json").write_text(json.dumps({"notes": notes}, ensure_ascii=False), encoding="utf-8")

    summary = {
        "notes_count": len(notes),
        "min_pitch": min((n["pitch"] for n in notes), default=0),
        "max_pitch": max((n["pitch"] for n in notes), default=0),
        "source_stem": params.get("stem_name") or "full_mix",
        "midi_file": "notes.mid",
    }
    (output_dir / "result.json").write_text(
        json.dumps({"status": "ok", "summary": summary}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    emit(100, f"MIDI complete ({len(notes)} notes)")


def main() -> None:
    parser = argparse.ArgumentParser(description="KAW MIDI Transcription Worker")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--params", required=True)
    args = parser.parse_args()
    run(Path(args.input), Path(args.output_dir), Path(args.params))


if __name__ == "__main__":
    main()
