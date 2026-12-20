/**
 * KAW Mobile Companion Mode (<= 720px or /?mode=mobile)
 * - Strict per-track chronological project trees (no cross-track mixing)
 * - Filter toggles: Audio / Reports / Lyrics
 * - Clean tap-to-play (no confusing Slot A/B buttons in list; auto A/B compare in Player when tapping a render)
 */

function fmtMinSec(sec) {
  if (!Number.isFinite(sec) || sec < 0) sec = 0;
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export class MobileCompanion {
  constructor(audio, callbacks) {
    this.audio = audio;
    this.cb = callbacks; // { getAssets, getProjectTrees, assignSlot }
    this.isMobile = false;
    this.activeScreen = "library";
    this.selectedSha = null;
    this.cueEls = [];
    this.filters = { audio: true, report: true, lyrics: true };
  }

  init() {
    const params = new URLSearchParams(window.location.search);
    const forced = params.get("mode");
    const checkMode = () => {
      if (forced === "mobile") this.setMobile(true);
      else if (forced === "desktop") this.setMobile(false);
      else this.setMobile(window.innerWidth <= 720);
    };
    checkMode();
    window.addEventListener("resize", () => {
      if (!forced) checkMode();
    });
    this.bindEvents();
  }

  setMobile(flag) {
    this.isMobile = flag;
    document.body.classList.toggle("is-mobile-mode", flag);
    if (flag) {
      this.renderLibrary();
      this.renderPlayerState();
    }
  }

  updateActiveJobsBanner(jobs) {
    const el = document.getElementById("mobJobBanner");
    if (!el) return;
    const running = (jobs || []).filter((j) => j.status === "queued" || j.status === "running");
    if (!running.length) {
      el.classList.remove("visible");
      return;
    }
    const j = running[0];
    el.textContent = `ПК ОБРАБАТЫВАЕТ: ${j.task_type.toUpperCase()} (${j.progress ?? 0}%) — ${j.stage || ""}`;
    el.classList.add("visible");
  }

  switchScreen(name) {
    this.activeScreen = name;
    document.querySelectorAll(".mob-screen").forEach((s) => s.classList.toggle("active", s.id === `mob-${name}`));
    document.querySelectorAll(".mob-nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.screen === name));
    if (name === "reports") this.renderReport();
    if (name === "lyrics") this.renderLyrics();
  }

  renderLibrary() {
    const box = document.getElementById("mobLibraryList");
    if (!box) return;
    const projects = this.cb.getProjectTrees() || [];
    const q = (document.getElementById("mobSearch")?.value || "").trim().toLowerCase();

    if (!projects.length) {
      box.innerHTML = `<div style="color:var(--text-muted);padding:12px;">Библиотека пуста.</div>`;
      return;
    }

    box.innerHTML = "";
    for (const proj of projects) {
      const visibleEvents = (proj.events || []).filter((ev) => {
        if (!this.filters[ev.kind]) return false;
        if (!q) return true;
        return (
          proj.name.toLowerCase().includes(q) ||
          ev.title.toLowerCase().includes(q) ||
          (ev.subtitle || "").toLowerCase().includes(q)
        );
      });
      if (!visibleEvents.length) continue;

      const esc = (s) => String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
      const card = document.createElement("div");
      card.className = "mob-card";
      card.innerHTML = `<div style="font-size:11px;color:var(--slot-a);letter-spacing:0.08em;text-transform:uppercase;border-bottom:1px solid var(--border-dim);padding-bottom:4px;">📁 ${esc(proj.name)}</div>`;

      for (const ev of visibleEvents) {
        const row = document.createElement("div");
        const isRootAudio = ev.kind === "audio" && ev.role === "root";
        row.className = `mob-track-item${!isRootAudio ? " is-branch" : ""}${this.selectedSha === ev.sha256 && ev.kind === "audio" ? " selected" : ""}`;

        const icon =
          ev.kind === "audio"
            ? ev.role === "root"
              ? "♪"
              : "🎚"
            : ev.kind === "report"
            ? "📊"
            : "📝";

        row.innerHTML = `
          <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;">
            <div style="min-width:0;">
              <div style="font-size:13px;font-weight:500;word-break:break-word;">${icon} ${esc(ev.title)}</div>
              <div style="font-size:10px;color:var(--text-muted);margin-top:2px;">${esc(ev.subtitle || "")}</div>
            </div>
            ${
              ev.kind === "audio"
                ? `<a class="menu-default mob-dl-mp3" href="/api/assets/${encodeURIComponent(ev.sha256)}/export?format=mp3_320" style="padding:5px 8px;font-size:10px;text-decoration:none;flex-shrink:0;">↓ MP3</a>`
                : ""
            }
          </div>
        `;

        row.addEventListener("click", async (e) => {
          if (e.target.closest("a")) return;
          this.selectedSha = ev.sha256;

          if (ev.kind === "audio") {
            if (ev.role === "render" && ev.root_sha256 && ev.root_sha256 !== ev.sha256) {
              // Automatically pair Root Original -> A and Render -> B for effortless A/B compare in Player!
              await this.cb.assignSlot("A", ev.root_sha256);
              await this.cb.assignSlot("B", ev.sha256);
              this.audio.setActiveSlot("B");
            } else {
              await this.cb.assignSlot("A", ev.sha256);
              await this.cb.assignSlot("B", null);
              this.audio.setActiveSlot("A");
            }
            this.renderLibrary();
            this.renderPlayerState();
            this.switchScreen("player");
          } else if (ev.kind === "report") {
            this.switchScreen("reports");
          } else if (ev.kind === "lyrics") {
            await this.cb.assignSlot("A", ev.sha256);
            this.switchScreen("lyrics");
          }
        });

        card.appendChild(row);
      }
      box.appendChild(card);
    }
  }

  renderPlayerState() {
    const assets = this.cb.getAssets() || [];
    const aObj = assets.find((x) => x.sha256 === this.audio.slots.A.sha256);
    const bObj = assets.find((x) => x.sha256 === this.audio.slots.B.sha256);
    const activeObj = this.audio.activeSlot === "B" ? bObj || aObj : aObj;

    document.getElementById("mobNowPlaying").textContent = activeObj ? activeObj.display_name : "Выберите трек в Библиотеке";

    // Only show A/B compare buttons in Player when both Original and Render are loaded
    const hasCompare = Boolean(aObj && bObj);
    const btnA = document.getElementById("mobBtnSlotA");
    const btnB = document.getElementById("mobBtnSlotB");
    const btnLufs = document.getElementById("mobBtnLufs");
    if (btnA && btnB && btnLufs) {
      btnA.parentElement.style.display = hasCompare ? "grid" : "none";
      btnLufs.style.display = hasCompare ? "" : "none";
      btnA.textContent = "ОРИГИНАЛ";
      btnB.textContent = "РЕНДЕР";
      btnA.className = this.audio.activeSlot === "A" ? "menu-active mob-big-btn" : "menu-default mob-big-btn";
      btnB.className = this.audio.activeSlot === "B" ? "menu-active slot-b-active mob-big-btn" : "menu-default mob-big-btn";
      btnLufs.className = this.audio.loudnessMatch ? "menu-active mob-big-btn" : "menu-default mob-big-btn";
      btnLufs.textContent = `⚖ LUFS MATCH: ${this.audio.loudnessMatch ? "ON" : "OFF"}`;
    }
  }

  renderLyrics() {
    const box = document.getElementById("mobLyricsReader");
    if (!box) return;
    const sha = this.selectedSha || this.audio.slots.A.sha256;
    const a = (this.cb.getAssets() || []).find((x) => x.sha256 === sha);
    const text = a?.lyrics_text || "";
    this.cueEls = [];
    if (!text.trim()) {
      box.innerHTML = `<div style="color:var(--text-muted);">Лирика для этого трека не добавлена.</div>`;
      return;
    }

    box.innerHTML = "";
    const rangeRe = /\[(\d{1,2}):(\d{2})(?:\.(\d+))?\s*(?:->|-->|-)\s*(\d{1,2}):(\d{2})(?:\.(\d+))?\]/;
    const singleRe = /\[(\d{1,2}):(\d{2})(?:\.(\d+))?\]/;

    for (const line of text.split("\n")) {
      const div = document.createElement("div");
      div.className = "lyric-line";
      const rm = line.match(rangeRe);
      const sm = !rm ? line.match(singleRe) : null;
      if (rm) {
        const s = parseInt(rm[1], 10) * 60 + parseInt(rm[2], 10) + (rm[3] ? parseFloat("0." + rm[3]) : 0);
        const e = parseInt(rm[4], 10) * 60 + parseInt(rm[5], 10) + (rm[6] ? parseFloat("0." + rm[6]) : 0);
        div.classList.add("clickable");
        div.textContent = line.replace(rm[0], "").trim() || rm[0];
        div.addEventListener("click", () => this.audio.seek(s));
        this.cueEls.push({ start: s, end: e, el: div });
      } else if (sm) {
        const s = parseInt(sm[1], 10) * 60 + parseInt(sm[2], 10) + (sm[3] ? parseFloat("0." + sm[3]) : 0);
        div.classList.add("clickable");
        div.textContent = line.replace(sm[0], "").trim() || sm[0];
        div.addEventListener("click", () => this.audio.seek(s));
        this.cueEls.push({ start: s, end: s + 4.0, el: div });
      } else {
        div.textContent = line || " ";
      }
      box.appendChild(div);
    }
  }

  async renderReport() {
    const box = document.getElementById("mobReportBody");
    const sha = this.selectedSha || this.audio.slots[this.audio.activeSlot]?.sha256 || this.audio.slots.A.sha256;
    if (!sha) {
      box.innerHTML = `<div style="color:var(--text-muted);">Выберите трек или отчёт в Библиотеке.</div>`;
      return;
    }
    const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/xray`);
    const data = await res.json();
    const s = data.ready ? data.summary : {};
    const verdict = (s.verdict || []).map((v) => `<div>• ${v}</div>`).join("");
    box.innerHTML = `
      <div class="mob-kpi-grid">
        <div class="mob-kpi"><div class="lbl">Integrated LUFS</div><div class="val">${s.integrated_lufs ?? "--"}</div></div>
        <div class="mob-kpi"><div class="lbl">True Peak (4x)</div><div class="val" style="color:var(--slot-b)">${s.true_peak_dbtp ?? "--"} dBTP</div></div>
        <div class="mob-kpi"><div class="lbl">Crest Factor</div><div class="val">${s.crest_factor_db ?? "--"} dB</div></div>
        <div class="mob-kpi"><div class="lbl">BPM / Key</div><div class="val">${s.bpm ?? "--"} · ${s.key ?? "--"}</div></div>
      </div>
      ${verdict ? `<div class="mob-card"><div style="font-size:10px;color:var(--text-muted);">TECHNICAL VERDICT</div>${verdict}</div>` : ""}
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <a class="menu-active mob-big-btn" style="text-decoration:none;flex:1;text-align:center;" target="_blank" href="/api/assets/${encodeURIComponent(sha)}/report?format=html&inline=true">ОТКРЫТЬ .HTML ОТЧЁТ</a>
        <a class="menu-default mob-big-btn" style="text-decoration:none;text-align:center;" href="/api/assets/${encodeURIComponent(sha)}/report?format=md">↓ .MD</a>
      </div>
    `;
  }

  tick(curSec) {
    if (!this.isMobile) return;
    const dur = this.audio.getDuration() || 0;
    document.getElementById("mobTimeCur").textContent = fmtMinSec(curSec);
    document.getElementById("mobTimeDur").textContent = fmtMinSec(dur);
    const seek = document.getElementById("mobSeekRange");
    if (seek && dur > 0 && document.activeElement !== seek) {
      seek.value = String((curSec / dur) * 1000);
    }
    const playBtn = document.getElementById("mobBtnPlay");
    if (playBtn) {
      playBtn.textContent = this.audio.isPlaying ? "⏸" : "▶";
      playBtn.className = this.audio.isPlaying ? "menu-active mob-play-btn" : "menu-default mob-play-btn";
    }
    if (this.autoScrollLyrics === undefined) this.autoScrollLyrics = true;
    for (const c of this.cueEls) {
      const isNow = curSec >= c.start && curSec <= c.end;
      c.el.classList.toggle("is-now-singing", isNow);
      if (isNow && this.autoScrollLyrics && this.lastActiveCueEl !== c.el) {
        this.lastActiveCueEl = c.el;
        c.el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }
  }

  bindEvents() {
    document.querySelectorAll(".mob-nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => this.switchScreen(btn.dataset.screen));
    });
    document.getElementById("mobSearch")?.addEventListener("input", () => this.renderLibrary());
    document.getElementById("mobBtnDesktop")?.addEventListener("click", () => {
      document.body.classList.add("force-desktop");
      this.setMobile(false);
    });
    document.getElementById("mobBtnTheme")?.addEventListener("click", () => {
      const sel = document.getElementById("themeSelect");
      if (!sel || sel.options.length < 2) return;
      sel.selectedIndex = (sel.selectedIndex + 1) % sel.options.length;
      sel.dispatchEvent(new Event("change"));
    });
    document.getElementById("mobBtnBack10")?.addEventListener("click", () => {
      const cur = this.audio.getCurrentTime();
      this.audio.seek(Math.max(0, cur - 10));
    });
    document.getElementById("mobBtnFwd10")?.addEventListener("click", () => {
      const cur = this.audio.getCurrentTime();
      const dur = this.audio.getDuration() || cur;
      this.audio.seek(Math.min(dur, cur + 10));
    });
    document.getElementById("mobBtnLyricsAutoScroll")?.addEventListener("click", (e) => {
      this.autoScrollLyrics = !this.autoScrollLyrics;
      e.target.textContent = this.autoScrollLyrics ? "AUTO-SCROLL: ON" : "AUTO-SCROLL: OFF";
      e.target.className = this.autoScrollLyrics ? "menu-active" : "menu-default";
    });

    const bindFlt = (id, key) => {
      document.getElementById(id)?.addEventListener("click", (e) => {
        this.filters[key] = !this.filters[key];
        e.target.className = this.filters[key] ? "menu-active" : "menu-default";
        this.renderLibrary();
      });
    };
    bindFlt("mobFltAudio", "audio");
    bindFlt("mobFltReport", "report");
    bindFlt("mobFltLyrics", "lyrics");

    document.getElementById("mobBtnPlay")?.addEventListener("click", () => {
      if (this.audio.isPlaying) this.audio.pause();
      else this.audio.play();
    });
    document.getElementById("mobSeekRange")?.addEventListener("input", (e) => {
      const dur = this.audio.getDuration();
      if (dur > 0) this.audio.seek((parseFloat(e.target.value) / 1000) * dur);
    });
    document.getElementById("mobBtnSlotA")?.addEventListener("click", () => {
      this.audio.setActiveSlot("A");
      this.renderPlayerState();
    });
    document.getElementById("mobBtnSlotB")?.addEventListener("click", () => {
      this.audio.setActiveSlot("B");
      this.renderPlayerState();
    });
    document.getElementById("mobBtnLufs")?.addEventListener("click", () => {
      this.audio.setLoudnessMatch(!this.audio.loudnessMatch);
      this.renderPlayerState();
    });
    document.getElementById("mobLyricsSize")?.addEventListener("input", (e) => {
      document.getElementById("mobLyricsReader").style.fontSize = `${e.target.value}px`;
    });
  }
}
