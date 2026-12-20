/**
 * KAW Panel 06: Beat Grid, Tap Tempo, Snap to Beat & Section Markers Controller
 */

import { t } from "./i18n.js";

export class BeatGridController {
  constructor(callbacks) {
    this.cb = callbacks; // { getSlotA, getDuration, getCurrentTime, onSeek, onGridUpdated }
    this.grid = { bpm: 0, offset_sec: 0, multiplier: 1.0, beats: [], markers: [] };
    this.tapTimes = [];
    this.showGrid = true;
    this.snapToBeat = false;
  }

  init() {
    this.bindEvents();
  }

  async loadForAsset(sha256) {
    if (!sha256) {
      this.grid = { bpm: 0, offset_sec: 0, multiplier: 1.0, beats: [], markers: [] };
      this.syncUI();
      return;
    }
    const res = await fetch(`/api/assets/${encodeURIComponent(sha256)}/beatgrid`);
    if (!res.ok) return;
    const data = await res.json();
    this.grid = data.grid || { bpm: 0, offset_sec: 0, multiplier: 1.0, beats: [], markers: [] };
    if ((!this.grid.beats || !this.grid.beats.length) && this.grid.bpm > 20) {
      this.generateUniformBeats();
    }
    this.syncUI();
  }

  generateUniformBeats() {
    const dur = this.cb.getDuration();
    const effBpm = (this.grid.bpm || 0) * (this.grid.multiplier || 1);
    if (!dur || effBpm < 20 || effBpm > 300) {
      this.grid.beats = [];
      return;
    }
    const step = 60.0 / effBpm;
    const beats = [];
    let t = Math.max(0, this.grid.offset_sec || 0);
    while (t < dur) {
      beats.push(Number(t.toFixed(3)));
      t += step;
    }
    this.grid.beats = beats;
  }

  syncUI() {
    const effBpm = ((this.grid.bpm || 0) * (this.grid.multiplier || 1)).toFixed(1);
    document.getElementById("bgBpmInput").value = effBpm;
    document.getElementById("bgOffsetMs").value = Math.round((this.grid.offset_sec || 0) * 1000);
    document.getElementById("bgStatusPill").textContent =
      this.grid.beats?.length ? `${effBpm} BPM · ${this.grid.beats.length} BEATS` : "NO GRID";

    this.renderMarkers();
    this.cb.onGridUpdated({
      enabled: this.showGrid,
      snap: this.snapToBeat,
      beats: this.grid.beats || [],
      markers: this.grid.markers || [],
    });
  }

  renderMarkers() {
    const box = document.getElementById("bgMarkersList");
    const markers = this.grid.markers || [];
    if (!markers.length) {
      box.innerHTML = `<span style="color:var(--text-muted);font-size:10px;" data-i18n="hint.beatgrid_empty">${t("hint.beatgrid_empty")}</span>`;
      return;
    }
    box.innerHTML = "";
    markers
      .sort((a, b) => a.time - b.time)
      .forEach((mk, idx) => {
        const chip = document.createElement("span");
        chip.className = "inline-metric slot-r";
        chip.style.cursor = "pointer";
        const mm = String(Math.floor(mk.time / 60)).padStart(2, "0");
        const ss = String(Math.floor(mk.time % 60)).padStart(2, "0");
        const lblSpan = document.createElement("span");
        lblSpan.textContent = `${mk.label} [${mm}:${ss}]`;
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "mini-btn del";
        delBtn.dataset.idx = String(idx);
        delBtn.textContent = "×";
        chip.append(lblSpan, " ", delBtn);
        chip.addEventListener("click", (e) => {
          if (e.target.tagName === "BUTTON") return;
          this.cb.onSeek(mk.time);
        });
        chip.querySelector("button").addEventListener("click", (e) => {
          e.stopPropagation();
          this.grid.markers.splice(idx, 1);
          this.syncUI();
        });
        box.appendChild(chip);
      });
  }

  async save() {
    const sha = this.cb.getSlotA();
    if (!sha) return alert("Спочатку завантажте трек у Слот A.");
    const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/beatgrid`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(this.grid),
    });
    if (res.ok) {
      document.getElementById("bgStatusPill").textContent = "GRID SAVED";
      document.getElementById("bgStatusPill").className = "panel-status-pill ok";
    }
  }

  bindEvents() {
    document.getElementById("btnBgTap").addEventListener("click", () => {
      const now = performance.now();
      if (this.tapTimes.length && now - this.tapTimes[this.tapTimes.length - 1] > 2200) {
        this.tapTimes = [];
      }
      this.tapTimes.push(now);
      if (this.tapTimes.length > 8) this.tapTimes.shift();
      if (this.tapTimes.length >= 2) {
        let sum = 0;
        for (let i = 1; i < this.tapTimes.length; i++) sum += this.tapTimes[i] - this.tapTimes[i - 1];
        const avgMs = sum / (this.tapTimes.length - 1);
        this.grid.bpm = Number((60000 / avgMs).toFixed(1));
        this.grid.multiplier = 1.0;
        this.generateUniformBeats();
        this.syncUI();
      }
    });

    document.getElementById("btnBgHalf").addEventListener("click", () => {
      this.grid.bpm = Number(((this.grid.bpm || 120) * 0.5).toFixed(1));
      this.grid.multiplier = 1.0;
      this.generateUniformBeats();
      this.syncUI();
    });

    document.getElementById("btnBgDouble").addEventListener("click", () => {
      this.grid.bpm = Number(((this.grid.bpm || 120) * 2.0).toFixed(1));
      this.grid.multiplier = 1.0;
      this.generateUniformBeats();
      this.syncUI();
    });

    document.getElementById("btnBgGenerate").addEventListener("click", () => {
      const val = parseFloat(document.getElementById("bgBpmInput").value);
      const offMs = parseFloat(document.getElementById("bgOffsetMs").value) || 0;
      if (val > 20 && val <= 300) {
        this.grid.bpm = val;
        this.grid.multiplier = 1.0;
        this.grid.offset_sec = Math.max(0, offMs / 1000.0);
        this.generateUniformBeats();
        this.syncUI();
      }
    });

    document.getElementById("btnBgSetDownbeat").addEventListener("click", () => {
      this.grid.offset_sec = Number(this.cb.getCurrentTime().toFixed(3));
      this.generateUniformBeats();
      this.syncUI();
    });

    document.getElementById("btnBgShow").addEventListener("click", (e) => {
      this.showGrid = !this.showGrid;
      e.target.className = this.showGrid ? "menu-active" : "menu-default";
      this.syncUI();
    });

    document.getElementById("btnBgSnap").addEventListener("click", (e) => {
      this.snapToBeat = !this.snapToBeat;
      e.target.className = this.snapToBeat ? "menu-active warn-active" : "menu-default";
      this.syncUI();
    });

    document.getElementById("btnBgAddMarker").addEventListener("click", () => {
      const label = document.getElementById("bgMarkerLabel").value.trim() || "[Section]";
      const t = Number(this.cb.getCurrentTime().toFixed(3));
      this.grid.markers = this.grid.markers || [];
      this.grid.markers.push({ time: t, label });
      this.syncUI();
    });

    document.getElementById("btnBgSave").addEventListener("click", () => this.save());
  }
}
