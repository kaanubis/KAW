/**
 * KAW Contextual Help System:
 * 1. Smart dwell-timed hover balloons near cursor with clickable links to Help Panel
 * 2. Dynamic Help Panel (PANEL HELP):
 *    - Module ON/OFF visibility rule (OFF -> hidden from Studio)
 *    - Auto-follows focused panel / active tab unless FROZEN
 *    - Browser-like Back / Forward history (← / →)
 *    - Flexible layout modes: STACK | HALF (50%) | DOCK: RIGHT | DOCK: LEFT
 */

import { HELP_CATALOG, ID_TO_HELP_KEY, PANEL_TO_SECTION } from "./help_catalog.js";

export class HelpSystem {
  constructor() {
    this.sections = []; // [{ id, title, level, markdown }]
    this.sectionById = new Map();
    this.enabled = true;
    this.tooltipDelayMs = 700;
    this.frozen = false;
    this.layoutMode = localStorage.getItem("kaw_help_layout") || "stack"; // stack | half | right | left

    this.history = [];
    this.historyIdx = -1;

    this.dwellTimer = null;
    this.hideTimer = null;
    this.balloonHovered = false;
    this.activeTarget = null;
    this.lastMouse = { x: 0, y: 0 };

    this.balloonEl = document.getElementById("kawHelpBalloon");
    this.panelEl = document.querySelector('.kaw-panel[data-panel="p_help"]');
    this.contentEl = document.getElementById("helpPanelContent");
    this.selectEl = document.getElementById("helpSectionSelect");
    this.freezeBtn = document.getElementById("btnHelpFreeze");
    this.backBtn = document.getElementById("btnHelpBack");
    this.fwdBtn = document.getElementById("btnHelpFwd");
    this.layoutBtn = document.getElementById("btnHelpLayout");
  }

  escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");
  }

  /** Lightweight safe Markdown -> HTML renderer for USER_GUIDE.md sections */
  renderMarkdown(md) {
    const lines = String(md || "").split("\n");
    const out = [];
    let inList = false;
    let inTable = false;
    let inCode = false;

    const inline = (s) =>
      this.escapeHtml(s)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>");

    for (const raw of lines) {
      const line = raw.trimEnd();
      if (line.trim().startsWith("```")) {
        if (!inCode) {
          inCode = true;
          out.push(`<pre class="help-code">`);
        } else {
          inCode = false;
          out.push(`</pre>`);
        }
        continue;
      }
      if (inCode) {
        out.push(this.escapeHtml(line) + "\n");
        continue;
      }
      if (!line.trim()) {
        if (inList) { out.push("</ul>"); inList = false; }
        if (inTable) { out.push("</tbody></table>"); inTable = false; }
        continue;
      }
      // Markdown table row
      if (line.trim().startsWith("|") && line.trim().endsWith("|")) {
        const cells = line.trim().slice(1, -1).split("|").map((c) => c.trim());
        if (cells.every((c) => /^:?-+:?$/.test(c))) continue; // separator row
        if (!inTable) {
          if (inList) { out.push("</ul>"); inList = false; }
          inTable = true;
          out.push(`<table class="help-md-table"><tbody>`);
        }
        out.push(`<tr>${cells.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`);
        continue;
      }
      if (inTable) { out.push("</tbody></table>"); inTable = false; }

      const lm = line.match(/^\s*[-*•]\s+(.+)$/) || line.match(/^\s*\d+\.\s+(.+)$/);
      if (lm) {
        if (!inList) { out.push("<ul class='help-md-list'>"); inList = true; }
        out.push(`<li>${inline(lm[1])}</li>`);
        continue;
      }
      if (inList) { out.push("</ul>"); inList = false; }

      if (line.startsWith(">")) {
        out.push(`<div class="help-md-quote">${inline(line.replace(/^>\s*/, ""))}</div>`);
      } else {
        out.push(`<p class="help-md-p">${inline(line)}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    if (inTable) out.push("</tbody></table>");
    if (inCode) out.push("</pre>");
    return out.join("");
  }

  async init() {
    // Auto-tag known control IDs with data-help
    for (const [id, key] of Object.entries(ID_TO_HELP_KEY)) {
      const el = document.getElementById(id);
      if (el && !el.dataset.help) {
        el.dataset.help = key;
      }
    }

    await this.loadGuideAndConfig();
    this.bindBalloonEvents();
    this.bindPanelEvents();
    this.bindSettingsEvents();
    this.bindContextTracking();
    this.applyModuleVisibility();
    this.applyLayout(this.layoutMode, false);

    if (this.sections.length) {
      this.navigateToSection("studio", { pushHistory: true, force: true });
    }
  }

  async loadGuideAndConfig() {
    try {
      const res = await fetch("/api/docs/guide");
      if (!res.ok) return;
      const data = await res.json();
      this.sections = data.sections || [];
      this.sectionById.clear();
      for (const s of this.sections) {
        if (!this.sectionById.has(s.id)) {
          this.sectionById.set(s.id, s);
        }
      }
      const cfg = data.config || {};
      this.enabled = cfg.enabled !== false;
      this.tooltipDelayMs = Number.isFinite(cfg.tooltip_delay_ms) ? cfg.tooltip_delay_ms : 700;

      if (this.selectEl) {
        this.selectEl.innerHTML = this.sections
          .map((s) => `<option value="${this.escapeHtml(s.id)}">${this.escapeHtml(s.title)}</option>`)
          .join("");
      }
      this.syncSettingsControls();
    } catch (_) {}
  }

  syncSettingsControls() {
    const modBtn = document.getElementById("btnToggleHelpModule");
    if (modBtn) {
      modBtn.textContent = this.enabled ? "МОДУЛЬ ПОМОЩИ: ON" : "МОДУЛЬ ПОМОЩИ: OFF";
      modBtn.className = this.enabled ? "mini-btn a-on" : "mini-btn";
    }
    const delaySel = document.getElementById("cfgHelpDelayMs");
    if (delaySel) {
      delaySel.value = String(this.tooltipDelayMs);
    }
  }

  applyModuleVisibility() {
    if (this.panelEl) {
      this.panelEl.style.display = this.enabled ? "" : "none";
    }
    if (!this.enabled) {
      this.hideBalloon();
      document.getElementById("studioHelpDockRight")?.classList.remove("active");
      document.getElementById("studioHelpDockLeft")?.classList.remove("active");
      document.querySelector(".panels-stack")?.classList.remove("help-half-active");
    } else {
      this.applyLayout(this.layoutMode, false);
    }
    this.syncSettingsControls();
  }

  applyLayout(mode, save = true) {
    this.layoutMode = mode;
    if (save) {
      try { localStorage.setItem("kaw_help_layout", mode); } catch (_) {}
    }
    if (!this.panelEl || !this.enabled) return;

    const stack = document.querySelector(".panels-stack");
    const dockR = document.getElementById("studioHelpDockRight");
    const dockL = document.getElementById("studioHelpDockLeft");
    dockR?.classList.remove("active");
    dockL?.classList.remove("active");
    stack?.classList.remove("help-half-active");
    this.panelEl.classList.remove("is-help-half");

    if (mode === "right" && dockR) {
      this.panelEl.classList.remove("is-collapsed");
      this.panelEl.querySelector(".panel-toggle-glyph").textContent = "-";
      dockR.appendChild(this.panelEl);
      dockR.classList.add("active");
      if (this.layoutBtn) { this.layoutBtn.textContent = "DOCK: RIGHT"; this.layoutBtn.className = "menu-active"; }
    } else if (mode === "left" && dockL) {
      this.panelEl.classList.remove("is-collapsed");
      this.panelEl.querySelector(".panel-toggle-glyph").textContent = "-";
      dockL.appendChild(this.panelEl);
      dockL.classList.add("active");
      if (this.layoutBtn) { this.layoutBtn.textContent = "DOCK: LEFT"; this.layoutBtn.className = "menu-active"; }
    } else if (mode === "half" && stack) {
      stack.appendChild(this.panelEl);
      stack.classList.add("help-half-active");
      this.panelEl.classList.add("is-help-half");
      this.panelEl.classList.remove("is-collapsed");
      this.panelEl.querySelector(".panel-toggle-glyph").textContent = "-";
      if (this.layoutBtn) { this.layoutBtn.textContent = "HALF (50%)"; this.layoutBtn.className = "menu-active"; }
    } else if (stack) {
      stack.appendChild(this.panelEl);
      if (this.layoutBtn) { this.layoutBtn.textContent = "STACK"; this.layoutBtn.className = "menu-default"; }
    }
  }

  navigateToSection(sectionId, { pushHistory = true, force = false, highlightKey = null } = {}) {
    if (this.frozen && !force) return;
    const sec = this.sectionById.get(sectionId) || this.sections[0];
    if (!sec) return;

    if (pushHistory) {
      const cur = this.history[this.historyIdx];
      if (!cur || cur.sectionId !== sec.id || cur.highlightKey !== highlightKey) {
        this.history = this.history.slice(0, this.historyIdx + 1);
        this.history.push({ sectionId: sec.id, highlightKey });
        if (this.history.length > 40) this.history.shift();
        this.historyIdx = this.history.length - 1;
      }
    }
    this.renderSection(sec, highlightKey);
    this.updateNavButtons();
  }

  renderSection(sec, highlightKey = null) {
    if (this.selectEl) this.selectEl.value = sec.id;
    if (!this.contentEl) return;

    let html = "";
    if (highlightKey && HELP_CATALOG[highlightKey]) {
      const item = HELP_CATALOG[highlightKey];
      html += `
        <div class="help-highlight-card">
          <div style="font-weight:700;color:var(--slot-a);margin-bottom:3px;">✦ ${this.escapeHtml(item.title)}</div>
          <div>${this.escapeHtml(item.desc)}</div>
        </div>
      `;
    }
    html += `<div class="help-sec-heading">${this.escapeHtml(sec.title)}</div>`;
    html += this.renderMarkdown(sec.markdown);
    this.contentEl.innerHTML = html;
    this.contentEl.scrollTop = 0;
  }

  updateNavButtons() {
    if (this.backBtn) this.backBtn.disabled = this.historyIdx <= 0;
    if (this.fwdBtn) this.fwdBtn.disabled = this.historyIdx >= this.history.length - 1;
  }

  openFromBalloon(sectionId, helpKey) {
    this.hideBalloon();
    if (!this.enabled) return;
    // Switch to Studio tab if not currently there so PANEL HELP is visible
    const studioBtn = document.querySelector('.tab-nav-btn[data-tab="studio"]');
    if (studioBtn && !studioBtn.classList.contains("active")) {
      studioBtn.click();
    }
    if (this.panelEl) {
      this.panelEl.classList.remove("is-collapsed");
      const gl = this.panelEl.querySelector(".panel-toggle-glyph");
      if (gl) gl.textContent = "-";
      this.panelEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    this.navigateToSection(sectionId, { pushHistory: true, force: true, highlightKey: helpKey });
  }

  // --- Smart Dwell-Timed Hover Balloons ---
  showBalloon(helpKey, x, y) {
    if (!this.balloonEl || !this.enabled || this.tooltipDelayMs <= 0) return;
    const item = HELP_CATALOG[helpKey];
    if (!item) return;

    this.balloonEl.innerHTML = `
      <div class="help-balloon-title">${this.escapeHtml(item.title)}</div>
      <div class="help-balloon-desc">${this.escapeHtml(item.desc)}</div>
      <button type="button" class="help-balloon-link" data-sec="${this.escapeHtml(item.section)}" data-key="${this.escapeHtml(helpKey)}">
        📖 ${this.escapeHtml(item.sectionLabel || "Подробнее в справке")} ↗
      </button>
    `;
    this.balloonEl.querySelector(".help-balloon-link")?.addEventListener("click", (e) => {
      e.stopPropagation();
      this.openFromBalloon(item.section, helpKey);
    });

    this.balloonEl.classList.add("visible");
    // Position safely inside viewport
    const pad = 14;
    const rect = this.balloonEl.getBoundingClientRect();
    let left = x + 14;
    let top = y + 18;
    if (left + rect.width + pad > window.innerWidth) {
      left = Math.max(pad, x - rect.width - 14);
    }
    if (top + rect.height + pad > window.innerHeight) {
      top = Math.max(pad, y - rect.height - 14);
    }
    this.balloonEl.style.left = `${left}px`;
    this.balloonEl.style.top = `${top}px`;
  }

  hideBalloon() {
    clearTimeout(this.dwellTimer);
    clearTimeout(this.hideTimer);
    this.activeTarget = null;
    if (this.balloonEl) this.balloonEl.classList.remove("visible");
  }

  bindBalloonEvents() {
    if (!this.balloonEl) return;

    this.balloonEl.addEventListener("mouseenter", () => {
      this.balloonHovered = true;
      clearTimeout(this.hideTimer);
    });
    this.balloonEl.addEventListener("mouseleave", () => {
      this.balloonHovered = false;
      this.hideTimer = setTimeout(() => {
        if (!this.balloonHovered) this.hideBalloon();
      }, 220);
    });

    document.addEventListener("mousemove", (e) => {
      this.lastMouse.x = e.clientX;
      this.lastMouse.y = e.clientY;
      if (!this.enabled || this.tooltipDelayMs <= 0) return;

      const target = e.target?.closest?.("[data-help]");
      if (!target) {
        clearTimeout(this.dwellTimer);
        if (this.activeTarget && !this.balloonHovered && !this.balloonEl.contains(e.target)) {
          clearTimeout(this.hideTimer);
          this.hideTimer = setTimeout(() => {
            if (!this.balloonHovered) this.hideBalloon();
          }, 260);
        }
        return;
      }

      clearTimeout(this.hideTimer);
      if (target !== this.activeTarget) {
        this.activeTarget = target;
        clearTimeout(this.dwellTimer);
        const key = target.dataset.help;
        this.dwellTimer = setTimeout(() => {
          if (this.activeTarget === target) {
            this.showBalloon(key, this.lastMouse.x, this.lastMouse.y);
          }
        }, this.tooltipDelayMs);
      }
    });

    document.addEventListener("mousedown", (e) => {
      if (!this.balloonEl.contains(e.target)) {
        this.hideBalloon();
      }
    });
  }

  bindPanelEvents() {
    this.selectEl?.addEventListener("change", () => {
      this.navigateToSection(this.selectEl.value, { pushHistory: true, force: true });
    });

    this.freezeBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      this.frozen = !this.frozen;
      this.freezeBtn.className = this.frozen ? "menu-active warn-active" : "menu-default";
      this.freezeBtn.textContent = this.frozen ? "❄ FROZEN" : "❄ FREEZE";
    });

    this.backBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      if (this.historyIdx <= 0) return;
      this.historyIdx--;
      const entry = this.history[this.historyIdx];
      const sec = this.sectionById.get(entry.sectionId);
      if (sec) this.renderSection(sec, entry.highlightKey);
      this.updateNavButtons();
    });

    this.fwdBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      if (this.historyIdx >= this.history.length - 1) return;
      this.historyIdx++;
      const entry = this.history[this.historyIdx];
      const sec = this.sectionById.get(entry.sectionId);
      if (sec) this.renderSection(sec, entry.highlightKey);
      this.updateNavButtons();
    });

    this.layoutBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      const order = ["stack", "half", "right", "left"];
      const next = order[(order.indexOf(this.layoutMode) + 1) % order.length];
      this.applyLayout(next, true);
    });
  }

  bindContextTracking() {
    // Follow focused Studio panel automatically (unless frozen)
    document.querySelectorAll(".kaw-panel").forEach((panel) => {
      const pid = panel.dataset.panel;
      if (!pid || pid === "p_help") return;
      panel.addEventListener("mousedown", () => {
        if (!this.enabled || this.frozen) return;
        const secId = PANEL_TO_SECTION[pid];
        if (secId) this.navigateToSection(secId, { pushHistory: true });
      });
    });

    // Follow top tab switches
    document.querySelectorAll(".tab-nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!this.enabled || this.frozen) return;
        const t = btn.dataset.tab;
        if (t === "library") this.navigateToSection("library", { pushHistory: true });
        else if (t === "telegram") this.navigateToSection("telegram", { pushHistory: true });
      });
    });
  }

  bindSettingsEvents() {
    const saveCfg = async () => {
      await fetch("/api/help/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: this.enabled, tooltip_delay_ms: this.tooltipDelayMs }),
      });
    };

    document.getElementById("btnToggleHelpModule")?.addEventListener("click", async () => {
      this.enabled = !this.enabled;
      this.applyModuleVisibility();
      await saveCfg();
    });

    document.getElementById("cfgHelpDelayMs")?.addEventListener("change", async (e) => {
      this.tooltipDelayMs = parseInt(e.target.value, 10) || 0;
      if (this.tooltipDelayMs <= 0) this.hideBalloon();
      await saveCfg();
    });
  }
}
