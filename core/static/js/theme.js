/**
 * KAW Theme Engine & Live Preview Sandbox
 */

const SEMANTIC_CLASSES = [
  "menu-default",
  "menu-active",
  "menu-disabled",
  "panel-header",
  "inline-metric",
];

const FONT_OPTIONS = [
  "'JetBrains Mono', 'IBM Plex Mono', Consolas, monospace",
  "'IBM Plex Mono', 'JetBrains Mono', Consolas, monospace",
  "'Segoe UI', Inter, system-ui, sans-serif",
  "Consolas, monospace",
];

export class ThemeManager {
  constructor(onThemeApplied) {
    this.onThemeApplied = onThemeApplied || (() => {});
    this.savedTheme = null;
    this.workingTheme = null;
    this.themesList = [];
  }

  async init() {
    const res = await fetch("/api/themes");
    const data = await res.json();
    this.themesList = data.themes || [];
    this.savedTheme = structuredClone(data.active);
    this.workingTheme = structuredClone(data.active);
    this.apply(this.workingTheme);
    this.renderControls();
    this.bindEvents();
  }

  apply(theme) {
    if (!theme) return;
    const root = document.documentElement;
    root.style.colorScheme = theme.color_scheme === "light" ? "light" : "dark";
    root.style.setProperty("--scope-bg", theme.vars?.["--scope-bg"] || theme.vars?.["--bg-void"] || "#000000");
    root.style.setProperty("--code-bg", theme.vars?.["--code-bg"] || theme.vars?.["--bg-void"] || "#05070A");

    for (const [k, v] of Object.entries(theme.vars || {})) {
      root.style.setProperty(k, v);
    }

    for (const cls of SEMANTIC_CLASSES) {
      const cfg = theme.classes?.[cls];
      if (!cfg) continue;
      root.style.setProperty(`--cls-${cls}-color`, cfg.color);
      root.style.setProperty(`--cls-${cls}-bg`, cfg.bg);
      root.style.setProperty(`--cls-${cls}-border`, cfg.border);
      root.style.setProperty(`--cls-${cls}-font`, cfg.font);
      root.style.setProperty(`--cls-${cls}-weight`, cfg.weight);
      root.style.setProperty(`--cls-${cls}-size`, cfg.size);
    }

    const eff = theme.effects || {};
    document.body.classList.toggle("crt-scanlines", Boolean(eff.crt_scanlines));
    document.body.classList.toggle("crt-vignette", Boolean(eff.crt_vignette));
    document.body.classList.toggle("phosphor-glow", Boolean(eff.phosphor_glow));

    this.onThemeApplied(theme);
  }

  renderControls() {
    const pop = document.getElementById("themePopover");
    if (pop) {
      pop.innerHTML = "";
      for (const t of this.themesList) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `theme-pop-item${t.name === this.workingTheme?.name ? " active" : ""}`;
        btn.textContent = `${t.name}${t.readonly ? " [RO]" : ""}`;
        btn.addEventListener("click", async () => {
          pop.classList.remove("open");
          await this.selectThemeFile(t.filename);
        });
        pop.appendChild(btn);
      }
    }

    // Effects checkboxes
    const eff = this.workingTheme?.effects || {};
    document.getElementById("chkScanlines").checked = Boolean(eff.crt_scanlines);
    document.getElementById("chkVignette").checked = Boolean(eff.crt_vignette);
    document.getElementById("chkGlow").checked = Boolean(eff.phosphor_glow);

    // Base vars pickers
    document.querySelectorAll('#themeSandbox input[type="color"][data-var]').forEach((inp) => {
      const varName = inp.dataset.var;
      const val = this.workingTheme?.vars?.[varName];
      if (val && val.startsWith("#")) inp.value = val;
    });

    // Semantic classes table
    const tbody = document.getElementById("themeClassesBody");
    tbody.innerHTML = "";
    const esc = (s) => String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
    for (const cls of SEMANTIC_CLASSES) {
      const cfg = this.workingTheme?.classes?.[cls] || {};
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><code>.${esc(cls)}</code></td>
        <td><input type="color" data-cls="${esc(cls)}" data-prop="color" value="${esc(cfg.color || "#ffffff")}" /></td>
        <td><input type="color" data-cls="${esc(cls)}" data-prop="bg" value="${esc(cfg.bg || "#000000")}" /></td>
        <td><input type="color" data-cls="${esc(cls)}" data-prop="border" value="${esc(cfg.border || "#333333")}" /></td>
        <td>
          <select class="kaw-select" data-cls="${esc(cls)}" data-prop="font">
            ${FONT_OPTIONS.map((f) => `<option value="${esc(f)}" ${cfg.font === f ? "selected" : ""}>${esc(f.split(",")[0].replace(/'/g, ""))}</option>`).join("")}
          </select>
        </td>
        <td>
          <select class="kaw-select" data-cls="${esc(cls)}" data-prop="weight">
            ${["200", "300", "400", "500", "600"].map((w) => `<option value="${w}" ${String(cfg.weight) === w ? "selected" : ""}>${w}</option>`).join("")}
          </select>
        </td>
        <td>
          <input class="kaw-input" style="width:52px" data-cls="${esc(cls)}" data-prop="size" value="${esc(cfg.size || "11px")}" />
        </td>
      `;
      tbody.appendChild(tr);
    }
  }

  async selectThemeFile(fname) {
    const res = await fetch(`/api/themes/${encodeURIComponent(fname)}`);
    if (!res.ok) return;
    const loaded = await res.json();
    this.workingTheme = structuredClone(loaded);
    this.apply(this.workingTheme);
    this.renderControls();
    await fetch("/api/themes/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename: "user_default.json", theme: this.workingTheme }),
    });
    this.savedTheme = structuredClone(this.workingTheme);
  }

  bindEvents() {
    const sandbox = document.getElementById("themeSandbox");
    const toggleBtn = document.getElementById("btnToggleThemeSandbox");

    if (toggleBtn && sandbox) {
      toggleBtn.addEventListener("click", () => {
        const open = sandbox.classList.toggle("open");
        toggleBtn.className = open ? "menu-active" : "menu-default";
      });
    }
    const closeBtn = document.getElementById("btnThemeClose");
    if (closeBtn && sandbox && toggleBtn) {
      closeBtn.addEventListener("click", () => {
        sandbox.classList.remove("open");
        toggleBtn.className = "menu-default";
      });
    }

    // Compact icon popover theme switcher
    const popBtn = document.getElementById("btnQuickTheme");
    const popMenu = document.getElementById("themePopover");
    if (popBtn && popMenu) {
      popBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        popMenu.classList.toggle("open");
      });
      document.addEventListener("click", (e) => {
        if (!popMenu.contains(e.target) && e.target !== popBtn) {
          popMenu.classList.remove("open");
        }
      });
    }

    // Live preview for effects
    const bindEff = (id, key) => {
      document.getElementById(id).addEventListener("change", (e) => {
        this.workingTheme.effects = this.workingTheme.effects || {};
        this.workingTheme.effects[key] = e.target.checked;
        this.apply(this.workingTheme);
      });
    };
    bindEff("chkScanlines", "crt_scanlines");
    bindEff("chkVignette", "crt_vignette");
    bindEff("chkGlow", "phosphor_glow");

    // Live preview for base vars
    sandbox.addEventListener("input", (e) => {
      const t = e.target;
      if (t.dataset.var) {
        this.workingTheme.vars[t.dataset.var] = t.value;
        this.apply(this.workingTheme);
      } else if (t.dataset.cls && t.dataset.prop) {
        this.workingTheme.classes[t.dataset.cls][t.dataset.prop] = t.value;
        this.apply(this.workingTheme);
      }
    });

    // Save
    document.getElementById("btnThemeSave").addEventListener("click", async () => {
      const nameInput = document.getElementById("themeSaveName").value.trim() || "user_default";
      if (nameInput.replace(".json", "") === "factory_laser") {
        alert("factory_laser.json защищён от записи (Read-Only). Укажите другое имя пресета.");
        return;
      }
      const res = await fetch("/api/themes/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename: nameInput, theme: this.workingTheme }),
      });
      if (res.ok) {
        this.savedTheme = structuredClone(this.workingTheme);
        const listRes = await fetch("/api/themes");
        const listData = await listRes.json();
        this.themesList = listData.themes || [];
        this.renderControls();
      }
    });

    // Cancel (rollback to last saved)
    document.getElementById("btnThemeCancel").addEventListener("click", () => {
      this.workingTheme = structuredClone(this.savedTheme);
      this.apply(this.workingTheme);
      this.renderControls();
    });

    // Reset to factory_laser.json
    document.getElementById("btnThemeReset").addEventListener("click", async () => {
      const res = await fetch("/api/themes/reset", { method: "POST" });
      if (!res.ok) return;
      const data = await res.json();
      this.savedTheme = structuredClone(data.theme);
      this.workingTheme = structuredClone(data.theme);
      this.apply(this.workingTheme);
      this.renderControls();
    });
  }
}
