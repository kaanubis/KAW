/**
 * Studio Single-Column Project Explorer (Far/Ranger style)
 * - Keyboard navigation: ArrowUp / ArrowDown / Enter / Shift+Enter / Backspace / Esc
 * - Virtual objects prefixed with `*` (*metadata, *lyrics, *xray, *recipe)
 * - Highlights items currently active in Studio slots or panels
 * - Opens unsupported external files via OS (`POST /api/system/open-external`)
 */

export class ProjectExplorer {
  constructor(callbacks) {
    this.cb = callbacks; // { onLoadSlotA, onLoadSlotB, onOpenVirtual, getActiveState }
    this.root = null;
    this.pathStack = []; // stack of directory nodes
    this.cursorIndex = 0;
    this.isOpen = false;
    this.isFocused = false;

    this.drawerEl = document.getElementById("studioExplorerDrawer");
    this.pathEl = document.getElementById("explorerPathLabel");
    this.listEl = document.getElementById("explorerList");
    this.toggleBtn = document.getElementById("btnToggleExplorer");

    this.bindEvents();
  }

  async refresh() {
    const res = await fetch("/api/project-fs");
    if (!res.ok) return;
    const data = await res.json();
    const oldNames = this.pathStack.map((n) => n.name);
    this.root = data.root;
    this.pathStack = [this.root];
    // Try to restore previous folder path after refresh
    let cur = this.root;
    for (let i = 1; i < oldNames.length; i++) {
      const next = (cur.children || []).find((c) => c.type === "dir" && c.name === oldNames[i]);
      if (next) {
        this.pathStack.push(next);
        cur = next;
      } else {
        break;
      }
    }
    this.render();
  }

  toggle(forceState = null) {
    this.isOpen = forceState !== null ? forceState : !this.isOpen;
    this.drawerEl.classList.toggle("open", this.isOpen);
    if (this.toggleBtn) {
      this.toggleBtn.className = this.isOpen ? "menu-active" : "menu-default";
    }
    if (this.isOpen) {
      this.focus();
      this.refresh();
    } else {
      this.blur();
    }
  }

  focus() {
    this.isFocused = true;
    this.drawerEl.classList.add("is-focused");
    this.drawerEl.focus();
  }

  blur() {
    this.isFocused = false;
    this.drawerEl.classList.remove("is-focused");
  }

  currentDir() {
    return this.pathStack[this.pathStack.length - 1] || { name: "PROJECTS", children: [] };
  }

  getEntries() {
    const dir = this.currentDir();
    const entries = [];
    if (this.pathStack.length > 1) {
      entries.push({ name: "..", type: "parent_dir" });
    }
    for (const ch of dir.children || []) {
      entries.push(ch);
    }
    return entries;
  }

  isEntryActiveInUI(entry) {
    const st = this.cb.getActiveState();
    if (!entry.sha256) return false;
    if (entry.type === "audio") {
      if (st.slotA === entry.sha256) return "A";
      if (st.slotB === entry.sha256) return "B";
      if (st.slotR === entry.sha256) return "R";
    }
    if (entry.type === "virtual_lyrics" && st.lyricsOpen && st.slotA === entry.sha256) return "OPEN";
    if (entry.type === "virtual_xray" && st.xrayOpen && (st.slotA === entry.sha256 || st.slotB === entry.sha256)) return "OPEN";
    if (entry.type === "virtual_meta" && st.metaSha === entry.sha256) return "OPEN";
    return null;
  }

  render() {
    if (!this.listEl) return;
    const breadcrumb = "/" + this.pathStack.map((n) => n.name).join("/");
    this.pathEl.textContent = breadcrumb;

    const entries = this.getEntries();
    if (this.cursorIndex >= entries.length) this.cursorIndex = Math.max(0, entries.length - 1);

    this.listEl.innerHTML = "";
    if (!entries.length) {
      this.listEl.innerHTML = `<div style="color:var(--text-muted);font-size:10px;padding:8px;">Пусто. Импортируйте аудиофайл.</div>`;
      return;
    }

    entries.forEach((entry, idx) => {
      const row = document.createElement("div");
      const activeBadge = this.isEntryActiveInUI(entry);
      row.className = "exp-row";
      if (idx === this.cursorIndex) row.classList.add("is-cursor");
      if (activeBadge) row.classList.add("is-active-in-panel");
      if (entry.virtual) row.classList.add("is-virtual");

      const glyph =
        entry.type === "parent_dir"
          ? "↰"
          : entry.type === "dir"
          ? "▸"
          : entry.type === "audio"
          ? entry.is_version
            ? "◈"
            : "♪"
          : entry.virtual
          ? "·"
          : "□";

      const esc = (s) => String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
      row.innerHTML = `
        <span class="exp-glyph">${glyph}</span>
        <span class="exp-name" title="${esc(entry.name)}">${esc(entry.name)}</span>
        ${activeBadge ? `<span class="exp-badge">${esc(activeBadge)}</span>` : ""}
      `;

      row.addEventListener("mousedown", () => {
        this.cursorIndex = idx;
        this.focus();
        this.render();
      });

      row.addEventListener("dblclick", (e) => {
        this.cursorIndex = idx;
        this.activateEntry(entry, e.shiftKey);
      });

      this.listEl.appendChild(row);
    });

    const activeRow = this.listEl.querySelector(".is-cursor");
    if (activeRow) activeRow.scrollIntoView({ block: "nearest" });
  }

  async activateEntry(entry, shiftKey = false) {
    if (!entry) return;
    if (entry.type === "parent_dir") {
      if (this.pathStack.length > 1) {
        this.pathStack.pop();
        this.cursorIndex = 0;
        this.render();
      }
      return;
    }
    if (entry.type === "dir") {
      this.pathStack.push(entry);
      this.cursorIndex = 0;
      this.render();
      return;
    }
    if (entry.type === "audio") {
      if (shiftKey) {
        await this.cb.onLoadSlotB(entry.sha256);
      } else {
        await this.cb.onLoadSlotA(entry.sha256);
      }
      this.render();
      return;
    }
    if (entry.virtual) {
      await this.cb.onOpenVirtual(entry);
      this.render();
      return;
    }
    // External file with no dedicated panel -> offer opening via OS
    if (entry.disk_path) {
      if (confirm(`Для «${entry.name}» нет отдельной панели. Открыть средствами Windows?`)) {
        const res = await fetch("/api/system/open-external", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: entry.disk_path }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({ detail: "Cannot open file" }));
          alert(err.detail);
        }
      }
    }
  }

  bindEvents() {
    if (this.toggleBtn) {
      this.toggleBtn.addEventListener("click", () => this.toggle());
    }
    const closeBtn = document.getElementById("btnCloseExplorer");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => this.toggle(false));
    }

    this.drawerEl.addEventListener("mousedown", () => this.focus());

    this.drawerEl.addEventListener("keydown", (e) => {
      if (!this.isOpen) return;
      const entries = this.getEntries();
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (entries.length) {
          this.cursorIndex = (this.cursorIndex + 1) % entries.length;
          this.render();
        }
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (entries.length) {
          this.cursorIndex = (this.cursorIndex - 1 + entries.length) % entries.length;
          this.render();
        }
      } else if (e.key === "Enter") {
        e.preventDefault();
        this.activateEntry(entries[this.cursorIndex], e.shiftKey);
      } else if (e.key === "Backspace") {
        e.preventDefault();
        if (this.pathStack.length > 1) {
          this.pathStack.pop();
          this.cursorIndex = 0;
          this.render();
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        this.blur();
      }
    });
  }
}
