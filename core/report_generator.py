"""Audio Asset Report Generator (.md, .json, .html) for KaAnubis Audio Workbench (KAW)."""

from __future__ import annotations

import base64
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR


def _summarize_recipe(recipe: dict[str, Any]) -> list[str]:
    if not recipe:
        return []
    items: list[str] = []
    region_mode = recipe.get("region_mode")
    if recipe.get("loop_start") is not None and recipe.get("loop_end") is not None:
        if region_mode == "apply_in_place":
            items.append(
                f"Region In-Place: {recipe['loop_start']:.2f}s -> {recipe['loop_end']:.2f}s "
                f"(xfade {recipe.get('crossfade_ms', 40)} ms)"
            )
        else:
            items.append(f"Loop Slice: {recipe['loop_start']:.2f}s -> {recipe['loop_end']:.2f}s")

    eq = recipe.get("eq", {})
    if eq and not eq.get("bypass"):
        items.append(
            f"EQ: HPF {eq.get('hpf_hz', 26)}Hz, 300Hz {eq.get('cut1_db', 0):+.1f}dB, "
            f"4.2kHz {eq.get('cut2_db', 0):+.1f}dB, LowShf {eq.get('low_shelf_db', 0):+.1f}dB, "
            f"HighShf {eq.get('high_shelf_db', 0):+.1f}dB"
        )
    ms = recipe.get("ms", {})
    if ms and not ms.get("bypass"):
        items.append(f"M/S: Bass Mono <{ms.get('bass_mono_hz', 115)}Hz, Width {ms.get('stereo_width', 1.0)}")
    mb = recipe.get("multiband", {})
    if mb and not mb.get("bypass"):
        items.append(
            f"Multiband Ratios: L {mb.get('low_ratio', 1)}:1 / M {mb.get('mid_ratio', 1)}:1 / H {mb.get('high_ratio', 1)}:1"
        )
    gl = recipe.get("glue", {})
    if gl and not gl.get("bypass"):
        items.append(f"Saturator/Glue: Drive {round(gl.get('sat_drive', 0)*100)}%, Glue {gl.get('glue_ratio', 1)}:1")
    rf = recipe.get("reference", {})
    if rf and not rf.get("bypass") and rf.get("ref_mix", 0) > 0:
        items.append(f"Reference Match: Mix {rf.get('ref_mix')}%")
    lm = recipe.get("limiter", {})
    if lm and not lm.get("bypass"):
        items.append(f"Limiter: Target {lm.get('target_lufs', -14)} LUFS, Ceiling {lm.get('ceiling_dbtp', -1.0)} dBTP")
    if recipe.get("bit_depth"):
        items.append(f"Output: {recipe['bit_depth']}-bit WAV{' + TPDF Dither' if recipe['bit_depth'] == 16 else ''}")
    return items


def collect_report_data(
    asset: dict[str, Any],
    analyses: list[dict[str, Any]],
    children: list[dict[str, Any]],
    parent: dict[str, Any] | None,
    lineage: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    xray_analysis = next((a for a in analyses if a["task_type"] == "xray"), None)
    xray_summary = xray_analysis.get("summary", {}) if xray_analysis else {}
    spec_b64 = None

    if xray_analysis:
        spec_file = BASE_DIR / xray_analysis["artifact_path"] / "spectrogram.png"
        if spec_file.exists():
            spec_b64 = base64.b64encode(spec_file.read_bytes()).decode("ascii")

    history: list[dict[str, Any]] = []
    for idx, node in enumerate(lineage or [asset]):
        node_recipe = node.get("recipe") or {}
        node_meta = node.get("metadata") or {}
        msum = node_meta.get("master_summary") or {}
        history.append(
            {
                "step": idx,
                "role": "ROOT_ORIGINAL" if idx == 0 and not node.get("parent_sha256") else "EDIT_RENDER",
                "sha256": node["sha256"],
                "display_name": node["display_name"],
                "created_at": node["created_at"],
                "region_applied": msum.get("region_applied"),
                "master_summary": msum,
                "recipe": node_recipe,
                "recipe_human": _summarize_recipe(node_recipe),
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "workbench": "KaAnubis Audio Workbench (KAW)",
        "asset": {
            "sha256": asset["sha256"],
            "display_name": asset["display_name"],
            "project_group": asset["project_group"],
            "file_path": asset["file_path"],
            "duration_sec": asset["duration_sec"],
            "sample_rate": asset["sample_rate"],
            "channels": asset["channels"],
            "created_at": asset["created_at"],
            "parent_sha256": asset.get("parent_sha256"),
            "parent_name": parent["display_name"] if parent else None,
            "children": [
                {"sha256": c["sha256"], "display_name": c["display_name"], "created_at": c["created_at"]}
                for c in children
            ],
            "metadata": asset.get("metadata", {}),
            "recipe": asset.get("recipe", {}),
            "lyrics_text": asset.get("lyrics_text", ""),
        },
        "edit_history": history,
        "xray": xray_summary,
        "analyses_count": len(analyses),
        "_spectrogram_b64": spec_b64,
    }


def render_json_report(data: dict[str, Any]) -> str:
    clean = {k: v for k, v in data.items() if not k.startswith("_")}
    return json.dumps(clean, indent=2, ensure_ascii=False)


def render_markdown_report(data: dict[str, Any]) -> str:
    a = data["asset"]
    meta = a.get("metadata", {})
    tags = meta.get("tags", {})
    xray = data.get("xray") or {}

    lines = [
        f"# KAW Audio Report: {a['display_name']}",
        "",
        f"- **Generated:** `{data['generated_at']}`",
        f"- **SHA-256:** `{a['sha256']}`",
        f"- **Project Group:** {a['project_group']}",
        f"- **Parent:** `{a['parent_sha256']}` ({a['parent_name']})" if a["parent_sha256"] else "- **Parent:** Original Root Asset",
        "",
        "## 1. File & Format Metadata",
        "",
        "| Parameter | Value |",
        "| :--- | :--- |",
        f"| Original Filename | `{meta.get('original_filename', a['display_name'])}` |",
        f"| Codec | `{meta.get('codec', '-')}` |",
        f"| Sample Rate | `{a['sample_rate']} Hz` |",
        f"| Channels | `{a['channels']}` |",
        f"| Bit Depth | `{meta.get('bit_depth') or '-'}` |",
        f"| Bit Rate | `{round(meta.get('bit_rate', 0) / 1000)} kbps` |" if meta.get("bit_rate") else "| Bit Rate | `-` |",
        f"| Duration | `{round(a['duration_sec'], 3)} sec` |",
        f"| Size | `{round(meta.get('size_bytes', 0) / (1024 * 1024), 2)} MB` |",
        "",
    ]

    if tags:
        lines.append("### Embedded Tags")
        lines.append("")
        for k, v in tags.items():
            lines.append(f"- **{k}:** {v}")
        lines.append("")

    if xray:
        lines.extend(
            [
                "## 2. Audio X-Ray Telemetry",
                "",
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| Integrated LUFS | `{xray.get('integrated_lufs', '-')} LUFS` |",
                f"| True Peak (4x ISP) | `{xray.get('true_peak_dbtp', '-')} dBTP` |",
                f"| Sample Peak | `{xray.get('sample_peak_dbfs', '-')} dBFS` |",
                f"| RMS | `{xray.get('rms_dbfs', '-')} dBFS` |",
                f"| Crest Factor | `{xray.get('crest_factor_db', '-')} dB` |",
                f"| Phase Correlation | `{xray.get('phase_correlation', '-')}` |",
                f"| Estimated BPM | `{xray.get('bpm', '-')}` |",
                f"| Estimated Key | `{xray.get('key', '-')}` |",
                "",
            ]
        )
        bands = xray.get("bands") or {}
        if bands:
            lines.extend(["### 6-Band Spectral Energy", "", "| Band | Energy (dB) | Share (%) |", "| :--- | :---: | :---: |"])
            for bname, bval in bands.items():
                lines.append(f"| `{bname}` | `{bval.get('db', '-')}` | `{bval.get('pct', '-')}%` |")
            lines.append("")

        verdict = xray.get("verdict") or []
        if verdict:
            lines.append("### Technical Verdict")
            lines.append("")
            for note in verdict:
                lines.append(f"- {note}")
            lines.append("")

    history = data.get("edit_history") or []
    if history:
        lines.append("## 3. Edit History & DSP Recipe Chain")
        lines.append("")
        for h in history:
            tag = "ROOT ORIGINAL" if h["role"] == "ROOT_ORIGINAL" else f"STEP {h['step']} (RENDER)"
            lines.append(f"### {tag}: {h['display_name']} (`{h['sha256'][:10]}`)")
            lines.append(f"- **Timestamp:** `{h['created_at']}`")
            msum = h.get("master_summary") or {}
            if msum:
                lines.append(
                    f"- **Loudness / Peak:** `{msum.get('input_lufs', '--')}` -> `{msum.get('output_lufs', '--')} LUFS`, "
                    f"True Peak `{msum.get('output_true_peak_dbtp', '--')} dBTP`"
                )
            for item in h.get("recipe_human") or []:
                lines.append(f"- {item}")
            lines.append("")

    if a["children"]:
        lines.append("## 4. Derived Renders / Branches")
        lines.append("")
        for ch in a["children"]:
            lines.append(f"- `{ch['sha256'][:10]}` — **{ch['display_name']}** ({ch['created_at']})")
        lines.append("")

    if a.get("lyrics_text"):
        lines.extend(["## 5. Lyrics & Prompt Notes", "", "```text", a["lyrics_text"], "```", ""])

    return "\n".join(lines)


def render_html_report(data: dict[str, Any]) -> str:
    a = data["asset"]
    meta = a.get("metadata", {})
    tags = meta.get("tags", {})
    xray = data.get("xray") or {}
    spec_b64 = data.get("_spectrogram_b64")

    e = html.escape
    bands_rows = ""
    for bname, bval in (xray.get("bands") or {}).items():
        pct = float(bval.get("pct", 0))
        bands_rows += (
            f"<tr><td>{e(bname)}</td><td>{e(str(bval.get('db', '-')))} dB</td>"
            f"<td><div class='bar-wrap'><div class='bar' style='width:{min(100, pct * 2):.1f}%'></div></div> {pct:.1f}%</td></tr>"
        )

    verdict_items = "".join(f"<li>{e(str(v))}</li>" for v in (xray.get("verdict") or []))
    tags_rows = "".join(f"<tr><td>{e(str(k))}</td><td>{e(str(v))}</td></tr>" for k, v in tags.items())
    spec_html = (
        f"<section class='card'><h2>SPECTROGRAM (LOG-MEL)</h2>"
        f"<img src='data:image/png;base64,{spec_b64}' style='width:100%;display:block;border:1px solid #262C38;' /></section>"
        if spec_b64
        else ""
    )
    lyrics_html = (
        f"<section class='card'><h2>LYRICS &amp; PROMPT PAD</h2><pre>{e(a['lyrics_text'])}</pre></section>"
        if a.get("lyrics_text")
        else ""
    )

    history_rows = ""
    for h in data.get("edit_history") or []:
        badge = "ROOT" if h["role"] == "ROOT_ORIGINAL" else f"STEP {h['step']}"
        msum = h.get("master_summary") or {}
        lufs_info = (
            f"{msum.get('input_lufs', '--')} → {msum.get('output_lufs', '--')} LUFS · {msum.get('output_true_peak_dbtp', '--')} dBTP"
            if msum
            else "Original Source"
        )
        recipe_list = "".join(f"<li>{e(x)}</li>" for x in (h.get("recipe_human") or []))
        history_rows += (
            f"<tr>"
            f"<td><strong style='color:#00E5FF'>{e(badge)}</strong><br/><span style='color:#6E788A'>{e(h['sha256'][:10])}</span></td>"
            f"<td><strong>{e(h['display_name'])}</strong><br/><span style='color:#6E788A'>{e(h['created_at'])}</span><br/><span style='color:#D99B26'>{e(lufs_info)}</span></td>"
            f"<td>{'<ul>' + recipe_list + '</ul>' if recipe_list else '<span style=\"color:#6E788A\">—</span>'}</td>"
            f"</tr>"
        )
    history_html = (
        f"<section class='card'><h2>EDIT HISTORY &amp; DSP RECIPE CHAIN</h2>"
        f"<table><thead><tr><th>Step</th><th>Version &amp; Result</th><th>Applied DSP Parameters / Region</th></tr></thead>"
        f"<tbody>{history_rows}</tbody></table></section>"
        if history_rows
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8" />
<title>KAW Report — {e(a['display_name'])}</title>
<style>
  body {{ background:#111318; color:#D8E0EC; font-family:'JetBrains Mono', Consolas, monospace; margin:0; padding:20px; font-size:12px; }}
  .wrap {{ max-width:1100px; margin:0 auto; display:flex; flex-direction:column; gap:12px; }}
  .card {{ background:#161920; border:1px solid #262C38; padding:14px; }}
  h1 {{ font-size:16px; color:#00E5FF; letter-spacing:0.1em; text-transform:uppercase; margin:0 0 6px; font-weight:400; }}
  h2 {{ font-size:11px; color:#8A96AA; letter-spacing:0.12em; text-transform:uppercase; margin:0 0 10px; border-bottom:1px solid #262C38; padding-bottom:4px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:8px; }}
  .kpi {{ background:#000; border:1px solid #222936; padding:8px; }}
  .kpi .lbl {{ color:#6E788A; font-size:10px; text-transform:uppercase; }}
  .kpi .val {{ color:#00E5FF; font-size:15px; margin-top:2px; }}
  .kpi.warn .val {{ color:#D99B26; }}
  table {{ width:100%; border-collapse:collapse; }}
  td, th {{ border:1px solid #262C38; padding:5px 8px; text-align:left; }}
  th {{ background:#000; color:#6E788A; text-transform:uppercase; font-size:10px; }}
  .bar-wrap {{ display:inline-block; width:140px; height:8px; background:#000; border:1px solid #262C38; vertical-align:middle; margin-right:6px; }}
  .bar {{ height:100%; background:#00E5FF; }}
  ul {{ margin:0; padding-left:18px; line-height:1.6; }}
  pre {{ background:#000; border:1px solid #262C38; padding:12px; white-space:pre-wrap; font-family:Georgia, serif; font-size:14px; line-height:1.6; }}
</style>
</head>
<body>
<div class="wrap">
  <section class="card">
    <h1>KAANUBIS AUDIO WORKBENCH // {e(a['display_name'])}</h1>
    <div style="color:#6E788A;">SHA-256: {e(a['sha256'])} · PROJECT: {e(a['project_group'])} · GENERATED: {e(data['generated_at'])}</div>
  </section>

  <section class="card">
    <h2>AUDIO X-RAY SUMMARY</h2>
    <div class="grid">
      <div class="kpi"><div class="lbl">Integrated LUFS</div><div class="val">{e(str(xray.get('integrated_lufs', '--')))}</div></div>
      <div class="kpi warn"><div class="lbl">True Peak (4x)</div><div class="val">{e(str(xray.get('true_peak_dbtp', '--')))} dBTP</div></div>
      <div class="kpi"><div class="lbl">Crest Factor</div><div class="val">{e(str(xray.get('crest_factor_db', '--')))} dB</div></div>
      <div class="kpi"><div class="lbl">Phase Corr</div><div class="val">{e(str(xray.get('phase_correlation', '--')))}</div></div>
      <div class="kpi"><div class="lbl">BPM</div><div class="val">{e(str(xray.get('bpm', '--')))}</div></div>
      <div class="kpi"><div class="lbl">Key</div><div class="val">{e(str(xray.get('key', '--')))}</div></div>
    </div>
  </section>

  {spec_html}

  <section class="card">
    <h2>6-BAND SPECTRAL ENERGY</h2>
    <table><thead><tr><th>Band</th><th>Level</th><th>Share</th></tr></thead><tbody>{bands_rows or '<tr><td colspan="3">X-Ray not run yet</td></tr>'}</tbody></table>
  </section>

  {f'<section class="card"><h2>TECHNICAL VERDICT</h2><ul>{verdict_items}</ul></section>' if verdict_items else ''}

  {history_html}

  <section class="card">
    <h2>FILE METADATA</h2>
    <table>
      <tr><td>Original File</td><td>{e(str(meta.get('original_filename', a['display_name'])))}</td></tr>
      <tr><td>Codec / Format</td><td>{e(str(meta.get('codec', '-')))} · {a['sample_rate']} Hz · {a['channels']} ch · Bit Depth: {e(str(meta.get('bit_depth') or '-'))}</td></tr>
      <tr><td>Duration / Size</td><td>{round(a['duration_sec'], 3)} s · {round(meta.get('size_bytes', 0) / (1024 * 1024), 2)} MB</td></tr>
      {tags_rows}
    </table>
  </section>

  {lyrics_html}
</div>
</body>
</html>"""
