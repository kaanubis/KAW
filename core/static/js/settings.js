/**
 * Settings Control Center:
 * - Paths (Import / Export / Backup) & Atomic SQLite WAL Backup
 * - Disk & Cache Telemetry + Clear Cache
 * - Worker Enable/Disable toggles + Performance History
 * - Library Version & SemVer Update Risk Auditor
 * - Telegram Module Toggle (shows/hides dynamic Telegram tab)
 */

function fmtBytes(b) {
  if (!b || b < 1024) return `${b || 0} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
  if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(2)} MB`;
  return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export class SettingsController {
  constructor(onEnginesChanged, onTelegramToggle) {
    this.onEnginesChanged = onEnginesChanged || (() => {});
    this.onTelegramToggle = onTelegramToggle || (() => {});
    this.config = null;
  }

  async init() {
    this.bindEvents();
    await Promise.all([
      this.loadConfig(),
      this.loadNetworkInfo(),
      this.loadBotPresets(),
      this.loadStorage(),
      this.loadPerf(),
      this.loadPackages(false),
    ]);
  }

  async loadBotPresets() {
    const box = document.getElementById("cfgBotPresetsList");
    if (!box) return;
    const res = await fetch("/api/bot/presets");
    if (!res.ok) return;
    const data = await res.json();
    const items = data.items || [];
    box.innerHTML = items
      .map(
        (it) => `
      <label style="display:flex;align-items:center;gap:5px;padding:2px 4px;background:var(--bg-void);border:1px solid var(--border-dim);cursor:pointer;">
        <input type="checkbox" class="bot-preset-chk" value="${it.id}" ${it.enabled ? "checked" : ""} />
        <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${it.name}</span>
      </label>
    `
      )
      .join("");

    box.querySelectorAll(".bot-preset-chk").forEach((chk) => {
      chk.addEventListener("change", async () => {
        const allowed = Array.from(box.querySelectorAll(".bot-preset-chk:checked")).map((c) => c.value);
        await fetch("/api/bot/presets", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ allowed_presets: allowed }),
        });
      });
    });
  }

  async loadNetworkInfo() {
    const res = await fetch("/api/network/info");
    if (!res.ok) return;
    const info = await res.json();
    const port = Number(info.port) || 8765;
    const chk = document.getElementById("cfgLanEnabled");
    if (chk) chk.checked = Boolean(info.lan_enabled);
    const portEl = document.getElementById("cfgNetPort");
    if (portEl) portEl.value = String(port);
    const bindPrev = document.getElementById("cfgLanBindPreview");
    if (bindPrev) bindPrev.textContent = `0.0.0.0:${port}`;
    const urlEl = document.getElementById("cfgLanUrl");
    if (urlEl) urlEl.textContent = info.lan_url || `http://127.0.0.1:${port}`;
    const pinEl = document.getElementById("cfgLanPin");
    if (pinEl) pinEl.textContent = info.pin || "••••••";
  }

  async loadConfig() {
    const res = await fetch("/api/config");
    if (!res.ok) return;
    this.config = await res.json();
    document.getElementById("cfgImportDir").value = this.config.paths?.import_dir || "";
    document.getElementById("cfgExportDir").value = this.config.paths?.export_dir || "";
    document.getElementById("cfgBackupDir").value = this.config.paths?.backup_dir || "";

    const tgEnabled = Boolean(this.config.modules?.telegram_bot?.enabled);
    document.getElementById("cfgTgEnabled").checked = tgEnabled;
    document.getElementById("cfgTgOwnerId").value = this.config.modules?.telegram_bot?.owner_telegram_id || "";
    this.onTelegramToggle(tgEnabled);

    const desk = this.config.desktop || {};
    const trayChk = document.getElementById("cfgTrayEnabled");
    const closeChk = document.getElementById("cfgTrayOnClose");
    if (trayChk) trayChk.checked = Boolean(desk.tray_enabled);
    if (closeChk) closeChk.checked = desk.minimize_to_tray_on_close !== false;
  }

  async saveConfig() {
    const nextCfg = {
      paths: {
        import_dir: document.getElementById("cfgImportDir").value.trim(),
        export_dir: document.getElementById("cfgExportDir").value.trim(),
        backup_dir: document.getElementById("cfgBackupDir").value.trim(),
      },
      network: {
        lan_enabled: Boolean(document.getElementById("cfgLanEnabled")?.checked),
        port: Math.min(65535, Math.max(1024, parseInt(document.getElementById("cfgNetPort")?.value || "8765", 10) || 8765)),
      },
      modules: {
        telegram_bot: {
          enabled: document.getElementById("cfgTgEnabled").checked,
          owner_telegram_id: document.getElementById("cfgTgOwnerId").value.trim(),
        },
      },
    };
    const res = await fetch("/api/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(nextCfg),
    });
    if (res.ok) {
      this.config = await res.json();
      this.onTelegramToggle(Boolean(this.config.modules?.telegram_bot?.enabled));
      document.getElementById("cfgSaveMsg").textContent = "СОХРАНЕНО";
      setTimeout(() => (document.getElementById("cfgSaveMsg").textContent = ""), 2500);
      await this.loadStorage();
    }
  }

  async loadStorage() {
    const res = await fetch("/api/system/storage");
    if (!res.ok) return;
    const s = await res.json();
    document.getElementById("storageStatsBody").innerHTML = `
      <tr><td>SQLite DB (catalog.db + WAL)</td><td>${fmtBytes(s.db_bytes)}</td></tr>
      <tr><td>Media Pool (оригиналы)</td><td>${fmtBytes(s.media_pool_bytes)}</td></tr>
      <tr><td>Renders (мастер-версии)</td><td>${fmtBytes(s.renders_bytes)}</td></tr>
      <tr><td>Cache (.cache: спектрограммы, стемы)</td><td>${fmtBytes(s.cache_bytes)}</td></tr>
      <tr><td>Engines (uv окружения)</td><td>${fmtBytes(s.engines_bytes)}</td></tr>
      <tr><td>Backups</td><td>${fmtBytes(s.backups_bytes)}</td></tr>
      <tr><td><strong>ИТОГО</strong></td><td><strong>${fmtBytes(s.total_bytes)}</strong></td></tr>
    `;
  }

  async loadPerf() {
    const res = await fetch("/api/system/perf");
    if (!res.ok) return;
    const data = await res.json();
    const tbody = document.getElementById("perfTableBody");
    const runs = data.runs || [];
    if (!runs.length) {
      tbody.innerHTML = `<tr><td colspan="4" style="color:var(--text-muted)">Запусков воркеров пока не было.</td></tr>`;
      return;
    }
    tbody.innerHTML = runs
      .slice(0, 10)
      .map(
        (r) => `
      <tr>
        <td><code>${r.engine_id}</code></td>
        <td>${r.task_type.toUpperCase()}</td>
        <td>${(r.duration_ms / 1000).toFixed(2)} s</td>
        <td><span class="panel-status-pill ${r.status === "done" ? "ok" : "err"}">${r.status.toUpperCase()}</span></td>
      </tr>`
      )
      .join("");
  }

  async loadPackages(checkUpdates = false) {
    const tbody = document.getElementById("packagesTableBody");
    if (checkUpdates) {
      tbody.innerHTML = `<tr><td colspan="5" style="color:var(--border-warn)">Проверка версий на PyPI...</td></tr>`;
    }
    const res = await fetch(`/api/system/packages?check_updates=${checkUpdates ? "true" : "false"}`);
    if (!res.ok) return;
    const data = await res.json();
    const pkgs = data.packages || [];
    if (!pkgs.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="color:var(--text-muted)">Нет данных.</td></tr>`;
      return;
    }
    const riskBadge = (risk) => {
      if (risk === "up_to_date") return `<span class="panel-status-pill ok">UP TO DATE</span>`;
      if (risk === "safe") return `<span class="panel-status-pill ok">SAFE PATCH</span>`;
      if (risk === "caution") return `<span class="panel-status-pill warn">MINOR CAUTION</span>`;
      if (risk === "breaking") return `<span class="panel-status-pill err">BREAKING RISK</span>`;
      return `<span class="panel-status-pill">--</span>`;
    };
    tbody.innerHTML = pkgs
      .map(
        (p) => `
      <tr>
        <td><code>${p.env}</code></td>
        <td><code>${p.package}</code></td>
        <td>${p.current}</td>
        <td>${p.latest || "--"}</td>
        <td title="${p.note}">${riskBadge(p.risk)}</td>
      </tr>`
      )
      .join("");
  }

  renderEngines(engines) {
    const tbody = document.getElementById("enginesTableBody");
    tbody.innerHTML = "";
    for (const e of engines || []) {
      const tr = document.createElement("tr");
      const enabled = e.enabled !== 0;
      const statusCls = !enabled ? "" : e.status === "READY" ? "ok" : e.status === "ERROR" ? "err" : "warn";
      const btnText = e.status === "INSTALLING" ? "INSTALLING..." : e.status === "READY" ? "REINSTALL" : "INSTALL";
      const btnCls = e.status === "INSTALLING" ? "menu-disabled" : "menu-default";
      tr.innerHTML = `
        <td><input type="checkbox" class="eng-toggle-chk" data-id="${e.engine_id}" ${enabled ? "checked" : ""} /></td>
        <td><code>${e.engine_id}</code></td>
        <td>${e.category.toUpperCase()}</td>
        <td>${e.hardware}</td>
        <td><span class="panel-status-pill ${statusCls}">${enabled ? e.status : "DISABLED"}</span></td>
        <td style="display:flex;gap:3px;">
          <button class="${btnCls} eng-install-btn" data-id="${e.engine_id}" style="padding:1px 6px;font-size:10px;" ${e.status === "INSTALLING" ? "disabled" : ""}>${btnText}</button>
          ${e.status === "READY" ? `<button class="mini-btn del eng-del-btn" data-id="${e.engine_id}" title="Удалить окружение">×</button>` : ""}
        </td>
      `;
      tbody.appendChild(tr);
    }

    tbody.querySelectorAll(".eng-toggle-chk").forEach((chk) => {
      chk.addEventListener("change", async () => {
        const res = await fetch(`/api/engines/${encodeURIComponent(chk.dataset.id)}/toggle`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: chk.checked }),
        });
        if (res.ok) this.onEnginesChanged();
      });
    });

    tbody.querySelectorAll(".eng-install-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.dataset.id;
        const logBox = document.getElementById("engineInstallLog");
        if (logBox) {
          logBox.style.display = "block";
          logBox.textContent = `[uv] Starting install for ${id}...\n`;
        }
        const res = await fetch(`/api/engines/${encodeURIComponent(id)}/install`, { method: "POST" });
        if (!res.ok) {
          const err = await res.json().catch(() => ({ detail: "Install error" }));
          alert(err.detail);
        }
        this.onEnginesChanged();
      });
    });

    tbody.querySelectorAll(".eng-del-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.dataset.id;
        if (!confirm(`Удалить изолированное окружение ${id}?`)) return;
        await fetch(`/api/engines/${encodeURIComponent(id)}`, { method: "DELETE" });
        this.onEnginesChanged();
        this.loadStorage();
      });
    });
  }

  appendEngineLog(line) {
    const logBox = document.getElementById("engineInstallLog");
    if (!logBox) return;
    logBox.style.display = "block";
    logBox.textContent += line + "\n";
    logBox.scrollTop = logBox.scrollHeight;
  }

  bindEvents() {
    document.getElementById("btnSaveConfig").addEventListener("click", () => this.saveConfig());
    document.getElementById("cfgTgEnabled").addEventListener("change", () => this.saveConfig());
    document.getElementById("cfgLanEnabled")?.addEventListener("change", async () => {
      await this.saveConfig();
      await this.loadNetworkInfo();
      const note = document.getElementById("cfgLanRestartHint");
      if (note) note.textContent = "Нажмите ↻ (Restart) в шапке для применения сетевых настроек.";
    });
    const verifyPortField = async () => {
      const inp = document.getElementById("cfgNetPort");
      const st = document.getElementById("cfgPortStatus");
      const btn = document.getElementById("btnApplyPort");
      const val = parseInt(inp?.value || "", 10);
      if (!Number.isFinite(val) || val < 1024 || val > 65535) {
        if (st) {
          st.textContent = "✕ 1024–65535";
          st.style.color = "var(--border-err, #ff5566)";
        }
        if (btn) btn.disabled = true;
        return { valid: false, available: false, port: val };
      }
      if (st) {
        st.textContent = "Проверка...";
        st.style.color = "var(--text-muted)";
      }
      try {
        const res = await fetch(`/api/network/check-port?port=${encodeURIComponent(val)}`);
        if (!res.ok) throw new Error("Check failed");
        const d = await res.json();
        if (st) {
          if (d.current) {
            st.textContent = "● Активный порт";
            st.style.color = "var(--slot-a)";
          } else if (d.available) {
            st.textContent = "✓ Порт свободен";
            st.style.color = "var(--ok-color, #4ade80)";
          } else {
            st.textContent = `✕ Порт занят`;
            st.style.color = "var(--border-err, #ff5566)";
          }
          st.title = d.reason || "";
        }
        if (btn) btn.disabled = !d.valid || !d.available;
        return d;
      } catch {
        if (st) {
          st.textContent = "";
        }
        if (btn) btn.disabled = false;
        return { valid: true, available: true, port: val };
      }
    };
    const portInp = document.getElementById("cfgNetPort");
    portInp?.addEventListener("blur", () => verifyPortField());
    portInp?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        verifyPortField();
      }
    });
    document.getElementById("btnApplyPort")?.addEventListener("click", async () => {
      const check = await verifyPortField();
      if (!check.valid) {
        alert("Укажите порт в диапазоне 1024–65535.");
        return;
      }
      if (!check.available) {
        alert(check.reason || `Порт ${check.port} уже занят другим процессом.`);
        return;
      }
      await this.saveConfig();
      await this.loadNetworkInfo();
      const note = document.getElementById("cfgLanRestartHint");
      if (note) note.textContent = `Порт ${check.port} сохранён. Нажмите ↻ (Restart) в шапке для перехода на новый порт.`;
    });
    document.getElementById("btnRegenPin")?.addEventListener("click", async () => {
      const res = await fetch("/api/network/regenerate-pin", { method: "POST" });
      if (res.ok) {
        const d = await res.json();
        document.getElementById("cfgLanPin").textContent = d.pin;
        if (this.config?.network) this.config.network.pin = d.pin;
      }
    });

    document.getElementById("btnBackupDb").addEventListener("click", async () => {
      const res = await fetch("/api/system/backup", { method: "POST" });
      if (res.ok) {
        const d = await res.json();
        document.getElementById("cfgSaveMsg").textContent = `БЭКАП: ${fmtBytes(d.size_bytes)}`;
        await this.loadStorage();
      }
    });

    document.getElementById("btnClearCache").addEventListener("click", async () => {
      if (!confirm("Очистить папку .cache (спектрограммы и временные артефакты будут пересозданы при следующем X-Ray)?")) return;
      const res = await fetch("/api/system/clear-cache", { method: "POST" });
      if (res.ok) {
        await this.loadStorage();
      }
    });

    document.getElementById("btnRefreshStorage").addEventListener("click", () => {
      this.loadStorage();
      this.loadPerf();
    });

    document.getElementById("btnCheckPkgUpdates").addEventListener("click", () => this.loadPackages(true));
    window.addEventListener("kaw:presets-changed", () => this.loadBotPresets());

    const saveDesktop = async () => {
      const trayEnabled = Boolean(document.getElementById("cfgTrayEnabled")?.checked);
      const minOnClose = Boolean(document.getElementById("cfgTrayOnClose")?.checked);
      await fetch("/api/desktop/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tray_enabled: trayEnabled, minimize_to_tray_on_close: minOnClose }),
      });
    };
    document.getElementById("cfgTrayEnabled")?.addEventListener("change", saveDesktop);
    document.getElementById("cfgTrayOnClose")?.addEventListener("change", saveDesktop);
  }
}
