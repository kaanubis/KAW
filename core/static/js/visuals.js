/**
 * KAW Canvas 2D Visualizers:
 * - Master Waveform Timeline (Sample-accurate Zoom without stair-stepping, Seek, Shift+Drag Loop)
 * - Panel 01 Dual A/B Waveform (Overlay / Split) & Synced High-Res Spectrogram (Spec A / Split Spec A-B)
 * - Panel 02 Real-Time 6-Band Energy, Goniometer & Phase Correlation
 */

const BANDS = [
  { name: "SUB", min: 20, max: 60 },
  { name: "BASS", min: 60, max: 250 },
  { name: "LMID", min: 250, max: 800 },
  { name: "HMID", min: 800, max: 3500 },
  { name: "PRES", min: 3500, max: 8000 },
  { name: "AIR", min: 8000, max: 20000 },
];

export class VisualEngine {
  constructor(audio, onSeek, onLoopChanged) {
    this.audio = audio;
    this.onSeek = onSeek;
    this.onLoopChanged = onLoopChanged;

    this.zoom = 1; // 1..200 (smooth down to individual samples!)
    this.viewStart = 0; // normalized 0..1
    this.dualMode = "overlay"; // overlay | split | specA | specSplit

    this.spectrogramImgs = { A: null, B: null };
    this.beatGrid = { enabled: true, snap: false, beats: [], markers: [] };
    this.corrHistory = new Array(160).fill(0);
    this.isDraggingLoop = false;
    this.dragAnchorNorm = 0;
    this.isPanning = false;
    this.isScrollbarDragging = false;
    this.panStartX = 0;
    this.panStartView = 0;
    this.panCanvas = null;
    this.keySelectAnchorSec = null;

    this.masterCanvas = document.getElementById("masterTimelineCanvas");
    this.dualCanvas = document.getElementById("dualWaveCanvas");
    this.bandsCanvas = document.getElementById("bandsCanvas");
    this.gonioCanvas = document.getElementById("goniometerCanvas");
    this.corrCanvas = document.getElementById("corrCanvas");

    this.bindTimelineInteractions();
  }

  setSpectrogramImage(slot, url) {
    if (!url) {
      this.spectrogramImgs[slot] = null;
      return;
    }
    const img = new Image();
    img.onload = () => {
      this.spectrogramImgs[slot] = img;
    };
    img.src = url;
  }

  getCssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#00E5FF";
  }

  resizeCanvas(canvas) {
    const rect = canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, Math.floor(rect.width * dpr));
    const h = Math.max(1, Math.floor(rect.height * dpr));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    return { w, h, dpr };
  }

  xToNorm(canvas, clientX) {
    const rect = canvas.getBoundingClientRect();
    const frac = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
    const span = 1 / this.zoom;
    return Math.max(0, Math.min(1, this.viewStart + frac * span));
  }

  normToX(norm, w) {
    const span = 1 / this.zoom;
    return ((norm - this.viewStart) / span) * w;
  }

  resetZoom() {
    this.zoom = 1;
    this.viewStart = 0;
  }

  setBeatGrid(grid) {
    this.beatGrid = { ...this.beatGrid, ...grid };
  }

  snapTime(sec) {
    if (!this.beatGrid.snap || !this.beatGrid.beats?.length) return sec;
    let best = sec;
    let bestDist = 0.3;
    for (const b of this.beatGrid.beats) {
      const d = Math.abs(b - sec);
      if (d < bestDist) {
        bestDist = d;
        best = b;
      }
    }
    return best;
  }

  bindTimelineInteractions() {
    const clampViewStart = (v) => {
      const span = 1 / this.zoom;
      return Math.max(0, Math.min(Math.max(0, 1 - span), v));
    };

    const bindCanvas = (c) => {
      c.addEventListener(
        "wheel",
        (e) => {
          e.preventDefault();
          const span = 1 / this.zoom;
          // Shift+Wheel or horizontal trackpad swipe pans horizontally when zoomed in
          if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
            if (this.zoom > 1.01) {
              const rawDelta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
              const step = (rawDelta > 0 ? 1 : -1) * span * 0.14;
              this.viewStart = clampViewStart(this.viewStart + step);
            }
            return;
          }
          const anchor = this.xToNorm(c, e.clientX);
          const factor = e.deltaY < 0 ? 1.3 : 0.77;
          this.zoom = Math.max(1, Math.min(250, this.zoom * factor));
          const newSpan = 1 / this.zoom;
          const rect = c.getBoundingClientRect();
          const mouseFrac = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
          this.viewStart = clampViewStart(anchor - mouseFrac * newSpan);
        },
        { passive: false }
      );

      c.addEventListener("mousedown", (e) => {
        c.focus({ preventScroll: true });
        const dur = this.audio.getDuration();
        if (!dur) return;
        this.keySelectAnchorSec = null;
        const rect = c.getBoundingClientRect();
        const localY = e.clientY - rect.top;

        // Bottom 8px horizontal scrollbar strip when zoomed in
        if (this.zoom > 1.01 && localY >= rect.height - 9 && e.button === 0 && !e.shiftKey && !e.altKey) {
          e.preventDefault();
          this.isScrollbarDragging = true;
          this.panCanvas = c;
          const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
          this.viewStart = clampViewStart(frac - 0.5 / this.zoom);
          c.style.cursor = "grabbing";
          return;
        }

        // Alt+Drag or Middle-Mouse Drag -> Pan zoomed waveform
        if ((e.altKey && e.button === 0) || e.button === 1) {
          e.preventDefault();
          this.isPanning = true;
          this.panStartX = e.clientX;
          this.panStartView = this.viewStart;
          this.panCanvas = c;
          c.style.cursor = "grabbing";
          return;
        }

        if (e.button !== 0) return;
        const rawSec = this.xToNorm(c, e.clientX) * dur;
        const sec = this.snapTime(rawSec);
        if (e.shiftKey) {
          this.isDraggingLoop = true;
          this.dragAnchorNorm = sec / dur;
        } else {
          this.onSeek(sec);
        }
      });

      c.addEventListener("mousemove", (e) => {
        if (this.isPanning || this.isScrollbarDragging) return;
        const rect = c.getBoundingClientRect();
        const onBar = this.zoom > 1.01 && (e.clientY - rect.top) >= rect.height - 9;
        if ((e.altKey && this.zoom > 1.01) || onBar) {
          c.style.cursor = "grab";
        } else {
          c.style.cursor = "crosshair";
        }
      });

      // Pause-mode keyboard navigation when waveform has focus
      c.addEventListener("keydown", (e) => {
        const dur = this.audio.getDuration();
        if (!dur || this.audio.isPlaying) return;

        // Ctrl+ArrowDown: center waveform viewport on current playhead (only when zoomed in)
        if (e.ctrlKey && !e.altKey && !e.shiftKey && e.key === "ArrowDown") {
          if (this.zoom > 1.01) {
            e.preventDefault();
            const curNorm = this.audio.getCurrentTime() / dur;
            this.viewStart = clampViewStart(curNorm - 0.5 / this.zoom);
          }
          return;
        }

        // Ctrl+ArrowUp: move playhead to center of currently displayed waveform (only when zoomed in)
        if (e.ctrlKey && !e.altKey && !e.shiftKey && e.key === "ArrowUp") {
          if (this.zoom > 1.01) {
            e.preventDefault();
            const centerNorm = this.viewStart + 0.5 / this.zoom;
            const centerSec = Math.max(0, Math.min(dur, this.snapTime(centerNorm * dur)));
            this.keySelectAnchorSec = null;
            this.onSeek(centerSec);
          }
          return;
        }

        // ArrowLeft / ArrowRight (+ optional Shift to select): step by 1 visible grid section (or 1 beat if Snap is on)
        if (!e.ctrlKey && !e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
          e.preventDefault();
          const dir = e.key === "ArrowRight" ? 1 : -1;
          const curSec = this.audio.getCurrentTime();
          let nextSec;

          if (this.beatGrid.enabled && this.beatGrid.snap && this.beatGrid.beats?.length) {
            const beats = this.beatGrid.beats;
            if (dir > 0) {
              const found = beats.find((b) => b > curSec + 0.015);
              nextSec = found != null ? found : dur;
            } else {
              let found = 0;
              for (let i = beats.length - 1; i >= 0; i--) {
                if (beats[i] < curSec - 0.015) {
                  found = beats[i];
                  break;
                }
              }
              nextSec = found;
            }
          } else {
            const sectionSec = dur / (this.zoom * 16);
            nextSec = curSec + dir * sectionSec;
          }

          nextSec = Math.max(0, Math.min(dur, nextSec));

          if (e.shiftKey) {
            if (this.keySelectAnchorSec === null) {
              if (this.audio.loopEnabled && this.audio.loopEnd > this.audio.loopStart) {
                const distStart = Math.abs(curSec - this.audio.loopStart);
                const distEnd = Math.abs(curSec - this.audio.loopEnd);
                this.keySelectAnchorSec = distStart < distEnd ? this.audio.loopEnd : this.audio.loopStart;
              } else {
                this.keySelectAnchorSec = curSec;
              }
            }
            this.onSeek(nextSec);
            const a = Math.min(this.keySelectAnchorSec, nextSec);
            const b = Math.max(this.keySelectAnchorSec, nextSec);
            if (b - a > 0.01) {
              this.onLoopChanged(a, b);
            }
          } else {
            this.keySelectAnchorSec = null;
            this.onSeek(nextSec);
          }

          // Keep playhead inside visible zoomed viewport
          if (this.zoom > 1.01) {
            const span = 1 / this.zoom;
            const norm = nextSec / dur;
            if (norm < this.viewStart) {
              this.viewStart = clampViewStart(norm - span * 0.1);
            } else if (norm > this.viewStart + span) {
              this.viewStart = clampViewStart(norm - span * 0.9);
            }
          }
        }
      });
    };

    bindCanvas(this.masterCanvas);
    bindCanvas(this.dualCanvas);

    window.addEventListener("mousemove", (e) => {
      if (this.isPanning && this.panCanvas) {
        const rect = this.panCanvas.getBoundingClientRect();
        const deltaFrac = (e.clientX - this.panStartX) / Math.max(1, rect.width);
        const span = 1 / this.zoom;
        this.viewStart = clampViewStart(this.panStartView - deltaFrac * span);
        return;
      }
      if (this.isScrollbarDragging && this.panCanvas) {
        const rect = this.panCanvas.getBoundingClientRect();
        const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
        this.viewStart = clampViewStart(frac - 0.5 / this.zoom);
        return;
      }
      if (!this.isDraggingLoop) return;
      const dur = this.audio.getDuration();
      if (!dur) return;
      const curSec = this.snapTime(this.xToNorm(this.masterCanvas, e.clientX) * dur);
      const anchorSec = this.dragAnchorNorm * dur;
      const a = Math.min(anchorSec, curSec);
      const b = Math.max(anchorSec, curSec);
      if (b - a > 0.05) {
        this.onLoopChanged(a, b);
      }
    });

    window.addEventListener("mouseup", () => {
      this.isDraggingLoop = false;
      if (this.isPanning || this.isScrollbarDragging) {
        this.isPanning = false;
        this.isScrollbarDragging = false;
        if (this.panCanvas) {
          this.panCanvas.style.cursor = "crosshair";
          this.panCanvas = null;
        }
      }
    });
  }

  /**
   * Sample-accurate waveform renderer:
   * - At low zoom (zoom <= 1.8): ultra-fast precomputed peaks
   * - At higher zoom: reads directly from raw AudioBuffer samples per pixel -> ZERO stair-stepping!
   */
  drawSlotWaveform(ctx, slotObj, w, h, color, yTop, yHeight, alpha = 1.0) {
    if (!slotObj) return;
    const mid = yTop + yHeight / 2;
    const amp = yHeight * 0.46;
    const span = 1 / this.zoom;

    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = color;
    ctx.lineWidth = 1;

    if (slotObj.buffer && this.zoom > 1.8) {
      const ch0 = slotObj.buffer.getChannelData(0);
      const ch1 = slotObj.buffer.numberOfChannels > 1 ? slotObj.buffer.getChannelData(1) : ch0;
      const totalSamples = ch0.length;
      const startSample = Math.floor(this.viewStart * totalSamples);
      const endSample = Math.min(totalSamples, Math.ceil((this.viewStart + span) * totalSamples));
      const visibleSamples = Math.max(1, endSample - startSample);
      const samplesPerPx = visibleSamples / w;

      ctx.beginPath();
      if (samplesPerPx <= 2.5) {
        // Extreme zoom: smooth continuous polyline connecting raw samples
        for (let i = 0; i < visibleSamples; i++) {
          const sIdx = startSample + i;
          const v = 0.5 * (ch0[sIdx] + ch1[sIdx]);
          const x = (i / Math.max(1, visibleSamples - 1)) * w;
          const y = mid - v * amp;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
      } else {
        // Per-pixel exact min/max envelope from raw samples
        const stride = Math.max(1, Math.floor(samplesPerPx / 32));
        for (let x = 0; x < w; x++) {
          const s0 = startSample + Math.floor(x * samplesPerPx);
          const s1 = Math.min(totalSamples, startSample + Math.ceil((x + 1) * samplesPerPx));
          let mn = 1;
          let mx = -1;
          for (let s = s0; s < s1; s += stride) {
            const v = 0.5 * (ch0[s] + ch1[s]);
            if (v < mn) mn = v;
            if (v > mx) mx = v;
          }
          if (mn > mx) {
            mn = 0;
            mx = 0;
          }
          const y1 = mid - mx * amp;
          const y2 = mid - mn * amp;
          ctx.moveTo(x + 0.5, y1);
          ctx.lineTo(x + 0.5, Math.max(y1 + 1, y2));
        }
      }
      ctx.stroke();
      ctx.restore();
      return;
    }

    // Low zoom fast path using precomputed peaks
    const peaks = slotObj.peaks;
    if (!peaks) {
      ctx.restore();
      return;
    }
    const totalBuckets = peaks.length / 2;
    const startBucket = Math.floor(this.viewStart * totalBuckets);
    const endBucket = Math.min(totalBuckets, Math.ceil((this.viewStart + span) * totalBuckets));
    const count = Math.max(1, endBucket - startBucket);

    ctx.beginPath();
    for (let x = 0; x < w; x++) {
      const idx = startBucket + Math.floor((x / w) * count);
      if (idx < 0 || idx >= totalBuckets) continue;
      const mn = peaks[idx * 2];
      const mx = peaks[idx * 2 + 1];
      const y1 = mid - mx * amp;
      const y2 = mid - mn * amp;
      ctx.moveTo(x + 0.5, y1);
      ctx.lineTo(x + 0.5, Math.max(y1 + 1, y2));
    }
    ctx.stroke();
    ctx.restore();
  }

  drawSpectrogram(ctx, img, w, yTop, yHeight, label, accentColor) {
    if (!img) {
      ctx.fillStyle = this.getCssVar("--text-muted");
      ctx.font = "11px Consolas, monospace";
      ctx.textAlign = "center";
      ctx.fillText(
        `${label}: SPECTROGRAM NOT READY — CLICK [RUN X-RAY] IN SIDEBAR`,
        w / 2,
        yTop + yHeight / 2 + 4
      );
      return;
    }
    const span = 1 / this.zoom;
    const sx = this.viewStart * img.width;
    const sw = Math.max(1, span * img.width);
    ctx.drawImage(img, sx, 0, sw, img.height, 0, yTop, w, yHeight);

    // Subtle label badge
    ctx.fillStyle = "rgba(0,0,0,0.65)";
    ctx.fillRect(6, yTop + 4, 88, 16);
    ctx.fillStyle = accentColor;
    ctx.font = "10px Consolas, monospace";
    ctx.textAlign = "left";
    ctx.fillText(label, 10, yTop + 15);
  }

  drawGridAndCursor(ctx, w, h, dur, curTime) {
    const dim = this.getCssVar("--border-dim");
    const focus = this.getCssVar("--border-focus");
    const warn = this.getCssVar("--border-warn");
    const slotA = this.getCssVar("--slot-a");
    const slotR = this.getCssVar("--slot-r");

    if (dur > 0 && this.beatGrid.enabled && this.beatGrid.beats?.length) {
      // Draw real Beat Grid (downbeats every 4th beat highlighted)
      const beats = this.beatGrid.beats;
      for (let i = 0; i < beats.length; i++) {
        const x = this.normToX(beats[i] / dur, w);
        if (x < 0 || x > w) continue;
        const isBar = i % 4 === 0;
        ctx.strokeStyle = isBar ? slotA : dim;
        ctx.globalAlpha = isBar ? 0.32 : 0.2;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(Math.floor(x) + 0.5, 0);
        ctx.lineTo(Math.floor(x) + 0.5, h);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    } else {
      ctx.strokeStyle = dim;
      ctx.lineWidth = 1;
      ctx.globalAlpha = 0.4;
      for (let i = 1; i < 16; i++) {
        const x = Math.floor((i / 16) * w) + 0.5;
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, h);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }

    // Section markers ([Intro], [Drop], etc.)
    if (dur > 0 && this.beatGrid.markers?.length) {
      for (const mk of this.beatGrid.markers) {
        const x = this.normToX(mk.time / dur, w);
        if (x < -40 || x > w + 40) continue;
        ctx.strokeStyle = slotR;
        ctx.globalAlpha = 0.75;
        ctx.beginPath();
        ctx.moveTo(Math.floor(x) + 0.5, 0);
        ctx.lineTo(Math.floor(x) + 0.5, h);
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.fillStyle = "rgba(0,0,0,0.75)";
        ctx.fillRect(x + 2, 2, Math.max(36, mk.label.length * 6.5 + 8), 14);
        ctx.fillStyle = slotR;
        ctx.font = "10px Consolas, monospace";
        ctx.textAlign = "left";
        ctx.fillText(mk.label, x + 5, 12);
      }
    }

    if (dur > 0 && this.audio.loopEnabled && this.audio.loopEnd > this.audio.loopStart) {
      const x1 = this.normToX(this.audio.loopStart / dur, w);
      const x2 = this.normToX(this.audio.loopEnd / dur, w);
      ctx.fillStyle = warn;
      ctx.globalAlpha = 0.14;
      ctx.fillRect(x1, 0, Math.max(1, x2 - x1), h);
      ctx.globalAlpha = 0.85;
      ctx.strokeStyle = warn;
      ctx.beginPath();
      ctx.moveTo(x1, 0); ctx.lineTo(x1, h);
      ctx.moveTo(x2, 0); ctx.lineTo(x2, h);
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    if (dur > 0) {
      const px = this.normToX(curTime / dur, w);
      if (px >= 0 && px <= w) {
        ctx.strokeStyle = focus;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(px, 0);
        ctx.lineTo(px, h);
        ctx.stroke();
      }
    }

    // Horizontal viewport scrollbar indicator along the bottom edge when zoomed in
    if (this.zoom > 1.01) {
      const barH = 5;
      const barY = h - barH;
      const span = 1 / this.zoom;
      const thumbX = this.viewStart * w;
      const thumbW = Math.max(24, span * w);
      ctx.fillStyle = "rgba(0,0,0,0.65)";
      ctx.fillRect(0, barY, w, barH);
      ctx.fillStyle = slotA;
      ctx.globalAlpha = 0.78;
      ctx.fillRect(thumbX, barY + 1, Math.min(w - thumbX, thumbW), barH - 2);
      ctx.globalAlpha = 1;
    }
  }

  renderMasterTimeline(curTime) {
    const { w, h } = this.resizeCanvas(this.masterCanvas);
    const ctx = this.masterCanvas.getContext("2d");
    ctx.fillStyle = this.getCssVar("--scope-bg") || this.getCssVar("--bg-void");
    ctx.fillRect(0, 0, w, h);

    const dur = this.audio.getDuration();
    const slot = this.audio.activeSlot;
    const slotObj = this.audio.slots[slot]?.buffer ? this.audio.slots[slot] : this.audio.slots.A;
    const colorVar = slot === "B" ? "--slot-b" : slot === "R" ? "--slot-r" : "--slot-a";

    this.drawGridAndCursor(ctx, w, h, dur, curTime);
    if (slotObj?.buffer) {
      this.drawSlotWaveform(ctx, slotObj, w, h, this.getCssVar(colorVar), 0, h, 0.92);
    } else {
      ctx.fillStyle = this.getCssVar("--text-muted");
      ctx.font = "12px Consolas, monospace";
      ctx.textAlign = "center";
      ctx.fillText("DROP AUDIO FILE OR CLICK [+ IMPORT] TO LOAD SLOT A", w / 2, h / 2 + 4);
    }
  }

  renderDualWaveform(curTime) {
    if (!this.dualCanvas.offsetParent) return;
    const { w, h } = this.resizeCanvas(this.dualCanvas);
    const ctx = this.dualCanvas.getContext("2d");
    ctx.fillStyle = this.getCssVar("--bg-void");
    ctx.fillRect(0, 0, w, h);

    const dur = this.audio.getDuration();
    const colA = this.getCssVar("--slot-a");
    const colB = this.getCssVar("--slot-b");

    if (this.dualMode === "specA") {
      this.drawSpectrogram(ctx, this.spectrogramImgs.A, w, 0, h, "SLOT A SPEC", colA);
      this.drawGridAndCursor(ctx, w, h, dur, curTime);
      return;
    }

    if (this.dualMode === "specSplit") {
      const half = Math.floor(h / 2);
      this.drawSpectrogram(ctx, this.spectrogramImgs.A, w, 0, half, "SLOT A SPEC", colA);
      this.drawSpectrogram(ctx, this.spectrogramImgs.B, w, half, h - half, "SLOT B SPEC", colB);
      ctx.strokeStyle = this.getCssVar("--border-focus");
      ctx.beginPath();
      ctx.moveTo(0, half + 0.5);
      ctx.lineTo(w, half + 0.5);
      ctx.stroke();
      this.drawGridAndCursor(ctx, w, h, dur, curTime);
      return;
    }

    this.drawGridAndCursor(ctx, w, h, dur, curTime);
    if (this.dualMode === "overlay") {
      if (this.audio.slots.A.buffer) this.drawSlotWaveform(ctx, this.audio.slots.A, w, h, colA, 0, h, 0.78);
      if (this.audio.slots.B.buffer) this.drawSlotWaveform(ctx, this.audio.slots.B, w, h, colB, 0, h, 0.72);
    } else {
      const half = h / 2;
      ctx.strokeStyle = this.getCssVar("--border-dim");
      ctx.beginPath();
      ctx.moveTo(0, half);
      ctx.lineTo(w, half);
      ctx.stroke();
      if (this.audio.slots.A.buffer) this.drawSlotWaveform(ctx, this.audio.slots.A, w, h, colA, 0, half, 0.9);
      if (this.audio.slots.B.buffer) this.drawSlotWaveform(ctx, this.audio.slots.B, w, h, colB, half, half, 0.9);
    }
  }

  renderLiveXRay() {
    if (!this.bandsCanvas.offsetParent) return;
    const nodes = this.audio.nodes;
    const colA = this.getCssVar("--slot-a");
    const colB = this.getCssVar("--slot-b");
    const colOk = this.getCssVar("--status-ok");
    const colErr = this.getCssVar("--border-err");
    const bgVoid = this.getCssVar("--bg-void");
    const dim = this.getCssVar("--border-dim");
    const muted = this.getCssVar("--text-muted");
    const activeCol = this.audio.activeSlot === "B" ? colB : colA;

    // 1) 6-Band Energy Analyzer
    {
      const { w, h, dpr } = this.resizeCanvas(this.bandsCanvas);
      const ctx = this.bandsCanvas.getContext("2d");
      ctx.fillStyle = bgVoid;
      ctx.fillRect(0, 0, w, h);

      const energies = new Array(BANDS.length).fill(0);
      if (nodes.analyserFFT && this.audio.isPlaying) {
        const fft = new Uint8Array(nodes.analyserFFT.frequencyBinCount);
        nodes.analyserFFT.getByteFrequencyData(fft);
        const nyquist = this.audio.ctx.sampleRate / 2;
        BANDS.forEach((b, idx) => {
          const i1 = Math.max(0, Math.floor((b.min / nyquist) * fft.length));
          const i2 = Math.min(fft.length - 1, Math.ceil((b.max / nyquist) * fft.length));
          let sum = 0;
          for (let i = i1; i <= i2; i++) sum += fft[i];
          energies[idx] = sum / Math.max(1, i2 - i1 + 1) / 255;
        });
      }

      const pad = 10 * dpr;
      const barAreaH = h - 22 * dpr;
      const slotW = (w - pad * 2) / BANDS.length;
      const barW = slotW * 0.64;

      BANDS.forEach((b, idx) => {
        const x = pad + idx * slotW + (slotW - barW) / 2;
        const valH = Math.max(2 * dpr, energies[idx] * barAreaH);
        ctx.fillStyle = dim;
        ctx.globalAlpha = 0.25;
        ctx.fillRect(x, 6 * dpr, barW, barAreaH);
        ctx.globalAlpha = 0.9;
        ctx.fillStyle = activeCol;
        ctx.fillRect(x, 6 * dpr + (barAreaH - valH), barW, valH);
        ctx.globalAlpha = 1;
        ctx.fillStyle = muted;
        ctx.font = `${10 * dpr}px Consolas, monospace`;
        ctx.textAlign = "center";
        ctx.fillText(b.name, x + barW / 2, h - 4 * dpr);
      });
    }

    // 2) Goniometer + Phase Correlation
    let corr = 0;
    {
      const { w, h, dpr } = this.resizeCanvas(this.gonioCanvas);
      const ctx = this.gonioCanvas.getContext("2d");
      ctx.fillStyle = bgVoid;
      ctx.fillRect(0, 0, w, h);

      const cx = w / 2;
      const cy = h / 2;
      const r = Math.min(w, h) * 0.44;

      ctx.strokeStyle = dim;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.moveTo(cx - r, cy); ctx.lineTo(cx + r, cy);
      ctx.moveTo(cx, cy - r); ctx.lineTo(cx, cy + r);
      ctx.stroke();

      if (nodes.analyserL && nodes.analyserR && this.audio.isPlaying) {
        const len = nodes.analyserL.fftSize;
        const dataL = new Float32Array(len);
        const dataR = new Float32Array(len);
        nodes.analyserL.getFloatTimeDomainData(dataL);
        nodes.analyserR.getFloatTimeDomainData(dataR);

        let sumLR = 0;
        let sumL2 = 0;
        let sumR2 = 0;

        ctx.strokeStyle = activeCol;
        ctx.lineWidth = 1.2 * dpr;
        ctx.globalAlpha = 0.82;
        ctx.beginPath();
        for (let i = 0; i < len; i += 2) {
          const L = dataL[i];
          const R = dataR[i];
          sumLR += L * R;
          sumL2 += L * L;
          sumR2 += R * R;

          const x = cx + (L - R) * 0.707 * r * 1.4;
          const y = cy - (L + R) * 0.707 * r * 1.4;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
        ctx.globalAlpha = 1;

        const denom = Math.sqrt(sumL2 * sumR2);
        corr = denom > 1e-7 ? sumLR / denom : 0;
      }
    }

    // 3) Phase Correlation History
    {
      if (this.audio.isPlaying) {
        this.corrHistory.push(corr);
        if (this.corrHistory.length > 160) this.corrHistory.shift();
      }
      const { w, h, dpr } = this.resizeCanvas(this.corrCanvas);
      const ctx = this.corrCanvas.getContext("2d");
      ctx.fillStyle = bgVoid;
      ctx.fillRect(0, 0, w, h);

      const midY = h / 2;
      ctx.strokeStyle = dim;
      ctx.beginPath();
      ctx.moveTo(0, midY); ctx.lineTo(w, midY);
      ctx.stroke();

      ctx.strokeStyle = corr < 0 ? colErr : colOk;
      ctx.lineWidth = 1.5 * dpr;
      ctx.beginPath();
      this.corrHistory.forEach((v, i) => {
        const x = (i / (this.corrHistory.length - 1)) * w;
        const y = midY - v * (h * 0.42);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      const corrEl = document.getElementById("xrayCorr");
      const sign = corr >= 0 ? "+" : "";
      corrEl.innerHTML = `<span class="lbl">PHASE:</span> ${sign}${corr.toFixed(2)}`;
      corrEl.className = `inline-metric ${corr < 0 ? "err" : "ok"}`;
    }
  }

  tick() {
    const cur = this.audio.getCurrentTime();
    this.renderMasterTimeline(cur);
    this.renderDualWaveform(cur);
    this.renderLiveXRay();
    return cur;
  }
}
