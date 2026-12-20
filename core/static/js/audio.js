/**
 * KAW Web Audio Engine
 * - Sample-accurate synchronized A / B / R playback
 * - Loudness-Matched switching (estimated integrated RMS/LUFS)
 * - Audit Filters (SUB / MID / HIGH + MONO CHECK)
 * - Monitor Volume + DIM (-18 dB)
 * - Live L/R AnalyserNodes for Goniometer, Phase Correlation & 6-Band RTA
 */

export class AudioEngine {
  constructor() {
    this.ctx = null;
    this.slots = {
      A: { sha256: null, buffer: null, lufs: null, peaks: null },
      B: { sha256: null, buffer: null, lufs: null, peaks: null },
      R: { sha256: null, buffer: null, lufs: null, peaks: null },
    };
    this.activeSlot = "A";
    this.loudnessMatch = true;
    this.auditFilter = "none"; // none | sub | mid | high
    this.monoCheck = false;
    this.dimActive = false;
    this.monitorVolume = 0.85;

    this.isPlaying = false;
    this.startCtxTime = 0;
    this.pauseOffset = 0;
    this.loopEnabled = false;
    this.loopStart = 0;
    this.loopEnd = 0;

    this.sources = { A: null, B: null, R: null };
    this.slotGains = { A: null, B: null, R: null };
    this.nodes = {};
  }

  ensureContext() {
    if (this.ctx) {
      if (this.ctx.state === "suspended") this.ctx.resume();
      return;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    this.ctx = new AC();

    // Slot gains -> sumBus -> filterChain -> stereo/mono matrix -> analysers -> masterGain -> destination
    const sumBus = this.ctx.createGain();

    for (const s of ["A", "B", "R"]) {
      const g = this.ctx.createGain();
      g.gain.value = s === this.activeSlot ? 1 : 0;
      g.connect(sumBus);
      this.slotGains[s] = g;
    }

    // Audit filters
    const filterLP = this.ctx.createBiquadFilter();
    filterLP.type = "lowpass";
    filterLP.frequency.value = 22000;

    const filterHP = this.ctx.createBiquadFilter();
    filterHP.type = "highpass";
    filterHP.frequency.value = 10;

    // Stereo / Mono matrix
    const splitter = this.ctx.createChannelSplitter(2);
    const merger = this.ctx.createChannelMerger(2);

    const gLL = this.ctx.createGain();
    const gRR = this.ctx.createGain();
    const gLR = this.ctx.createGain();
    const gRL = this.ctx.createGain();
    gLL.gain.value = 1;
    gRR.gain.value = 1;
    gLR.gain.value = 0;
    gRL.gain.value = 0;

    splitter.connect(gLL, 0);
    splitter.connect(gLR, 0);
    splitter.connect(gRL, 1);
    splitter.connect(gRR, 1);

    gLL.connect(merger, 0, 0);
    gRL.connect(merger, 0, 0);
    gLR.connect(merger, 0, 1);
    gRR.connect(merger, 0, 1);

    // Analysers (after matrix so MONO & Audit Filters are visible on Goniometer & RTA!)
    const postSplit = this.ctx.createChannelSplitter(2);
    const analyserL = this.ctx.createAnalyser();
    const analyserR = this.ctx.createAnalyser();
    const analyserFFT = this.ctx.createAnalyser();
    analyserL.fftSize = 1024;
    analyserR.fftSize = 1024;
    analyserFFT.fftSize = 2048;
    analyserFFT.smoothingTimeConstant = 0.78;

    const masterGain = this.ctx.createGain();
    masterGain.gain.value = this.monitorVolume;

    sumBus.connect(filterHP);
    filterHP.connect(filterLP);
    filterLP.connect(splitter);
    merger.connect(postSplit);
    postSplit.connect(analyserL, 0);
    postSplit.connect(analyserR, 1);
    merger.connect(analyserFFT);
    merger.connect(masterGain);
    masterGain.connect(this.ctx.destination);

    this.nodes = {
      sumBus,
      filterHP,
      filterLP,
      gLL,
      gRR,
      gLR,
      gRL,
      analyserL,
      analyserR,
      analyserFFT,
      masterGain,
    };
    this.applyAuditNodes();
    this.applyMonitorGain();
  }

  async loadSlot(slotName, sha256) {
    this.ensureContext();
    if (!sha256) {
      this.slots[slotName] = { sha256: null, buffer: null, lufs: null, peaks: null };
      if (this.isPlaying) this.restartFrom(this.getCurrentTime());
      return null;
    }
    const res = await fetch(`/api/audio/${encodeURIComponent(sha256)}`);
    if (!res.ok) throw new Error(`Failed to fetch audio ${sha256}`);
    const arr = await res.arrayBuffer();
    const buffer = await this.ctx.decodeAudioData(arr);
    const lufs = this.estimateIntegratedLUFS(buffer);
    const peaks = this.computePeaks(buffer, 2400);

    this.slots[slotName] = { sha256, buffer, lufs, peaks };
    if (this.loopEnd <= 0 || this.loopEnd > this.getDuration()) {
      this.loopStart = 0;
      this.loopEnd = this.getDuration();
    }
    this.updateSlotGains();
    if (this.isPlaying) this.restartFrom(this.getCurrentTime());
    return this.slots[slotName];
  }

  estimateIntegratedLUFS(buffer) {
    // Fast client-side integrated RMS approximation (dBFS ~ LUFS) for immediate Loudness Match
    const ch0 = buffer.getChannelData(0);
    const ch1 = buffer.numberOfChannels > 1 ? buffer.getChannelData(1) : ch0;
    const step = Math.max(1, Math.floor(ch0.length / 200000));
    let sumSq = 0;
    let count = 0;
    for (let i = 0; i < ch0.length; i += step) {
      const s = 0.5 * (ch0[i] * ch0[i] + ch1[i] * ch1[i]);
      if (s > 1e-7) {
        sumSq += s;
        count++;
      }
    }
    if (count === 0) return -60.0;
    const rms = Math.sqrt(sumSq / count);
    return 20 * Math.log10(Math.max(rms, 1e-6)) - 0.691;
  }

  computePeaks(buffer, buckets) {
    const ch0 = buffer.getChannelData(0);
    const ch1 = buffer.numberOfChannels > 1 ? buffer.getChannelData(1) : ch0;
    const len = ch0.length;
    const blockSize = Math.max(1, Math.floor(len / buckets));
    const peaks = new Float32Array(buckets * 2);
    for (let b = 0; b < buckets; b++) {
      const start = b * blockSize;
      const end = Math.min(len, start + blockSize);
      let mn = 1;
      let mx = -1;
      const stride = Math.max(1, Math.floor((end - start) / 64));
      for (let i = start; i < end; i += stride) {
        const v = 0.5 * (ch0[i] + ch1[i]);
        if (v < mn) mn = v;
        if (v > mx) mx = v;
      }
      peaks[b * 2] = mn;
      peaks[b * 2 + 1] = mx;
    }
    return peaks;
  }

  getDuration() {
    return (
      this.slots[this.activeSlot]?.buffer?.duration ||
      this.slots.A.buffer?.duration ||
      this.slots.B.buffer?.duration ||
      this.slots.R.buffer?.duration ||
      0
    );
  }

  getCurrentTime() {
    const dur = this.getDuration();
    if (!dur) return 0;
    if (!this.isPlaying) return Math.min(this.pauseOffset, dur);
    let t = this.pauseOffset + (this.ctx.currentTime - this.startCtxTime);
    if (this.loopEnabled && this.loopEnd > this.loopStart + 0.05) {
      const span = this.loopEnd - this.loopStart;
      if (t >= this.loopEnd) {
        t = this.loopStart + ((t - this.loopStart) % span);
      }
    } else if (t >= dur) {
      this.stop();
      return 0;
    }
    return t;
  }

  getCompensationDb(slotName) {
    if (!this.loudnessMatch) return 0;
    const refLufs = this.slots.A.lufs;
    const targetLufs = this.slots[slotName]?.lufs;
    if (refLufs == null || targetLufs == null || slotName === "A") return 0;
    // Match target slot loudness to Slot A (clamped to +-18 dB for safety)
    return Math.max(-18, Math.min(18, refLufs - targetLufs));
  }

  updateSlotGains() {
    if (!this.ctx) return;
    const now = this.ctx.currentTime;
    for (const s of ["A", "B", "R"]) {
      const g = this.slotGains[s];
      if (!g) continue;
      if (s === this.activeSlot) {
        const compDb = this.getCompensationDb(s);
        const lin = Math.pow(10, compDb / 20);
        g.gain.setTargetAtTime(lin, now, 0.005);
      } else {
        g.gain.setTargetAtTime(0, now, 0.005);
      }
    }
  }

  setActiveSlot(slotName) {
    this.activeSlot = slotName;
    this.updateSlotGains();
  }

  setLoudnessMatch(enabled) {
    this.loudnessMatch = enabled;
    this.updateSlotGains();
  }

  setAuditFilter(mode) {
    this.auditFilter = mode;
    this.applyAuditNodes();
  }

  setMonoCheck(enabled) {
    this.monoCheck = enabled;
    this.applyAuditNodes();
  }

  setMonitorVolume(val) {
    this.monitorVolume = val;
    this.applyMonitorGain();
  }

  setDim(enabled) {
    this.dimActive = enabled;
    this.applyMonitorGain();
  }

  applyMonitorGain() {
    if (!this.ctx || !this.nodes.masterGain) return;
    const dimMul = this.dimActive ? 0.125 : 1.0; // -18 dB
    this.nodes.masterGain.gain.setTargetAtTime(this.monitorVolume * dimMul, this.ctx.currentTime, 0.01);
  }

  applyAuditNodes() {
    if (!this.ctx || !this.nodes.filterHP) return;
    const now = this.ctx.currentTime;
    if (this.auditFilter === "sub") {
      this.nodes.filterHP.frequency.setTargetAtTime(10, now, 0.01);
      this.nodes.filterLP.frequency.setTargetAtTime(250, now, 0.01);
    } else if (this.auditFilter === "mid") {
      this.nodes.filterHP.frequency.setTargetAtTime(250, now, 0.01);
      this.nodes.filterLP.frequency.setTargetAtTime(3500, now, 0.01);
    } else if (this.auditFilter === "high") {
      this.nodes.filterHP.frequency.setTargetAtTime(3500, now, 0.01);
      this.nodes.filterLP.frequency.setTargetAtTime(22000, now, 0.01);
    } else {
      this.nodes.filterHP.frequency.setTargetAtTime(10, now, 0.01);
      this.nodes.filterLP.frequency.setTargetAtTime(22000, now, 0.01);
    }

    if (this.monoCheck) {
      this.nodes.gLL.gain.setTargetAtTime(0.5, now, 0.01);
      this.nodes.gRR.gain.setTargetAtTime(0.5, now, 0.01);
      this.nodes.gLR.gain.setTargetAtTime(0.5, now, 0.01);
      this.nodes.gRL.gain.setTargetAtTime(0.5, now, 0.01);
    } else {
      this.nodes.gLL.gain.setTargetAtTime(1, now, 0.01);
      this.nodes.gRR.gain.setTargetAtTime(1, now, 0.01);
      this.nodes.gLR.gain.setTargetAtTime(0, now, 0.01);
      this.nodes.gRL.gain.setTargetAtTime(0, now, 0.01);
    }
  }

  _stopSources() {
    for (const s of ["A", "B", "R"]) {
      if (this.sources[s]) {
        try {
          this.sources[s].stop();
          this.sources[s].disconnect();
        } catch (_) {}
        this.sources[s] = null;
      }
    }
  }

  play() {
    if (!this.getDuration()) return;
    this.ensureContext();
    this._stopSources();
    this.updateSlotGains();

    const offset = Math.max(0, Math.min(this.pauseOffset, this.getDuration() - 0.01));
    const startAt = this.ctx.currentTime + 0.015;
    const useLoop = this.loopEnabled && this.loopEnd > this.loopStart + 0.05;

    for (const s of ["A", "B", "R"]) {
      const buf = this.slots[s].buffer;
      if (!buf) continue;
      const src = this.ctx.createBufferSource();
      src.buffer = buf;
      if (useLoop) {
        src.loop = true;
        src.loopStart = Math.min(this.loopStart, buf.duration);
        src.loopEnd = Math.min(this.loopEnd, buf.duration);
      }
      src.connect(this.slotGains[s]);
      src.start(startAt, Math.min(offset, Math.max(0, buf.duration - 0.01)));
      this.sources[s] = src;
    }

    this.startCtxTime = startAt;
    this.pauseOffset = offset;
    this.isPlaying = true;
  }

  pause() {
    if (!this.isPlaying) return;
    this.pauseOffset = this.getCurrentTime();
    this._stopSources();
    this.isPlaying = false;
  }

  stop() {
    this._stopSources();
    this.isPlaying = false;
    this.pauseOffset = this.loopEnabled ? this.loopStart : 0;
  }

  seek(sec) {
    const dur = this.getDuration();
    if (!dur) return;
    const clamped = Math.max(0, Math.min(sec, dur));
    this.pauseOffset = clamped;
    if (this.isPlaying) {
      this.play();
    }
  }

  restartFrom(sec) {
    this.pauseOffset = sec;
    if (this.isPlaying) this.play();
  }

  setLoop(enabled, start = null, end = null) {
    this.loopEnabled = enabled;
    if (start !== null && end !== null && end > start + 0.05) {
      this.loopStart = start;
      this.loopEnd = end;
    }
    if (this.isPlaying) {
      this.restartFrom(this.getCurrentTime());
    }
  }
}
