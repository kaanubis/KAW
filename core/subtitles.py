"""Subtitle & Karaoke Converter (.srt, .vtt, .lrc) for KaAnubis Audio Workbench (KAW).

Internal KAW lyrics/subtitle line format:
    [00:12.34 -> 00:16.80] Line text here
    [00:20.00] Line with only start timecode (end auto-inferred from next line or +4s)
"""

from __future__ import annotations

import re
from typing import Any

RANGE_RE = re.compile(
    r"^\s*\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\s*(?:->|-->|-)\s*(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)$"
)
SINGLE_RE = re.compile(r"^\s*\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)$")


def _parse_tc(m: str, s: str, frac: str | None) -> float:
    ms = float("0." + frac) if frac else 0.0
    return int(m) * 60 + int(s) + ms


def _fmt_srt_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_vtt_time(sec: float) -> str:
    return _fmt_srt_time(sec).replace(",", ".")


def _fmt_lrc_time(sec: float) -> str:
    sec = max(0.0, sec)
    m = int(sec // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{m:02d}:{s:02d}.{cs:02d}"


def parse_kaw_lyrics(text: str, duration_sec: float = 0.0) -> list[dict[str, Any]]:
    """Extract timed subtitle cues from KAW lyrics text."""
    raw_cues: list[dict[str, Any]] = []
    for line in (text or "").splitlines():
        rm = RANGE_RE.match(line)
        if rm:
            start = _parse_tc(rm.group(1), rm.group(2), rm.group(3))
            end = _parse_tc(rm.group(4), rm.group(5), rm.group(6))
            body = rm.group(7).strip()
            if body:
                raw_cues.append({"start": start, "end": max(start + 0.1, end), "text": body})
            continue
        sm = SINGLE_RE.match(line)
        if sm:
            start = _parse_tc(sm.group(1), sm.group(2), sm.group(3))
            body = sm.group(4).strip()
            if body:
                raw_cues.append({"start": start, "end": None, "text": body})

    # Fill missing end times using next cue's start or +4.0s
    for i, cue in enumerate(raw_cues):
        if cue["end"] is None:
            if i + 1 < len(raw_cues):
                cue["end"] = max(cue["start"] + 0.5, raw_cues[i + 1]["start"] - 0.05)
            else:
                fallback = duration_sec if duration_sec > cue["start"] + 0.5 else cue["start"] + 4.0
                cue["end"] = min(fallback, cue["start"] + 6.0)
    return raw_cues


def export_srt(text: str, duration_sec: float = 0.0) -> str:
    cues = parse_kaw_lyrics(text, duration_sec)
    blocks: list[str] = []
    for idx, c in enumerate(cues, start=1):
        blocks.append(f"{idx}\n{_fmt_srt_time(c['start'])} --> {_fmt_srt_time(c['end'])}\n{c['text']}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_vtt(text: str, duration_sec: float = 0.0) -> str:
    cues = parse_kaw_lyrics(text, duration_sec)
    blocks: list[str] = ["WEBVTT"]
    for c in cues:
        blocks.append(f"{_fmt_vtt_time(c['start'])} --> {_fmt_vtt_time(c['end'])}\n{c['text']}")
    return "\n\n".join(blocks) + "\n"


def export_lrc(text: str, duration_sec: float = 0.0, title: str = "", artist: str = "") -> str:
    cues = parse_kaw_lyrics(text, duration_sec)
    lines: list[str] = []
    if title:
        lines.append(f"[ti:{title}]")
    if artist:
        lines.append(f"[ar:{artist}]")
    lines.append("[by:KaAnubis Audio Workbench (KAW)]")
    for c in cues:
        lines.append(f"[{_fmt_lrc_time(c['start'])}]{c['text']}<{_fmt_lrc_time(c['end'])}>")
    return "\n".join(lines) + "\n"


def import_subtitles_to_kaw(content: str, ext: str) -> str:
    """Parse .srt, .vtt, or .lrc content into KAW `[MM:SS.xx -> MM:SS.xx] Text` lines."""
    ext = ext.lower().lstrip(".")
    out_lines: list[str] = []

    if ext in ("srt", "vtt"):
        tc_line_re = re.compile(
            r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})"
        )
        blocks = re.split(r"\r?\n\s*\r?\n", content.strip())
        for blk in blocks:
            blines = [l.strip() for l in blk.splitlines() if l.strip()]
            for idx, l in enumerate(blines):
                m = tc_line_re.search(l)
                if m:
                    s_sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000.0
                    e_sec = int(m.group(5)) * 3600 + int(m.group(6)) * 60 + int(m.group(7)) + int(m.group(8)) / 1000.0
                    body = " ".join(blines[idx + 1 :]).strip()
                    if body:
                        out_lines.append(f"[{_fmt_lrc_time(s_sec)} -> {_fmt_lrc_time(e_sec)}] {body}")
                    break
        return "\n".join(out_lines)

    if ext == "lrc":
        lrc_re = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\](.*)")
        end_tag_re = re.compile(r"<(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?>\s*$")
        for line in content.splitlines():
            m = lrc_re.match(line.strip())
            if not m:
                continue
            s_sec = _parse_tc(m.group(1), m.group(2), m.group(3))
            rest = m.group(4).strip()
            em = end_tag_re.search(rest)
            if em:
                e_sec = _parse_tc(em.group(1), em.group(2), em.group(3))
                body = rest[: em.start()].strip()
                out_lines.append(f"[{_fmt_lrc_time(s_sec)} -> {_fmt_lrc_time(e_sec)}] {body}")
            elif rest:
                out_lines.append(f"[{_fmt_lrc_time(s_sec)}] {rest}")
        return "\n".join(out_lines)

    return content
