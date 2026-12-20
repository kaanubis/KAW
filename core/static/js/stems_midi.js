/**
 * KAW Panel 03: Synchronized Multi-Track Stems Mixer (Web Audio API) & Canvas Piano Roll
 */

import { t } from "./i18n.js";

export class StemsMidiController {
  constructor(callbacks) {
    this.cb = callbacks; // { getSlotA, getAudioCtx, pauseMainAudio, getViewState, getCurrentTime, getDuration }
    this.stemSets = [];
    this.activeSetIndex = 0;
    this.tracks = []; // [{name, url, buffer, gainNode, source, mute, solo, volume}]
    this.isPlaying = false;
    this.startCtxTime = 0;
    this.offsetSec = 0;

    this.midiNotes = [];
    this.midiDownloadUrl = null;
    this.pianoCanvas = document.getElementById("pianoRollCanvas");
  }

  init() {
    this.bindEvents();
  }

  updateEngineButtons(engines) {
    const byId = new Map((engines || []).map((e) => [e.engine_id, e]));
    const setBtn = (id, engId) => {
      const btn = document.getElementById(id);
      if (!btn) return;
      const e = byId.get(engId);
      const ready = e && e.status === "READY" && e.enabled !== 0;
      btn.disabled = !ready;
      btn.className = ready ? "menu-default" : "menu-disabled";
      btn.title = ready
        ? `Запустити ${engId}`
        : `Движок ${engId} не встановлено (Настройки → Воркеры → INSTALL)`;
    };
    setBtn("btnRunDemucs", "stems_demucs_v4");
    setBtn("btnRunRoformer", "stems_roformer_gpu");
    setBtn("btnRunMidi", "midi_basic_pitch");
  }

  async loadForAsset(sha256) {
    this.stopStems();
    this.tracks = [];
    this.stemSets = [];
    this.midiNotes = [];
    this.midiDownloadUrl = null;

    if (!sha256) {
      this.renderStemsList();
      this.renderMidiUI();
      return;
    }

    const [sRes, mRes] = await Promise.all([
      fetch(`/api/assets/${encodeURIComponent(sha256)}/stems`),
      fetch(`/api/assets/${encodeURIComponent(sha256)}/midi`),
    ]);

    if (sRes.ok) {
      const sd = await sRes.json();
      this.stemSets = sd.sets || [];
      this.activeSetIndex = 0;
      this.buildTracksFromActiveSet();
    }

    if (mRes.ok) {
      const md = await mRes.json();
      if (md.ready) {
        this.midiNotes = md.notes || [];
        this.midiDownloadUrl = md.download_url || null;
      }
    }

    this.renderStemsList();
    this.renderMidiUI();
  }

  buildTracksFromActiveSet() {
    const activeSet = this.stemSets[this.activeSetIndex];
    this.tracks = (activeSet?.stems || []).map((s) => ({
      name: s.name,
      filename: s.filename,
      url: s.url,
      buffer: null,
      gainNode: null,
      source: null,
      mute: false,
      solo: false,
      volume: 1.0,
    }));

    // Update MIDI source selector with available stems
    const srcSel = document.getElementById("midiSourceSelect");
    if (srcSel) {
      srcSel.innerHTML = `<option value="full_mix">Full Mix (Slot A)</option>`;
      for (const t of this.tracks) {
        const opt = document.createElement("option");
        opt.value = `${activeSet.engine_id}:${t.name}`;
        opt.textContent = `Stem: ${t.name.toUpperCase()} (${activeSet.engine_id})`;
        srcSel.appendChild(opt);
      }
    }
  }

  renderStemsList() {
    const box = document.getElementById("stemsMixerList");
    const statusPill = document.getElementById("p03Status");
    if (!this.tracks.length) {
      box.innerHTML = `<div style="color:var(--text-muted);font-size:11px;padding:6px;" data-i18n="hint.stems_empty">${t("hint.stems_empty")}</div>`;
      statusPill.textContent = "NO STEMS";
      statusPill.className = "panel-status-pill";
      return;
    }

    const activeSet = this.stemSets[this.activeSetIndex];
    statusPill.textContent = `${this.tracks.length} STEMS (${(activeSet.device || "GPU").toUpperCase()})`;
    statusPill.className = "panel-status-pill ok";

    box.innerHTML = "";
    this.tracks.forEach((tr, idx) => {
      const row = document.createElement("div");
      row.className = "stem-row";
      row.innerHTML = `
        <span class="stem-name">${tr.name.toUpperCase()}</span>
        <button type="button" class="${tr.mute ? "menu-active warn-active" : "menu-default"} mini-stem-btn" data-act="mute">M</button>
        <button type="button" class="${tr.solo ? "menu-active" : "menu-default"} mini-stem-btn" data-act="solo">S</button>
        <input type="range" min="0" max="1.5" step="0.02" value="${tr.volume}" style="width:110px" />
        <span class="dsp-val">${Math.round(tr.volume * 100)}%</span>
        <a class="menu-default" href="${tr.url}?download=true" style="padding:1px 6px;font-size:10px;text-decoration:none;margin-left:auto;">↓ WAV</a>
      `;

      row.querySelector('[data-act="mute"]').addEventListener("click", () => {
        tr.mute = !tr.mute;
        this.applyTrackGains();
        this.renderStemsList();
      });
      row.querySelector('[data-act="solo"]').addEventListener("click", () => {
        tr.solo = !tr.solo;
        this.applyTrackGains();
        this.renderStemsList();
      });
      const volInp = row.querySelector('input[type="range"]');
      const valSpan = row.querySelector(".dsp-val");
      volInp.addEventListener("input", () => {
        tr.volume = parseFloat(volInp.value);
        valSpan.textContent = `${Math.round(tr.volume * 100)}%`;
        this.applyTrackGains();
      });
      box.appendChild(row);
    });
  }

  applyTrackGains() {
    const anySolo = this.tracks.some((t) => t.solo);
    for (const tr of this.tracks) {
      if (!tr.gainNode) continue;
      const audible = anySolo ? tr.solo && !tr.mute : !tr.mute;
      tr.gainNode.gain.setTargetAtTime(audible ? tr.volume : 0.0, tr.gainNode.context.currentTime, 0.01);
    }
  }

  async ensureBuffersDecoded() {
    const ctx = this.cb.getAudioCtx();
    const pending = this.tracks.filter((t) => !t.buffer);
    if (!pending.length) return;
    document.getElementById("p03Status").textContent = "DECODING STEMS...";
    await Promise.all(
      pending.map(async (tr) => {
        const res = await fetch(tr.url);
        const arr = await res.arrayBuffer();
        tr.buffer = await ctx.decodeAudioData(arr);
      })
    );
    document.getElementById("p03Status").textContent = `${this.tracks.length} STEMS READY`;
  }

  async playStems() {
    if (!this.tracks.length) return;
    this.cb.pauseMainAudio();
    await this.ensureBuffersDecoded();
    this.stopStems();

    const ctx = this.cb.getAudioCtx();
    const offset = this.cb.getCurrentTime();
    const startAt = ctx.currentTime + 0.02;

    for (const tr of this.tracks) {
      if (!tr.buffer) continue;
      const src = ctx.createBufferSource();
      const gain = ctx.createGain();
      src.buffer = tr.buffer;
      src.connect(gain);
      gain.connect(ctx.destination);
      tr.source = src;
      tr.gainNode = gain;
    }
    this.applyTrackGains();

    for (const tr of this.tracks) {
      if (tr.source && tr.buffer) {
        tr.source.start(startAt, Math.min(offset, Math.max(0, tr.buffer.duration - 0.01)));
      }
    }
    this.startCtxTime = startAt;
    this.offsetSec = offset;
    this.isPlaying = true;
    const btn = document.getElementById("btnPlayStems");
    btn.textContent = "■ STOP STEMS";
    btn.className = "menu-active";
  }

  stopStems() {
    for (const tr of this.tracks) {
      if (tr.source) {
        try {
          tr.source.stop();
          tr.source.disconnect();
        } catch (_) {}
        tr.source = null;
      }
      if (tr.gainNode) {
        try { tr.gainNode.disconnect(); } catch (_) {}
        tr.gainNode = null;
      }
    }
    this.isPlaying = false;
    const btn = document.getElementById("btnPlayStems");
    if (btn) {
      btn.textContent = "▶ PLAY STEMS";
      btn.className = "menu-default";
    }
  }

  renderMidiUI() {
    const dlBtn = document.getElementById("btnDownloadMidi");
    const countLbl = document.getElementById("midiNotesCount");
    if (this.midiNotes.length && this.midiDownloadUrl) {
      dlBtn.style.display = "";
      dlBtn.href = this.midiDownloadUrl;
      countLbl.textContent = `${this.midiNotes.length} NOTES`;
    } else {
      dlBtn.style.display = "none";
      countLbl.textContent = "NO MIDI";
    }
  }

  renderPianoRoll(curTime) {
    if (!this.pianoCanvas || !this.pianoCanvas.offsetParent) return;
    const rect = this.pianoCanvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, Math.floor(rect.width * dpr));
    const h = Math.max(1, Math.floor(rect.height * dpr));
    if (this.pianoCanvas.width !== w || this.pianoCanvas.height !== h) {
      this.pianoCanvas.width = w;
      this.pianoCanvas.height = h;
    }

    const ctx = this.pianoCanvas.getContext("2d");
    const cs = getComputedStyle(document.documentElement);
    const bg = cs.getPropertyValue("--bg-void").trim() || "#000000";
    const dim = cs.getPropertyValue("--border-dim").trim() || "#262C38";
    const colNote = cs.getPropertyValue("--slot-a").trim() || "#00E5FF";
    const colFocus = cs.getPropertyValue("--border-focus").trim() || "#E2E8F0";
    const muted = cs.getPropertyValue("--text-muted").trim() || "#6E788A";

    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    if (!this.midiNotes.length) {
      ctx.fillStyle = muted;
      ctx.font = `${11 * dpr}px Consolas, monospace`;
      ctx.textAlign = "center";
      ctx.fillText(t("hint.midi_empty"), w / 2, h / 2 + 4);
      return;
    }

    const dur = this.cb.getDuration() || 1;
    const { zoom, viewStart } = this.cb.getViewState();
    const span = 1 / zoom;

    const minPitch = 30;
    const maxPitch = 96;
    const pitchRange = maxPitch - minPitch;

    // Octave horizontal grid
    ctx.strokeStyle = dim;
    ctx.globalAlpha = 0.35;
    for (let p = 36; p <= 96; p += 12) {
      const y = h - ((p - minPitch) / pitchRange) * h;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // Draw MIDI notes
    for (const n of this.midiNotes) {
      const x1 = ((n.start / dur - viewStart) / span) * w;
      const x2 = ((n.end / dur - viewStart) / span) * w;
      if (x2 < 0 || x1 > w) continue;
      const y = h - ((Math.max(minPitch, Math.min(maxPitch, n.pitch)) - minPitch) / pitchRange) * h;
      const nh = Math.max(2 * dpr, (h / pitchRange) * 1.15);
      ctx.fillStyle = colNote;
      ctx.globalAlpha = Math.max(0.35, Math.min(1, (n.velocity || 0.7) + 0.25));
      ctx.fillRect(x1, y - nh / 2, Math.max(2 * dpr, x2 - x1), nh);
    }
    ctx.globalAlpha = 1;

    // Playhead
    const px = ((curTime / dur - viewStart) / span) * w;
    if (px >= 0 && px <= w) {
      ctx.strokeStyle = colFocus;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(px, 0);
      ctx.lineTo(px, h);
      ctx.stroke();
    }
  }

  bindEvents() {
    const runStems = async (engineId) => {
      const sha = this.cb.getSlotA();
      if (!sha) return alert("Спочатку завантажте трек у Слот A.");
      const pill = document.getElementById("p03Status");
      pill.textContent = `RUNNING ${engineId}...`;
      pill.className = "panel-status-pill warn";
      const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/stems`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ engine_id: engineId, force: false }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Stems error" }));
        pill.textContent = "ERROR";
        pill.className = "panel-status-pill err";
        alert(err.detail);
      } else {
        const d = await res.json();
        if (d.cached) await this.loadForAsset(sha);
      }
    };

    document.getElementById("btnRunDemucs").addEventListener("click", () => runStems("stems_demucs_v4"));
    document.getElementById("btnRunRoformer").addEventListener("click", () => runStems("stems_roformer_gpu"));

    document.getElementById("btnRunMidi").addEventListener("click", async () => {
      const sha = this.cb.getSlotA();
      if (!sha) return alert("Спочатку завантажте трек у Слот A.");
      const srcVal = document.getElementById("midiSourceSelect").value;
      let stem_engine = null;
      let stem_name = null;
      if (srcVal && srcVal.includes(":")) {
        [stem_engine, stem_name] = srcVal.split(":");
      }
      const pill = document.getElementById("p03Status");
      pill.textContent = "EXTRACTING MIDI...";
      pill.className = "panel-status-pill warn";
      const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/midi`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stem_engine, stem_name, force: false }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "MIDI error" }));
        pill.textContent = "ERROR";
        pill.className = "panel-status-pill err";
        alert(err.detail);
      } else {
        const d = await res.json();
        if (d.cached) await this.loadForAsset(sha);
      }
    });

    document.getElementById("btnPlayStems").addEventListener("click", () => {
      if (this.isPlaying) this.stopStems();
      else this.playStems();
    });
  }
}
