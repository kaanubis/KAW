/**
 * KAW VST3 Plugins Controller (Studio PANEL 07 + Settings VST3 Manager)
 * Enforces the module visibility principle:
 *   - Module enabled -> PANEL 07 is visible in Studio (even when collapsed)
 *   - Module disabled -> PANEL 07 is hidden from Studio
 */

export class PluginsController {
  constructor() {
    this.plugins = [];
    this.catalog = [];
    this.moduleEnabled = true;
    this.localDir = "";
    this.chain = []; // [{ id, name, path, source, bypass, params: {}, schema: [...] }]
    this.bindEvents();
  }

  escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  async refresh() {
    const res = await fetch("/api/plugins/vst3");
    if (!res.ok) return;
    const data = await res.json();
    this.plugins = data.plugins || [];
    this.catalog = data.catalog || [];
    this.moduleEnabled = data.module_enabled !== false;
    this.localDir = data.local_dir || "";

    this.applyVisibilityRule();
    this.renderStudioPicker();
    this.renderSettingsCard();
  }

  applyVisibilityRule() {
    const panel = document.querySelector('.kaw-panel[data-panel="p07"]');
    if (panel) {
      panel.style.display = this.moduleEnabled ? "" : "none";
    }
    const masterBadge = document.getElementById("btnMasterVst3Badge");
    if (masterBadge) {
      masterBadge.style.display = this.moduleEnabled ? "" : "none";
    }
    const modBtn = document.getElementById("btnToggleVst3Module");
    if (modBtn) {
      modBtn.textContent = this.moduleEnabled ? "МОДУЛЬ VST3: ON" : "МОДУЛЬ VST3: OFF";
      modBtn.className = this.moduleEnabled ? "mini-btn a-on" : "mini-btn";
    }
  }

  getActiveChain() {
    if (!this.moduleEnabled) return [];
    return this.chain
      .filter((slot) => !slot.bypass)
      .map((slot) => ({
        name: slot.name,
        path: slot.path,
        bypass: false,
        params: { ...slot.params },
        raw_state_b64: slot.raw_state_b64 || null,
      }));
  }

  updateActivePill() {
    const activeSlots = this.chain.filter((s) => !s.bypass);
    const active = activeSlots.length;
    const pill = document.getElementById("vst3ActiveCount");
    if (pill) {
      pill.textContent = `${active} ACTIVE`;
      pill.className = active > 0 ? "panel-status-pill ok" : "panel-status-pill";
    }
    const badgeBtn = document.getElementById("btnMasterVst3Badge");
    const badgeCount = document.getElementById("masterVst3BadgeCount");
    if (badgeBtn && badgeCount) {
      badgeCount.textContent = `[${active} ACTIVE]`;
      badgeBtn.classList.toggle("has-active", active > 0);
      const names = activeSlots.map((s) => s.name).join(" → ");
      badgeBtn.title = active > 0
        ? `Stage 6.5 (до лимитера): ${names}. Клик — открыть PANEL 07.`
        : "Stage 6.5: VST3-цепочка не активна. Клик — открыть PANEL 07.";
    }
  }

  renderStudioPicker() {
    const sel = document.getElementById("vst3AddSelect");
    if (!sel) return;
    const enabledPlugs = this.plugins.filter((p) => p.enabled);
    if (!enabledPlugs.length) {
      sel.innerHTML = `<option value="">-- нет активных VST3 (включите в Настройках) --</option>`;
      return;
    }
    sel.innerHTML = enabledPlugs
      .map(
        (p) =>
          `<option value="${this.escapeHtml(p.id)}">[${p.source === "kaw" ? "KAW" : "SYS"}] ${this.escapeHtml(p.name)}</option>`
      )
      .join("");
  }

  async addSelectedToChain() {
    const sel = document.getElementById("vst3AddSelect");
    const pid = sel?.value;
    if (!pid) return;
    const plug = this.plugins.find((p) => p.id === pid);
    if (!plug) return;

    const btn = document.getElementById("btnVst3Add");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "LOADING...";
    }
    try {
      const res = await fetch(`/api/plugins/vst3/params?path=${encodeURIComponent(plug.path)}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Load error" }));
        alert(`Ошибка загрузки VST3: ${err.detail}`);
        return;
      }
      const info = await res.json();
      const paramsObj = {};
      for (const prm of info.parameters || []) {
        paramsObj[prm.key] = prm.value;
      }
      this.chain.push({
        uid: `${plug.id}_${Date.now()}`,
        id: plug.id,
        name: info.name || plug.name,
        path: plug.path,
        source: plug.source,
        bypass: false,
        params: paramsObj,
        schema: info.parameters || [],
      });
      this.renderChain();
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "+ ADD TO CHAIN";
      }
    }
  }

  renderChain() {
    const box = document.getElementById("vst3ChainContainer");
    if (!box) return;
    this.updateActivePill();

    if (!this.chain.length) {
      box.innerHTML = `<div style="font-size:10px;color:var(--text-muted);padding:4px;">Цепочка VST3 пуста. Выберите плагин выше и нажмите [+ ADD TO CHAIN] — он автоматически применится в Мастер-реке (Preview / Region / Full Render).</div>`;
      return;
    }

    box.innerHTML = "";
    for (const slot of this.chain) {
      const card = document.createElement("div");
      card.style.cssText =
        "border:1px solid var(--border-dim);background:var(--bg-void);padding:6px;display:flex;flex-direction:column;gap:6px;";

      const hdr = document.createElement("div");
      hdr.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:6px;";
      hdr.innerHTML = `
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <button type="button" class="mini-btn ${slot.bypass ? "" : "a-on"}" data-vst-power="${slot.uid}">${slot.bypass ? "OFF" : "ON"}</button>
          <strong style="font-size:11px;color:${slot.bypass ? "var(--text-muted)" : "var(--text-primary)"};">${this.escapeHtml(slot.name)}</strong>
          <span style="font-size:9px;color:var(--text-muted);">[${slot.source === "kaw" ? "KAW" : "SYS"} · ${slot.schema.length} params]</span>
          ${slot.uiOpen ? `<span style="font-size:9px;color:var(--border-warn);">[NATIVE UI OPEN]</span>` : slot.raw_state_b64 ? `<span style="font-size:9px;color:var(--status-ok);">[UI STATE]</span>` : ""}
        </div>
        <div style="display:flex;align-items:center;gap:4px;">
          <button type="button" class="mini-btn ${slot.uiOpen ? "del" : "a-on"}" data-vst-ui="${slot.uid}" title="${slot.uiOpen ? "Закрыть окно плагина и сохранить состояние" : "Открыть нативное окно интерфейса плагина"}">${slot.uiOpen ? "✕ CLOSE UI" : "🎛 UI"}</button>
          <button type="button" class="mini-btn del" data-vst-rm="${slot.uid}" title="Убрать из цепочки">×</button>
        </div>
      `;
      card.appendChild(hdr);

      hdr.querySelector("[data-vst-power]").addEventListener("click", () => {
        slot.bypass = !slot.bypass;
        this.renderChain();
      });
      hdr.querySelector("[data-vst-ui]").addEventListener("click", async () => {
        if (slot.uiOpen) {
          await fetch("/api/plugins/vst3/editor/close", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: slot.path }),
          });
          return;
        }
        slot.uiOpen = true;
        this.renderChain();
        try {
          const res = await fetch("/api/plugins/vst3/editor", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              path: slot.path,
              params: slot.params,
              raw_state_b64: slot.raw_state_b64 || null,
            }),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({ detail: "Editor error" }));
            alert(`Не удалось открыть UI плагина: ${err.detail}`);
          } else {
            const updated = await res.json();
            if (updated.raw_state_b64) {
              slot.raw_state_b64 = updated.raw_state_b64;
              slot.preferRawState = true;
            }
            if (updated.params) {
              slot.params = { ...slot.params, ...updated.params };
            }
          }
        } catch (err) {
          alert(`Ошибка VST3 UI: ${err}`);
        } finally {
          slot.uiOpen = false;
          this.renderChain();
        }
      });
      hdr.querySelector("[data-vst-rm]").addEventListener("click", async () => {
        if (slot.uiOpen) {
          await fetch("/api/plugins/vst3/editor/close", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: slot.path }),
          }).catch(() => {});
        }
        this.chain = this.chain.filter((x) => x.uid !== slot.uid);
        this.renderChain();
      });

      // Hide inline parameter sliders while native plugin UI is open (only show active plugin header)
      if (!slot.bypass && !slot.uiOpen && slot.schema.length) {
        const grid = document.createElement("div");
        grid.style.cssText = "display:grid;grid-template-columns:repeat(auto-fill,minmax(175px,1fr));gap:6px;";
        for (const prm of slot.schema) {
          const item = document.createElement("div");
          item.style.cssText = "display:flex;flex-direction:column;gap:2px;font-size:10px;";

          if (prm.type === "float") {
            const val = slot.params[prm.key] ?? prm.value;
            item.innerHTML = `
              <div style="display:flex;justify-content:space-between;color:var(--text-muted);">
                <span title="${this.escapeHtml(prm.key)}">${this.escapeHtml(prm.label)}</span>
                <span class="vst-val" style="color:var(--slot-a);">${Number(val).toFixed(2)}</span>
              </div>
              <input type="range" min="${prm.min}" max="${prm.max}" step="${prm.step || 0.01}" value="${val}" />
            `;
            const inp = item.querySelector("input");
            const lbl = item.querySelector(".vst-val");
            inp.addEventListener("input", () => {
              const v = parseFloat(inp.value);
              slot.params[prm.key] = v;
              slot.raw_state_b64 = null;
              lbl.textContent = v.toFixed(2);
            });
          } else if (prm.type === "bool") {
            const val = Boolean(slot.params[prm.key]);
            item.innerHTML = `
              <label style="display:flex;align-items:center;gap:5px;color:var(--text-primary);margin-top:4px;">
                <input type="checkbox" ${val ? "checked" : ""} />
                <span>${this.escapeHtml(prm.label)}</span>
              </label>
            `;
            item.querySelector("input").addEventListener("change", (e) => {
              slot.params[prm.key] = e.target.checked;
              slot.raw_state_b64 = null;
            });
          } else if (prm.type === "choice") {
            const val = String(slot.params[prm.key] ?? prm.value);
            const opts = (prm.choices || [])
              .map((c) => `<option value="${this.escapeHtml(c)}" ${c === val ? "selected" : ""}>${this.escapeHtml(c)}</option>`)
              .join("");
            item.innerHTML = `
              <span style="color:var(--text-muted);">${this.escapeHtml(prm.label)}</span>
              <select class="kaw-select" style="font-size:10px;padding:1px 4px;">${opts}</select>
            `;
            item.querySelector("select").addEventListener("change", (e) => {
              slot.params[prm.key] = e.target.value;
              slot.raw_state_b64 = null;
            });
          }
          grid.appendChild(item);
        }
        card.appendChild(grid);
      }

      box.appendChild(card);
    }
  }

  renderSettingsCard() {
    const dirEl = document.getElementById("vst3LocalDirLabel");
    if (dirEl) dirEl.textContent = this.localDir || "./plugins/vst3";

    const catBody = document.getElementById("vst3CatalogBody");
    if (catBody) {
      catBody.innerHTML = this.catalog
        .map(
          (c) => `
        <tr>
          <td><strong>${this.escapeHtml(c.name)}</strong><div style="font-size:9px;color:var(--text-muted);">${this.escapeHtml(c.category)}</div></td>
          <td>${c.size_mb} MB</td>
          <td>
            ${
              c.installed
                ? `<span style="color:var(--status-ok);font-size:10px;">✓ УСТАНОВЛЕН</span>`
                : `<button class="mini-btn a-on" data-vst-install="${this.escapeHtml(c.id)}">УСТАНОВИТЬ</button>`
            }
          </td>
        </tr>
      `
        )
        .join("");

      catBody.querySelectorAll("[data-vst-install]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const cid = btn.dataset.vstInstall;
          btn.disabled = true;
          btn.textContent = "ЗАГРУЗКА...";
          const res = await fetch("/api/plugins/vst3/install", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ catalog_id: cid }),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({ detail: "Install failed" }));
            alert(`Ошибка установки VST3: ${err.detail}`);
          }
          await this.refresh();
        });
      });
    }

    const listBody = document.getElementById("vst3InstalledBody");
    if (listBody) {
      if (!this.plugins.length) {
        listBody.innerHTML = `<tr><td colspan="3" style="color:var(--text-muted);">VST3 плагины не найдены.</td></tr>`;
      } else {
        listBody.innerHTML = this.plugins
          .map(
            (p) => `
          <tr>
            <td>${this.escapeHtml(p.name)}</td>
            <td style="font-size:9px;color:var(--text-muted);">${p.source === "kaw" ? "PORTABLE (KAW)" : "SYSTEM"}</td>
            <td style="display:flex;gap:4px;">
              <button class="mini-btn ${p.enabled ? "a-on" : ""}" data-vst-toggle="${this.escapeHtml(p.id)}" data-en="${p.enabled ? "1" : "0"}">${p.enabled ? "ON" : "OFF"}</button>
              ${p.removable ? `<button class="mini-btn del" data-vst-del="${this.escapeHtml(p.id)}" title="Удалить локальный VST3">×</button>` : ""}
            </td>
          </tr>
        `
          )
          .join("");

        listBody.querySelectorAll("[data-vst-toggle]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            const id = btn.dataset.vstToggle;
            const nextEn = btn.dataset.en !== "1";
            await fetch("/api/plugins/vst3/toggle", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ plugin_id: id, enabled: nextEn }),
            });
            await this.refresh();
          });
        });

        listBody.querySelectorAll("[data-vst-del]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            const id = btn.dataset.vstDel;
            if (!confirm("Удалить этот локальный VST3-плагин из plugins/vst3?")) return;
            await fetch(`/api/plugins/vst3/${encodeURIComponent(id)}`, { method: "DELETE" });
            this.chain = this.chain.filter((s) => s.id !== id);
            this.renderChain();
            await this.refresh();
          });
        });
      }
    }
  }

  bindEvents() {
    document.getElementById("btnVst3Add")?.addEventListener("click", () => this.addSelectedToChain());
    document.getElementById("btnVst3Rescan")?.addEventListener("click", () => this.refresh());
    document.getElementById("btnMasterVst3Badge")?.addEventListener("click", () => {
      const p07 = document.querySelector('.kaw-panel[data-panel="p07"]');
      if (!p07) return;
      if (p07.style.display === "none") {
        alert("Модуль VST3 выключен в Настройках. Включите «МОДУЛЬ VST3: ON» во вкладке Настройки.");
        return;
      }
      p07.classList.remove("is-collapsed");
      const gl = p07.querySelector(".panel-toggle-glyph");
      if (gl) gl.textContent = "-";
      p07.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    document.getElementById("btnToggleVst3Module")?.addEventListener("click", async () => {
      const next = !this.moduleEnabled;
      await fetch("/api/plugins/vst3/module", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: next }),
      });
      await this.refresh();
    });
  }
}
