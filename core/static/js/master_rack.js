/**
 * KAW Panel 05: 7-Stage Mastering Rack UI Controller
 */

export class MasterRack {
  constructor(callbacks) {
    this.cb = callbacks; // { getSlotA, getSlotB, getSlotR, getActiveSlotSha, getLoopRange }
    this.presets = {};
    this.recipe = null;
  }

  async init() {
    await this.refreshPresets();
    this.bindEvents();
  }

  async refreshPresets(selectKey = null) {
    const res = await fetch("/api/master/presets");
    if (!res.ok) return;
    const data = await res.json();
    this.presets = data.presets || {};

    const sel = document.getElementById("masterPresetSelect");
    const prev = selectKey || sel.value;
    sel.innerHTML = "";
    for (const [key, p] of Object.entries(this.presets)) {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = p.builtin === false ? `★ ${p.name}` : p.name;
      sel.appendChild(opt);
    }

    const chosen = prev && this.presets[prev] ? prev : Object.keys(this.presets)[0];
    if (chosen) {
      sel.value = chosen;
      this.loadPreset(chosen);
    }
  }

  loadPreset(key) {
    const p = this.presets[key];
    if (!p) return;
    this.recipe = structuredClone(p.recipe);
    document.getElementById("masterLabelInput").value = p.name.split("(")[0].trim();
    const delBtn = document.getElementById("btnDeleteMasterPreset");
    if (delBtn) delBtn.style.display = p.builtin === false ? "" : "none";
    this.syncInputsFromRecipe();
  }

  setModulePower(btnId, isActive) {
    const btn = document.getElementById(btnId);
    if (!btn) return;
    btn.dataset.active = isActive ? "1" : "0";
    btn.textContent = isActive ? "ON" : "OFF";
    btn.classList.toggle("is-off", !isActive);
    const card = btn.closest(".dsp-module");
    if (card) card.classList.toggle("is-off", !isActive);
  }

  isModuleBypassed(btnId) {
    const btn = document.getElementById(btnId);
    return btn ? btn.dataset.active !== "1" : false;
  }

  syncInputsFromRecipe() {
    if (!this.recipe) return;
    const r = this.recipe;
    const setVal = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.value = v;
      const lbl = document.getElementById(id + "Val");
      if (lbl) lbl.textContent = String(v);
    };

    this.setModulePower("mEqPower", !r.eq?.bypass);
    setVal("mHpfHz", r.eq?.hpf_hz ?? 26);
    setVal("mCut1Db", r.eq?.cut1_db ?? -1.2);
    setVal("mCut2Db", r.eq?.cut2_db ?? -1.0);
    setVal("mLowShelf", r.eq?.low_shelf_db ?? 0);
    setVal("mHighShelf", r.eq?.high_shelf_db ?? 0.8);

    this.setModulePower("mMsPower", !r.ms?.bypass);
    setVal("mBassMonoHz", r.ms?.bass_mono_hz ?? 115);
    setVal("mStereoWidth", r.ms?.stereo_width ?? 1.05);

    this.setModulePower("mMbPower", !r.multiband?.bypass);
    setVal("mMbLowRatio", r.multiband?.low_ratio ?? 1.8);
    setVal("mMbMidRatio", r.multiband?.mid_ratio ?? 1.6);
    setVal("mMbHighRatio", r.multiband?.high_ratio ?? 2.0);

    this.setModulePower("mGluePower", !r.glue?.bypass);
    setVal("mSatDrive", Math.round((r.glue?.sat_drive ?? 0.15) * 100));
    setVal("mGlueRatio", r.glue?.glue_ratio ?? 1.6);

    this.setModulePower("mRefPower", !r.reference?.bypass);
    setVal("mRefMix", r.reference?.ref_mix ?? 0);

    this.setModulePower("mLimPower", !r.limiter?.bypass);
    setVal("mTargetLufs", r.limiter?.target_lufs ?? -14.0);
    setVal("mCeilingDbtp", r.limiter?.ceiling_dbtp ?? -1.0);
    document.getElementById("mBitDepth").value = String(r.bit_depth ?? 24);
  }

  collectRecipe(regionMode = "full") {
    const num = (id) => parseFloat(document.getElementById(id).value);

    const recipe = {
      trim: { bypass: false, input_trim_db: 0.0 },
      eq: {
        bypass: this.isModuleBypassed("mEqPower"),
        hpf_hz: num("mHpfHz"),
        cut1_hz: 300,
        cut1_db: num("mCut1Db"),
        cut1_q: 2.0,
        cut2_hz: 4200,
        cut2_db: num("mCut2Db"),
        cut2_q: 2.5,
        low_shelf_db: num("mLowShelf"),
        high_shelf_db: num("mHighShelf"),
      },
      ms: {
        bypass: this.isModuleBypassed("mMsPower"),
        bass_mono_hz: num("mBassMonoHz"),
        stereo_width: num("mStereoWidth"),
      },
      multiband: {
        bypass: this.isModuleBypassed("mMbPower"),
        low_thresh_db: -18,
        low_ratio: num("mMbLowRatio"),
        mid_thresh_db: -18,
        mid_ratio: num("mMbMidRatio"),
        high_thresh_db: -20,
        high_ratio: num("mMbHighRatio"),
      },
      glue: {
        bypass: this.isModuleBypassed("mGluePower"),
        sat_drive: num("mSatDrive") / 100.0,
        glue_thresh_db: -14,
        glue_ratio: num("mGlueRatio"),
      },
      reference: {
        bypass: this.isModuleBypassed("mRefPower"),
        ref_mix: num("mRefMix"),
      },
      limiter: {
        bypass: this.isModuleBypassed("mLimPower"),
        target_lufs: num("mTargetLufs"),
        ceiling_dbtp: num("mCeilingDbtp"),
      },
      bit_depth: parseInt(document.getElementById("mBitDepth").value, 10),
      vst3_chain: typeof this.cb?.getVst3Chain === "function" ? this.cb.getVst3Chain() : [],
    };

    if (regionMode === "slice" || regionMode === "apply_in_place") {
      const lp = this.cb.getLoopRange();
      if (lp && lp.end > lp.start + 0.1) {
        recipe.loop_start = lp.start;
        recipe.loop_end = lp.end;
        recipe.region_mode = regionMode;
        recipe.crossfade_ms = parseFloat(document.getElementById("mCrossfadeMs")?.value || "40");
      }
    }
    return recipe;
  }

  async triggerRender(regionMode = "full") {
    const shaA = this.cb.getSlotA();
    if (!shaA) {
      alert("Сначала загрузите исходный трек в Слот A.");
      return;
    }
    const lp = this.cb.getLoopRange();
    if (regionMode === "apply_in_place" && (!lp || lp.end <= lp.start + 0.1)) {
      alert("Спочатку виділіть фрагмент на головному таймлайні (Shift + перетягування мишею).");
      return;
    }
    const labelBase = document.getElementById("masterLabelInput").value.trim() || "Master";
    let label = labelBase;
    if (regionMode === "slice") {
      label = `${labelBase} Loop`;
    } else if (regionMode === "apply_in_place") {
      const fmtSec = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
      label = `${labelBase} [${fmtSec(lp.start)}-${fmtSec(lp.end)}]`;
    }
    const recipe = this.collectRecipe(regionMode);
    const refSha = !recipe.reference.bypass && recipe.reference.ref_mix > 0 ? this.cb.getSlotR() : null;

    const statusEl = document.getElementById("masterStatusPill");
    statusEl.textContent = regionMode === "apply_in_place" ? "APPLYING REGION..." : "RENDERING...";
    statusEl.className = "panel-status-pill warn";

    const res = await fetch(`/api/assets/${encodeURIComponent(shaA)}/master`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ recipe, label, reference_sha256: refSha }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Master error" }));
      statusEl.textContent = "ERROR";
      statusEl.className = "panel-status-pill err";
      alert(err.detail);
    }
  }

  bindEvents() {
    document.getElementById("masterPresetSelect").addEventListener("change", (e) => {
      this.loadPreset(e.target.value);
    });

    // Power ON/OFF toggle buttons
    document.querySelectorAll("#panelMasterRack .mod-power-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextActive = btn.dataset.active !== "1";
        this.setModulePower(btn.id, nextActive);
      });
    });

    // Live value readout for all master sliders
    document.querySelectorAll('#panelMasterRack input[type="range"]').forEach((inp) => {
      inp.addEventListener("input", () => {
        const lbl = document.getElementById(inp.id + "Val");
        if (lbl) lbl.textContent = inp.value;
      });
    });

    document.getElementById("btnRenderMaster").addEventListener("click", () => this.triggerRender("full"));
    document.getElementById("btnPreviewLoopMaster").addEventListener("click", () => this.triggerRender("slice"));
    document.getElementById("btnApplySelectionMaster").addEventListener("click", () => this.triggerRender("apply_in_place"));

    document.getElementById("btnSaveMasterPreset")?.addEventListener("click", async () => {
      const suggested = document.getElementById("masterLabelInput")?.value.trim() || "My Preset";
      const name = prompt("Имя пресета (будет сохранён в ./presets/ и доступен в меню, Telegram-боте и CLI):", suggested);
      if (!name || !name.trim()) return;
      const recipe = this.collectRecipeFromUI();
      if (this.cb.getVst3Chain) {
        const chain = this.cb.getVst3Chain();
        if (chain && chain.length) recipe.vst3_chain = chain;
      }
      const res = await fetch("/api/master/presets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim(), recipe }),
      });
      if (res.ok) {
        const d = await res.json();
        await this.refreshPresets(d.preset?.id);
        window.dispatchEvent(new CustomEvent("kaw:presets-changed"));
      } else {
        const err = await res.json().catch(() => ({ detail: "Save preset failed" }));
        alert(err.detail);
      }
    });

    document.getElementById("btnDeleteMasterPreset")?.addEventListener("click", async () => {
      const sel = document.getElementById("masterPresetSelect");
      const pid = sel?.value;
      if (!pid || this.presets[pid]?.builtin !== false) return;
      if (!confirm(`Удалить пресет «${this.presets[pid].name}»?`)) return;
      const res = await fetch(`/api/master/presets/${encodeURIComponent(pid)}`, { method: "DELETE" });
      if (res.ok) {
        await this.refreshPresets();
        window.dispatchEvent(new CustomEvent("kaw:presets-changed"));
      }
    });

    document.querySelectorAll(".export-audio-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sha = this.cb.getActiveSlotSha();
        if (!sha) return alert("Нет активного трека для экспорта.");
        const fmt = btn.dataset.fmt;
        window.location.href = `/api/assets/${encodeURIComponent(sha)}/export?format=${encodeURIComponent(fmt)}`;
      });
    });
  }
}
