/**
 * KAW Main Frontend Controller (Phase 1 + Phase 2: Library Tree, Metadata, X-Ray Spectrogram, Reports)
 */

import { AudioEngine } from "./audio.js";
import { BeatGridController } from "./beatgrid.js";
import { ProjectExplorer } from "./explorer.js";
import { HelpSystem } from "./help_system.js";
import { initI18n } from "./i18n.js";
import { MasterRack } from "./master_rack.js";
import { MobileCompanion } from "./mobile.js";
import { PluginsController } from "./plugins.js";
import { SettingsController } from "./settings.js";
import { StemsMidiController } from "./stems_midi.js";
import { ThemeManager } from "./theme.js";
import { VisualEngine } from "./visuals.js";

const audio = new AudioEngine();
const CLIENT_ID = `kaw_${Math.random().toString(36).slice(2, 10)}`;

// Forward uncaught frontend JS errors to backend rotating log (logs/kaw_debug.log)
function reportClientLog(level, source, message, detail = "") {
  try {
    fetch("/api/system/client-log", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ level, source, message: String(message || ""), detail: String(detail || "") }),
    }).catch(() => {});
  } catch (_) {}
}
window.addEventListener("error", (ev) => {
  reportClientLog("ERROR", "window.onerror", ev.message, `${ev.filename || ""}:${ev.lineno || 0}`);
});
window.addEventListener("unhandledrejection", (ev) => {
  reportClientLog("ERROR", "unhandledrejection", String(ev.reason || "Promise rejected"));
});
let visuals = null;
let explorer = null;
let settingsCtrl = null;
let masterRack = null;
let beatGridCtrl = null;
let stemsMidiCtrl = null;
let mobileCtrl = null;
let pluginsCtrl = null;
let helpSys = null;
let isLocalClient = true;
let activeJobsMap = new Map();
let parsedCueElements = []; // [{start, end, el}] for live karaoke highlighting
let assets = [];
let projectTrees = [];
let libFilters = { audio: true, report: true, lyrics: true };
let libProjFilters = { versions: false, lyrics: false, telegram: false };
let libSortMode = localStorage.getItem("kaw_lib_sort") || "date_desc";
let expandedProjects = new Set();
let storageDirs = {};
let selectedAssetSha = null;
let xrayCache = {}; // sha256 -> xray API response
let lyricsSaveTimer = null;
let lyricsUndoStack = [];
let lyricsRedoStack = [];
let lyricsSnapshotTimer = null;

function updateLyricsUndoButtons() {
  const btnU = document.getElementById("btnLyricsUndo");
  const btnR = document.getElementById("btnLyricsRedo");
  if (btnU) btnU.disabled = lyricsUndoStack.length <= 1;
  if (btnR) btnR.disabled = lyricsRedoStack.length === 0;
}

function resetLyricsHistory(text = "") {
  clearTimeout(lyricsSnapshotTimer);
  lyricsUndoStack = [{ value: text, selStart: 0, selEnd: 0 }];
  lyricsRedoStack = [];
  updateLyricsUndoButtons();
}

function pushLyricsSnapshot() {
  const ed = document.getElementById("lyricsEditor");
  if (!ed) return;
  const val = ed.value;
  const top = lyricsUndoStack[lyricsUndoStack.length - 1];
  if (top && top.value === val) return;
  lyricsUndoStack.push({ value: val, selStart: ed.selectionStart || 0, selEnd: ed.selectionEnd || 0 });
  if (lyricsUndoStack.length > 100) lyricsUndoStack.shift();
  lyricsRedoStack = [];
  updateLyricsUndoButtons();
}

function formatTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) sec = 0;
  const mins = Math.floor(sec / 60);
  const secs = Math.floor(sec % 60);
  const ms = Math.floor((sec - Math.floor(sec)) * 1000);
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${String(ms).padStart(3, "0")}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function updateSlotPickerWidths() {
  const filledCount = ["A", "B", "R"].filter((s) => Boolean(audio.slots[s].sha256)).length;
  for (const s of ["A", "B", "R"]) {
    const wrap = document.getElementById(`slotWrap${s}`);
    if (!wrap) continue;
    const hasVal = Boolean(audio.slots[s].sha256) || filledCount === 0;
    wrap.classList.toggle("has-value", hasVal);
    wrap.classList.toggle("is-empty", !hasVal);
  }
}

function updateSlotButtons() {
  const s = audio.activeSlot;
  document.getElementById("btnSlotA").className = s === "A" ? "menu-active icon-btn" : "menu-default icon-btn";
  document.getElementById("btnSlotB").className = s === "B" ? "menu-active slot-b-active icon-btn" : "menu-default icon-btn";
  document.getElementById("btnSlotR").className = s === "R" ? "menu-active slot-r-active icon-btn" : "menu-default icon-btn";
  updateSlotPickerWidths();

  const comp = audio.getCompensationDb(s);
  const sign = comp >= 0 ? "+" : "";
  document.getElementById("metaGainComp").innerHTML = `<span class="lbl">COMP:</span> ${sign}${comp.toFixed(1)} dB`;

  const activeSha = audio.slots[s]?.sha256;
  const asset = assets.find((a) => a.sha256 === activeSha);
  if (asset) {
    document.getElementById("metaSR").innerHTML = `<span class="lbl">SR:</span> ${asset.sample_rate || "--"} Hz`;
    document.getElementById("metaDur").innerHTML = `<span class="lbl">DUR:</span> ${formatTime(asset.duration_sec)}`;
    document.getElementById("metaHash").innerHTML = `<span class="lbl">SHA:</span> ${asset.sha256.slice(0, 10)}`;
  }
  renderLibraryTree();
  if (explorer) explorer.render();
}

function updateLufsBadges() {
  const lA = audio.slots.A.lufs;
  const lB = audio.slots.B.lufs;
  document.getElementById("xrayLufsA").innerHTML = `<span class="lbl">A LUFS:</span> ${lA != null ? lA.toFixed(1) : "--"}`;
  document.getElementById("xrayLufsB").innerHTML = `<span class="lbl">B LUFS:</span> ${lB != null ? lB.toFixed(1) : "--"}`;
}

function getProjectRootForSha(sha) {
  if (!sha) return null;
  for (const proj of projectTrees) {
    if (proj.root_sha256 === sha) return proj.root_sha256;
    if ((proj.events || []).some((ev) => ev.sha256 === sha)) return proj.root_sha256;
  }
  const bySha = new Map(assets.map((a) => [a.sha256, a]));
  let cur = sha;
  const visited = new Set();
  while (cur && !visited.has(cur)) {
    visited.add(cur);
    const parent = bySha.get(cur)?.parent_sha256;
    if (parent && bySha.has(parent)) cur = parent;
    else return cur;
  }
  return sha;
}

function populateAssetSelects() {
  // Build strict per-project ordered audio list (root followed only by its own renders)
  const orderedAudio = [];
  const seen = new Set();

  for (const proj of projectTrees) {
    const audioEvents = (proj.events || []).filter((ev) => ev.kind === "audio");
    for (const ev of audioEvents) {
      if (seen.has(ev.sha256)) continue;
      seen.add(ev.sha256);
      orderedAudio.push({
        sha256: ev.sha256,
        root_sha256: proj.root_sha256,
        display_name: ev.title,
        isBranch: ev.role !== "root",
      });
    }
  }
  // Fallback for any asset not yet in projectTrees
  for (const a of assets) {
    if (seen.has(a.sha256)) continue;
    seen.add(a.sha256);
    orderedAudio.push({
      sha256: a.sha256,
      root_sha256: getProjectRootForSha(a.sha256),
      display_name: a.display_name,
      isBranch: Boolean(a.parent_sha256),
    });
  }

  const slotARoot = getProjectRootForSha(audio.slots.A.sha256);

  for (const [slot, id] of [["A", "selectSlotA"], ["B", "selectSlotB"], ["R", "selectSlotR"]]) {
    const sel = document.getElementById(id);
    const currentVal = audio.slots[slot].sha256 || "";
    // Strict rule: Slot B ONLY offers tracks from Slot A's own project branch!
    const list =
      slot === "B" && slotARoot
        ? orderedAudio.filter((a) => a.root_sha256 === slotARoot)
        : orderedAudio;

    sel.innerHTML = `<option value="">-- empty --</option>`;
    for (const a of list) {
      const opt = document.createElement("option");
      opt.value = a.sha256;
      const prefix = a.isBranch ? "   ↳ " : "♪ ";
      opt.textContent = `${prefix}${a.display_name} [${a.sha256.slice(0, 6)}]`;
      if (a.sha256 === currentVal) opt.selected = true;
      sel.appendChild(opt);
    }
  }
}

// --- Chronological Per-Track Project Tree (Audio -> X-Ray Report -> Lyrics -> Renders -> ...) ---
function openReportTab(sha256, title) {
  const tabBtn = document.getElementById("tabBtnReport");
  const frame = document.getElementById("reportViewerFrame");
  document.getElementById("reportTabTitle").textContent = title || "ОТЧЁТ ОБ АНАЛИЗЕ";
  document.getElementById("btnReportTabDlMd").href = `/api/assets/${encodeURIComponent(sha256)}/report?format=md`;
  document.getElementById("btnReportTabDlJson").href = `/api/assets/${encodeURIComponent(sha256)}/report?format=json`;
  document.getElementById("btnReportTabDlHtml").href = `/api/assets/${encodeURIComponent(sha256)}/report?format=html`;
  frame.src = `/api/assets/${encodeURIComponent(sha256)}/report?format=html&inline=true&_t=${Date.now()}`;
  tabBtn.style.display = "";
  tabBtn.click();
}

function fmtShortDate(iso) {
  if (!iso) return "--";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso).slice(0, 16).replace("T", " ");
    const dd = String(d.getDate()).padStart(2, "0");
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mi = String(d.getMinutes()).padStart(2, "0");
    return `${dd}.${mm} ${hh}:${mi}`;
  } catch (_) {
    return "--";
  }
}

function renderLibraryTree() {
  const container = document.getElementById("libraryTree");
  const query = (document.getElementById("librarySearch")?.value || "").trim().toLowerCase();

  if (!projectTrees.length) {
    document.getElementById("libraryCount").textContent = `0 proj · 0 files`;
    container.innerHTML = `<div style="color:var(--text-muted);font-size:10px;padding:6px;">Перетащите аудиофайл в окно или нажмите [+ ИМПОРТ АУДИО].</div>`;
    return;
  }

  // Filter projects by project-level toggles (with versions / with lyrics / from Telegram)
  let filteredProjects = projectTrees.filter((proj) => {
    if (libProjFilters.versions && !(proj.versions_count > 0)) return false;
    if (libProjFilters.lyrics && !proj.has_lyrics) return false;
    if (libProjFilters.telegram && !proj.from_telegram) return false;
    return true;
  });

  // Sort projects
  filteredProjects = [...filteredProjects].sort((a, b) => {
    if (libSortMode === "name_asc") return (a.name || "").localeCompare(b.name || "", undefined, { sensitivity: "base" });
    if (libSortMode === "name_desc") return (b.name || "").localeCompare(a.name || "", undefined, { sensitivity: "base" });
    if (libSortMode === "date_asc") return String(a.latest_at || "").localeCompare(String(b.latest_at || ""));
    return String(b.latest_at || "").localeCompare(String(a.latest_at || ""));
  });

  document.getElementById("libraryCount").textContent = `${filteredProjects.length}/${projectTrees.length} proj · ${assets.length} files`;
  container.innerHTML = "";

  if (!filteredProjects.length) {
    container.innerHTML = `<div style="color:var(--text-muted);font-size:10px;padding:6px;">Нет проектов, подходящих под выбранные фильтры.</div>`;
    return;
  }

  const bindAudioRowActions = (el, ev) => {
    el.querySelectorAll("button[data-assign]").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const slot = btn.dataset.assign;
        document.getElementById(`selectSlot${slot}`).value = ev.sha256;
        await assignSlot(slot, ev.sha256);
        selectAssetMetadata(ev.sha256);
      });
    });
    el.querySelector("button[data-del]")?.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm(`Удалить «${ev.title}» из библиотеки и кэша?`)) return;
      const res = await fetch(`/api/assets/${encodeURIComponent(ev.sha256)}`, { method: "DELETE" });
      if (res.ok) {
        if (selectedAssetSha === ev.sha256) selectedAssetSha = null;
        await refreshAssets();
      } else {
        const err = await res.json().catch(() => ({ detail: "Delete error" }));
        alert(err.detail);
      }
    });
  };

  for (const proj of filteredProjects) {
    const allEvents = proj.events || [];
    const rootEv = allEvents.find((ev) => ev.kind === "audio" && ev.role === "root") || {
      sha256: proj.root_sha256,
      title: proj.name,
      duration_sec: proj.duration_sec || 0,
      subtitle: "",
    };

    const childEvents = allEvents.filter((ev) => {
      if (ev.kind === "audio" && ev.role === "root") return false;
      if (!libFilters[ev.kind]) return false;
      if (!query) return true;
      return (
        proj.name.toLowerCase().includes(query) ||
        ev.title.toLowerCase().includes(query) ||
        (ev.subtitle || "").toLowerCase().includes(query) ||
        ev.sha256.toLowerCase().includes(query)
      );
    });

    const rootMatchesQuery =
      !query ||
      proj.name.toLowerCase().includes(query) ||
      (rootEv.sha256 || "").toLowerCase().includes(query);
    if (!rootMatchesQuery && !childEvents.length) continue;

    // Auto-expand if user is actively searching inside children
    const isExpanded = expandedProjects.has(proj.root_sha256) || (Boolean(query) && childEvents.length > 0);
    const isRootSelected = selectedAssetSha === proj.root_sha256;

    const card = document.createElement("div");
    card.className = `proj-card${isRootSelected ? " is-selected-root" : ""}`;

    const isA = audio.slots.A.sha256 === rootEv.sha256;
    const isB = audio.slots.B.sha256 === rootEv.sha256;
    const isR = audio.slots.R.sha256 === rootEv.sha256;

    // Collapsible Root Project Card with Summary Pills
    const hdr = document.createElement("div");
    hdr.className = "proj-root-hdr";
    hdr.innerHTML = `
      <div class="tree-item-top">
        <span class="tree-item-name" title="${escapeHtml(proj.name)}">
          <span class="proj-chevron" style="color:var(--slot-a);margin-right:4px;">${isExpanded ? "▾" : "▸"}</span>♪ ${escapeHtml(proj.name)}
        </span>
        <div style="display:flex;gap:3px;align-items:center;flex-shrink:0;">
          <span style="color:var(--text-muted);font-size:9px;margin-right:3px;">${formatTime(rootEv.duration_sec).slice(0, 5)}</span>
          <button class="mini-btn ${isA ? "a-on" : ""}" data-assign="A">A</button>
          <button class="mini-btn ${isB ? "b-on" : ""}" data-assign="B">B</button>
          <button class="mini-btn ${isR ? "r-on" : ""}" data-assign="R">R</button>
          <button class="mini-btn del" data-del="1" title="Удалить">×</button>
        </div>
      </div>
      <div class="proj-summary-row">
        <span class="proj-pill ${proj.versions_count > 0 ? "has-val" : ""}">🎚 ${proj.versions_count || 0} верс.</span>
        <span class="proj-pill ${proj.reports_count > 0 ? "has-val" : ""}">📊 ${proj.reports_count || 0} отч.</span>
        ${proj.has_lyrics ? `<span class="proj-pill is-lyr">📝 Lyrics</span>` : ""}
        ${proj.from_telegram ? `<span class="proj-pill is-tg">✈ TG</span>` : ""}
        <span style="margin-left:auto;">${fmtShortDate(proj.latest_at)}</span>
      </div>
    `;
    bindAudioRowActions(hdr, rootEv);
    hdr.addEventListener("click", (e) => {
      if (e.target.tagName === "BUTTON") return;
      if (expandedProjects.has(proj.root_sha256)) {
        expandedProjects.delete(proj.root_sha256);
      } else {
        expandedProjects.add(proj.root_sha256);
      }
      selectAssetMetadata(rootEv.sha256);
    });
    card.appendChild(hdr);

    if (isExpanded && childEvents.length) {
      const chBox = document.createElement("div");
      chBox.className = "proj-children";

      for (const ev of childEvents) {
        if (ev.kind === "audio") {
          const div = document.createElement("div");
          div.className = `tree-item is-branch${selectedAssetSha === ev.sha256 ? " selected" : ""}`;
          const cA = audio.slots.A.sha256 === ev.sha256;
          const cB = audio.slots.B.sha256 === ev.sha256;
          const cR = audio.slots.R.sha256 === ev.sha256;
          div.innerHTML = `
            <div class="tree-item-top">
              <span class="tree-item-name" title="${escapeHtml(ev.title)}">🎚 ${escapeHtml(ev.title)}</span>
              <span style="color:var(--text-muted);font-size:9px;flex-shrink:0;">${formatTime(ev.duration_sec).slice(0, 5)}</span>
            </div>
            <div class="tree-item-actions">
              <span style="font-size:9px;color:var(--text-muted);">${escapeHtml(ev.subtitle)}</span>
              <div style="display:flex;gap:2px;">
                <button class="mini-btn ${cA ? "a-on" : ""}" data-assign="A">A</button>
                <button class="mini-btn ${cB ? "b-on" : ""}" data-assign="B">B</button>
                <button class="mini-btn ${cR ? "r-on" : ""}" data-assign="R">R</button>
                <button class="mini-btn del" data-del="1" title="Удалить">×</button>
              </div>
            </div>
          `;
          div.addEventListener("click", (e) => {
            if (e.target.tagName === "BUTTON") return;
            selectAssetMetadata(ev.sha256);
          });
          bindAudioRowActions(div, ev);
          chBox.appendChild(div);
        } else if (ev.kind === "report") {
          // Compact single-line report bar (no full card height needed)
          const row = document.createElement("div");
          row.className = "tree-item-compact";
          row.title = `${ev.title} — ${ev.subtitle}`;
          row.innerHTML = `
            <span style="color:var(--slot-a);white-space:nowrap;">📊 Отчёт</span>
            <span class="compact-meta">${escapeHtml(ev.subtitle)}</span>
            <span class="mini-btn a-on" style="font-size:8px;padding:1px 4px;">ОТКРЫТЬ</span>
          `;
          row.addEventListener("click", () => openReportTab(ev.sha256, ev.title));
          chBox.appendChild(row);
        } else if (ev.kind === "lyrics") {
          // Compact single-line lyrics bar
          const row = document.createElement("div");
          row.className = "tree-item-compact is-lyrics";
          row.title = ev.subtitle;
          row.innerHTML = `
            <span style="color:var(--slot-r);white-space:nowrap;">📝 Lyrics</span>
            <span class="compact-meta">${escapeHtml(ev.subtitle)}</span>
            <span class="mini-btn r-on" style="font-size:8px;padding:1px 4px;">В СТУДИЮ</span>
          `;
          row.addEventListener("click", async () => {
            document.getElementById("selectSlotA").value = ev.sha256;
            await assignSlot("A", ev.sha256);
            document.querySelector('.tab-nav-btn[data-tab="studio"]')?.click();
            const p04 = document.querySelector('.kaw-panel[data-panel="p04"]');
            if (p04) {
              p04.classList.remove("is-collapsed");
              p04.querySelector(".panel-toggle-glyph").textContent = "-";
            }
          });
          chBox.appendChild(row);
        }
      }
      card.appendChild(chBox);
    }

    container.appendChild(card);
  }
}

// --- Compact File Metadata & X-Ray Inspector ---
async function selectAssetMetadata(sha256) {
  selectedAssetSha = sha256;
  renderLibraryTree();
  await fetchXrayForSha(sha256);
  renderMetadataCard();
}

async function fetchXrayForSha(sha256) {
  if (!sha256) return null;
  const res = await fetch(`/api/assets/${encodeURIComponent(sha256)}/xray`);
  if (!res.ok) return null;
  const data = await res.json();
  xrayCache[sha256] = data;

  // Apply accurate ITU-R BS.1770 LUFS & spectrogram image to slots if loaded
  if (data.ready) {
    for (const s of ["A", "B", "R"]) {
      if (audio.slots[s].sha256 === sha256) {
        if (typeof data.summary?.integrated_lufs === "number") {
          audio.slots[s].lufs = data.summary.integrated_lufs;
          audio.updateSlotGains();
          updateLufsBadges();
          updateSlotButtons();
        }
        if ((s === "A" || s === "B") && data.spectrogram_url) {
          visuals.setSpectrogramImage(s, data.spectrogram_url);
        }
      }
    }
  }
  return data;
}

function renderMetadataCard() {
  const tbl = document.getElementById("fileMetaTable");
  const verdictBox = document.getElementById("fileVerdictBox");
  const asset = assets.find((a) => a.sha256 === selectedAssetSha);

  if (!asset) {
    tbl.innerHTML = `<tr><td>File</td><td>--</td></tr><tr><td>Format</td><td>--</td></tr>`;
    verdictBox.style.display = "none";
    return;
  }

  const meta = asset.metadata || {};
  const tags = meta.tags || {};
  const xray = xrayCache[asset.sha256]?.ready ? xrayCache[asset.sha256].summary : null;
  const sizeMb = meta.size_bytes ? `${(meta.size_bytes / (1024 * 1024)).toFixed(2)} MB` : "--";
  const kbps = meta.bit_rate ? `${Math.round(meta.bit_rate / 1000)} kbps` : "--";

  const rows = [
    ["File", meta.original_filename || asset.display_name],
    ["Stored At", asset.abs_file_path || asset.file_path],
    ["SHA-256", asset.sha256.slice(0, 16) + "..."],
    ["Format", `${(meta.codec || "-").toUpperCase()} · ${asset.sample_rate} Hz · ${asset.channels}ch · ${kbps}`],
    ["Size / Dur", `${sizeMb} · ${formatTime(asset.duration_sec)}`],
  ];

  if (xray) {
    rows.push(["LUFS / TP", `${xray.integrated_lufs} LUFS · ${xray.true_peak_dbtp} dBTP`]);
    rows.push(["Crest / Ph", `${xray.crest_factor_db} dB · Corr ${xray.phase_correlation}`]);
    rows.push(["BPM / Key", `${xray.bpm} BPM · ${xray.key}`]);
  } else {
    rows.push(["X-Ray", "Не выполнен (нажмите RUN X-RAY)"]);
  }

  tbl.innerHTML = rows
    .map(([k, v]) => `<tr><td>${escapeHtml(k)}</td><td>${escapeHtml(v)}</td></tr>`)
    .join("");

  // Populate editable metadata form for this specific track/render
  document.getElementById("edDisplayName").value = asset.display_name || "";
  document.getElementById("edProjectGroup").value = asset.project_group || "";
  document.getElementById("edTagTitle").value = tags.title || asset.display_name || "";
  document.getElementById("edTagArtist").value = tags.artist || "";
  document.getElementById("edTagAlbum").value = tags.album || asset.project_group || "";
  document.getElementById("edTagGenre").value = tags.genre || "";
  document.getElementById("edTagDate").value = tags.date || "";
  document.getElementById("edTagComment").value = tags.comment || "";

  if (xray?.verdict?.length) {
    verdictBox.style.display = "flex";
    verdictBox.innerHTML =
      `<div style="color:var(--text-muted);text-transform:uppercase;font-size:9px;">TECHNICAL VERDICT</div>` +
      xray.verdict.map((line) => `<div>• ${escapeHtml(line)}</div>`).join("");
  } else {
    verdictBox.style.display = "none";
  }
}

async function refreshAssets() {
  const [res, treeRes] = await Promise.all([fetch("/api/assets"), fetch("/api/library/timeline-tree")]);
  const data = await res.json();
  assets = data.assets || [];
  storageDirs = data.storage_dirs || {};
  if (treeRes.ok) {
    projectTrees = (await treeRes.json()).projects || [];
  }
  const mpEl = document.getElementById("lblMediaPoolPath");
  const rnEl = document.getElementById("lblRendersPath");
  if (mpEl) mpEl.textContent = storageDirs.media_pool || "--";
  if (rnEl) rnEl.textContent = storageDirs.renders || "--";
  populateAssetSelects();
  if (!selectedAssetSha && assets.length) {
    selectedAssetSha = assets[0].sha256;
  }
  renderLibraryTree();
  if (explorer) await explorer.refresh();
  if (mobileCtrl) mobileCtrl.renderLibrary();
  if (selectedAssetSha) {
    await fetchXrayForSha(selectedAssetSha);
    renderMetadataCard();
  }
}

async function assignSlot(slot, sha256) {
  // Enforce same-branch A/B pairing:
  // - Changing Slot A to another project clears Slot B if Slot B belongs to a different project
  // - Assigning Slot B from another project switches Slot A to that project's root track first
  if (slot === "A" && sha256 && audio.slots.B.sha256) {
    const rootA = getProjectRootForSha(sha256);
    const rootB = getProjectRootForSha(audio.slots.B.sha256);
    if (rootA && rootB && rootA !== rootB) {
      await audio.loadSlot("B", null);
      visuals.setSpectrogramImage("B", null);
      if (audio.activeSlot === "B") audio.setActiveSlot("A");
    }
  } else if (slot === "B" && sha256 && audio.slots.A.sha256) {
    const rootA = getProjectRootForSha(audio.slots.A.sha256);
    const rootB = getProjectRootForSha(sha256);
    if (rootA && rootB && rootA !== rootB) {
      await assignSlot("A", rootB);
    }
  }

  await audio.loadSlot(slot, sha256 || null);
  if (slot === "A" || slot === "B") {
    visuals.setSpectrogramImage(slot, null);
  }
  populateAssetSelects();
  updateLufsBadges();
  updateSlotButtons();
  if (sha256) {
    await fetchXrayForSha(sha256);
    if (slot === "A") {
      selectedAssetSha = sha256;
      renderMetadataCard();
      if (beatGridCtrl) await beatGridCtrl.loadForAsset(sha256);
      if (stemsMidiCtrl) await stemsMidiCtrl.loadForAsset(sha256);
      const asset = assets.find((a) => a.sha256 === sha256);
      if (asset) {
        const ed = document.getElementById("lyricsEditor");
        ed.value = asset.lyrics_text || "";
        resetLyricsHistory(ed.value);
        renderLyricsPreview();
      }
    }
  }
}

const IMPORT_MEDIA_EXTS = new Set([".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".aiff", ".opus", ".mp4", ".mkv", ".mov", ".webm", ".avi"]);
const IMPORT_SUB_EXTS = new Set([".srt", ".vtt", ".lrc"]);

function getFileExtLower(name) {
  const idx = (name || "").lastIndexOf(".");
  return idx >= 0 ? name.slice(idx).toLowerCase() : "";
}

function getFileStemLower(name) {
  const base = (name || "").split(/[\\/]/).pop() || "";
  const idx = base.lastIndexOf(".");
  return (idx > 0 ? base.slice(0, idx) : base).trim().toLowerCase();
}

function setBatchStatus(text, isWarn = false, autoHideMs = 0) {
  const el = document.getElementById("batchImportStatus");
  if (!el) return;
  if (!text) {
    el.style.display = "none";
    el.textContent = "";
    return;
  }
  el.style.display = "inline-flex";
  el.className = isWarn ? "inline-metric warn" : "inline-metric ok";
  el.textContent = text;
  if (autoHideMs > 0) {
    const snap = text;
    setTimeout(() => {
      if (el.textContent === snap) el.style.display = "none";
    }, autoHideMs);
  }
}

async function collectFilesFromDataTransfer(dt) {
  const items = Array.from(dt?.items || []);
  const entries = items
    .map((it) => (typeof it.webkitGetAsEntry === "function" ? it.webkitGetAsEntry() : null))
    .filter(Boolean);
  if (!entries.length) {
    return Array.from(dt?.files || []);
  }
  const out = [];
  const walk = async (entry) => {
    if (entry.isFile) {
      await new Promise((resolve) => {
        entry.file((f) => { out.push(f); resolve(); }, () => resolve());
      });
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      await new Promise((resolve) => {
        const readBatch = () => {
          reader.readEntries(async (batch) => {
            if (!batch || !batch.length) return resolve();
            for (const child of batch) await walk(child);
            readBatch();
          }, () => resolve());
        };
        readBatch();
      });
    }
  };
  for (const ent of entries) await walk(ent);
  return out;
}

async function importBatch(rawFiles) {
  const list = Array.from(rawFiles || []);
  if (!list.length) return;

  const mediaFiles = [];
  const subFiles = [];
  let skipped = 0;

  for (const f of list) {
    const ext = getFileExtLower(f.name);
    if (IMPORT_MEDIA_EXTS.has(ext)) mediaFiles.push(f);
    else if (IMPORT_SUB_EXTS.has(ext)) subFiles.push(f);
    else skipped++;
  }

  if (!mediaFiles.length && !subFiles.length) {
    setBatchStatus(`SKIPPED: ${skipped} unsupported`, true, 5000);
    return;
  }

  const isMulti = mediaFiles.length > 1;
  let imported = 0;
  let duplicates = 0;
  let failed = 0;
  let subsBound = 0;
  let lastAsset = null;
  const importedByStem = new Map();

  for (let i = 0; i < mediaFiles.length; i++) {
    const file = mediaFiles[i];
    setBatchStatus(`IMPORTING ${i + 1} / ${mediaFiles.length}: ${file.name}`);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("auto_xray", isMulti ? "false" : "true");
      const res = await fetch("/api/assets/import", { method: "POST", body: form });
      if (!res.ok) {
        failed++;
        if (!isMulti) {
          const err = await res.json().catch(() => ({ detail: "Import error" }));
          alert(`Ошибка импорта: ${err.detail}`);
        }
        continue;
      }
      const data = await res.json();
      if (data.deduplicated) duplicates++;
      else imported++;
      if (data.asset) {
        lastAsset = data.asset;
        importedByStem.set(getFileStemLower(file.name), data.asset.sha256);
        importedByStem.set((data.asset.display_name || "").trim().toLowerCase(), data.asset.sha256);
      }
    } catch {
      failed++;
    }
  }

  // Pass 2: bind matching .srt / .vtt / .lrc files to newly imported or existing assets by stem
  if (subFiles.length) {
    for (const a of assets) {
      const st = (a.display_name || "").trim().toLowerCase();
      if (st && !importedByStem.has(st)) importedByStem.set(st, a.sha256);
    }
    for (const sf of subFiles) {
      const stem = getFileStemLower(sf.name);
      const targetSha = importedByStem.get(stem) || (subFiles.length === 1 && !mediaFiles.length ? (selectedAssetSha || audio.slots.A.sha256) : null);
      if (!targetSha) {
        skipped++;
        continue;
      }
      try {
        const form = new FormData();
        form.append("file", sf);
        const res = await fetch(`/api/assets/${encodeURIComponent(targetSha)}/subtitles/import`, { method: "POST", body: form });
        if (res.ok) subsBound++;
        else failed++;
      } catch {
        failed++;
      }
    }
  }

  await refreshAssets();
  if (lastAsset) {
    const selA = document.getElementById("selectSlotA");
    if (selA) selA.value = lastAsset.sha256;
    await assignSlot("A", lastAsset.sha256);
    await selectAssetMetadata(lastAsset.sha256);
  } else if (subsBound > 0 && selectedAssetSha) {
    await selectAssetMetadata(selectedAssetSha);
  }

  const parts = [];
  if (imported) parts.push(`OK: ${imported}`);
  if (duplicates) parts.push(`DUP: ${duplicates}`);
  if (subsBound) parts.push(`SUBS: ${subsBound}`);
  if (skipped) parts.push(`SKIP: ${skipped}`);
  if (failed) parts.push(`ERR: ${failed}`);
  setBatchStatus(parts.join(" · ") || "DONE", failed > 0, 8000);
}

async function importFile(file) {
  await importBatch([file]);
}

// --- Lyrics, Subtitles & Karaoke Sync Pad ---
function fmtLrcSec(sec) {
  sec = Math.max(0, sec || 0);
  const mm = String(Math.floor(sec / 60)).padStart(2, "0");
  const ss = String(Math.floor(sec % 60)).padStart(2, "0");
  const cs = String(Math.min(99, Math.round((sec - Math.floor(sec)) * 100))).padStart(2, "0");
  return `${mm}:${ss}.${cs}`;
}

function getEditorCurrentLineInfo(ed) {
  const val = ed.value || "";
  const pos = ed.selectionStart || 0;
  const lines = val.split("\n");
  let offset = 0;
  for (let i = 0; i < lines.length; i++) {
    const end = offset + lines[i].length;
    if (pos <= end || i === lines.length - 1) {
      return { lines, index: i, lineStart: offset, lineEnd: end };
    }
    offset = end + 1;
  }
  return { lines, index: 0, lineStart: 0, lineEnd: 0 };
}

function stripExistingTimecode(line) {
  return line
    .replace(/^\s*\[\d{1,2}:\d{2}(?:\.\d{1,3})?\s*(?:->|-->|-)\s*\d{1,2}:\d{2}(?:\.\d{1,3})?\]\s*/, "")
    .replace(/^\s*\[\d{1,2}:\d{2}(?:\.\d{1,3})?\]\s*/, "");
}

function renderLyricsPreview() {
  const ed = document.getElementById("lyricsEditor");
  const prev = document.getElementById("lyricsPreview");
  const font = document.getElementById("lyricsFont").value;
  const size = document.getElementById("lyricsSize").value;
  const line = document.getElementById("lyricsLine").value;

  ed.style.fontFamily = font;
  ed.style.fontSize = `${size}px`;
  ed.style.lineHeight = line;
  prev.style.fontFamily = font;
  prev.style.fontSize = `${size}px`;
  prev.style.lineHeight = line;
  document.getElementById("lyricsSizeVal").textContent = `${size}px`;

  prev.innerHTML = "";
  parsedCueElements = [];
  const lines = (ed.value || "").split("\n");
  const rangeRegex = /\[(\d{1,2}):(\d{2})(?:\.(\d+))?\s*(?:->|-->|-)\s*(\d{1,2}):(\d{2})(?:\.(\d+))?\]/;
  const singleRegex = /\[(\d{1,2}):(\d{2})(?:\.(\d+))?\]/;

  for (const text of lines) {
    const div = document.createElement("div");
    div.className = "lyric-line";
    const rm = text.match(rangeRegex);
    const sm = !rm ? text.match(singleRegex) : null;
    if (rm) {
      const start = parseInt(rm[1], 10) * 60 + parseInt(rm[2], 10) + (rm[3] ? parseFloat("0." + rm[3]) : 0);
      const end = parseInt(rm[4], 10) * 60 + parseInt(rm[5], 10) + (rm[6] ? parseFloat("0." + rm[6]) : 0);
      div.classList.add("clickable");
      const badge = document.createElement("span");
      badge.className = "tc-badge";
      badge.textContent = rm[0];
      div.appendChild(badge);
      div.appendChild(document.createTextNode(text.replace(rm[0], "").trimStart()));
      div.addEventListener("click", () => {
        audio.seek(start);
        audio.setLoop(true, start, Math.max(start + 0.2, end));
        document.getElementById("btnLoop").className = "menu-active warn-active icon-btn";
        document.getElementById("loopRangeLabel").textContent = `LOOP: ${formatTime(start)} → ${formatTime(end)}`;
      });
      parsedCueElements.push({ start, end, el: div });
    } else if (sm) {
      const start = parseInt(sm[1], 10) * 60 + parseInt(sm[2], 10) + (sm[3] ? parseFloat("0." + sm[3]) : 0);
      div.classList.add("clickable");
      const badge = document.createElement("span");
      badge.className = "tc-badge";
      badge.textContent = sm[0];
      div.appendChild(badge);
      div.appendChild(document.createTextNode(text.replace(sm[0], "").trimStart()));
      div.addEventListener("click", () => audio.seek(start));
      parsedCueElements.push({ start, end: start + 4.0, el: div });
    } else {
      div.textContent = text || " ";
    }
    prev.appendChild(div);
  }
}

function updateKaraokeHighlight(curSec) {
  for (const c of parsedCueElements) {
    const active = curSec >= c.start && curSec <= c.end;
    c.el.classList.toggle("is-now-singing", active);
  }
}

async function saveLyricsToDb() {
  const sha = audio.slots.A.sha256 || selectedAssetSha;
  if (!sha) return;
  const text = document.getElementById("lyricsEditor").value;
  const statusEl = document.getElementById("lyricsSaveStatus");
  statusEl.textContent = "SAVING...";
  statusEl.className = "panel-status-pill warn";
  const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/lyrics`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lyrics_text: text }),
  });
  if (res.ok) {
    const asset = assets.find((a) => a.sha256 === sha);
    if (asset) asset.lyrics_text = text;
    statusEl.textContent = "SYNCED";
    statusEl.className = "panel-status-pill ok";
  } else {
    statusEl.textContent = "ERROR";
    statusEl.className = "panel-status-pill err";
  }
}

// --- System Health & Engines ---
async function loadSystemAndEngines() {
  const [hRes, eRes] = await Promise.all([fetch("/api/system/health"), fetch("/api/engines")]);
  const health = await hRes.json();
  const engData = await eRes.json();

  const toolsOk = health.tools.uv && health.tools.ffmpeg && health.tools.ffprobe;
  const sysBadge = document.getElementById("sysHealthBadge");
  sysBadge.className = `inline-metric ${toolsOk ? "ok" : "warn"}`;
  sysBadge.innerHTML = `<span class="lbl">SYS:</span> uv:${health.tools.uv ? "OK" : "NO"} · ffmpeg:${health.tools.ffmpeg ? "OK" : "NO"}`;

  const gpuBadge = document.getElementById("gpuHealthBadge");
  if (health.gpu?.available) {
    gpuBadge.className = "inline-metric ok";
    gpuBadge.innerHTML = `<span class="lbl">GPU:</span> ${health.gpu.name} (${health.gpu.vram_used_mb}/${health.gpu.vram_total_mb} MB)`;
  } else {
    gpuBadge.className = "inline-metric warn";
    gpuBadge.innerHTML = `<span class="lbl">GPU:</span> CPU ONLY`;
  }

  if (settingsCtrl) {
    settingsCtrl.renderEngines(engData.engines || []);
  }
  if (stemsMidiCtrl) {
    stemsMidiCtrl.updateEngineButtons(engData.engines || []);
  }
  // Strict module visibility rule:
  // Active (status === "READY" + enabled) -> panel visible in Studio (even collapsed)
  // Disabled or not installed -> panel hidden from Studio
  const catEnabled = {};
  for (const e of engData.engines || []) {
    const isActive = e.status === "READY" && e.enabled !== 0;
    catEnabled[e.category] = Boolean(catEnabled[e.category] || isActive);
  }
  document.querySelectorAll(".kaw-panel[data-engine-cat]").forEach((panel) => {
    const cat = panel.dataset.engineCat;
    if (cat in catEnabled) {
      panel.style.display = catEnabled[cat] ? "" : "none";
    }
  });
}

// --- WebSocket ---
function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws/events`);
  ws.onmessage = async (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      const p = msg.payload || {};
      if (msg.event === "asset_imported" || msg.event === "asset_deleted") {
        await refreshAssets();
      } else if (msg.event === "jobs_snapshot") {
        activeJobsMap.clear();
        for (const j of p.jobs || []) activeJobsMap.set(j.job_id, j);
        if (mobileCtrl) mobileCtrl.updateActiveJobsBanner(Array.from(activeJobsMap.values()));
        if (p.control) updateControlBanner(p.control);
        if (p.bot) applyBotStatusUI(p.bot);
      } else if (msg.event === "bot_status") {
        applyBotStatusUI(p);
      } else if (msg.event === "bot_log") {
        const box = document.getElementById("botLogsBox");
        if (box && p.line) {
          box.textContent += p.line + "\n";
          box.scrollTop = box.scrollHeight;
        }
      } else if (msg.event === "control_changed") {
        updateControlBanner(p);
      } else if (msg.event === "job_progress") {
        if (p.job_id) activeJobsMap.set(p.job_id, p);
        if (mobileCtrl) mobileCtrl.updateActiveJobsBanner(Array.from(activeJobsMap.values()));
        if (p.task_type === "master") {
          const mp = document.getElementById("masterStatusPill");
          if (mp) {
            mp.textContent = `MASTER ${p.progress ?? 0}% · ${p.stage || ""}`;
            mp.className = "panel-status-pill warn";
          }
        } else if (p.task_type === "stems" || p.task_type === "midi") {
          const sp = document.getElementById("p03Status");
          if (sp) {
            sp.textContent = `${p.task_type.toUpperCase()} ${p.progress ?? 0}% · ${p.stage || ""}`;
            sp.className = "panel-status-pill warn";
          }
        } else {
          const bar = document.getElementById("xrayProgressBar");
          bar.style.display = "block";
          bar.textContent = `X-RAY [${p.progress ?? 0}%] ${p.stage || ""}`;
          document.getElementById("p01Status").textContent = `X-RAY ${p.progress ?? 0}%`;
          document.getElementById("p01Status").className = "panel-status-pill warn";
        }
      } else if (msg.event === "master_done") {
        const mp = document.getElementById("masterStatusPill");
        if (mp) {
          mp.textContent = `DONE: ${p.summary?.output_lufs ?? "--"} LUFS / ${p.summary?.output_true_peak_dbtp ?? "--"} dBTP`;
          mp.className = "panel-status-pill ok";
        }
        await refreshAssets();
        if (p.render_sha256) {
          const curA = audio.slots.A.sha256;
          const sameBranch = !curA || getProjectRootForSha(p.render_sha256) === getProjectRootForSha(curA);
          if (sameBranch) {
            document.getElementById("selectSlotB").value = p.render_sha256;
            await assignSlot("B", p.render_sha256);
            if (typeof p.summary?.output_lufs === "number") {
              audio.slots.B.lufs = p.summary.output_lufs;
              audio.updateSlotGains();
              updateLufsBadges();
            }
            audio.setActiveSlot("B");
            updateSlotButtons();
          }
        }
        if (settingsCtrl) {
          settingsCtrl.loadPerf();
          settingsCtrl.loadStorage();
        }
      } else if (msg.event === "engine_log") {
        if (settingsCtrl && p.line) settingsCtrl.appendEngineLog(p.line);
      } else if (msg.event === "engine_status") {
        await loadSystemAndEngines();
        if (settingsCtrl) settingsCtrl.loadStorage();
      } else if (msg.event === "job_done") {
        if (p.job_id) activeJobsMap.delete(p.job_id);
        if (mobileCtrl) mobileCtrl.updateActiveJobsBanner(Array.from(activeJobsMap.values()));
        if (p.task_type === "stems" || p.task_type === "midi") {
          if (p.sha256 && stemsMidiCtrl) await stemsMidiCtrl.loadForAsset(p.sha256);
          const p03 = document.querySelector('.kaw-panel[data-panel="p03"]');
          if (p03 && p03.classList.contains("is-collapsed")) p03.classList.add("has-update");
        } else {
          document.getElementById("xrayProgressBar").style.display = "none";
          document.getElementById("p01Status").textContent = "X-RAY READY";
          document.getElementById("p01Status").className = "panel-status-pill ok";
          if (p.sha256) {
            await fetchXrayForSha(p.sha256);
            if (selectedAssetSha === p.sha256) renderMetadataCard();
            if (explorer) await explorer.refresh();
          }
        }
        if (settingsCtrl) {
          settingsCtrl.loadPerf();
          settingsCtrl.loadStorage();
        }
      } else if (msg.event === "job_error") {
        const bar = document.getElementById("xrayProgressBar");
        bar.style.display = "block";
        bar.style.color = "var(--border-err)";
        bar.textContent = `ERROR: ${p.error || "Worker failed"}`;
        document.getElementById("p01Status").textContent = "X-RAY ERR";
        document.getElementById("p01Status").className = "panel-status-pill err";
      }
    } catch (_) {}
  };
  ws.onclose = () => setTimeout(connectWebSocket, 3000);
}

let lastBotStatus = { running: false, status: "STOPPED" };

function applyBotStatusUI(st) {
  if (!st) return;
  lastBotStatus = st;
  const tabBtn = document.getElementById("tabBtnTelegram");
  const dot = document.getElementById("tgStatusDot");
  const pill = document.getElementById("tgTabStatusPill");
  const ownerBadge = document.getElementById("tgOwnerBadge");
  const tokBadge = document.getElementById("cfgBotTokenBadge");

  // Show dynamic TELEGRAM tab whenever bot is running (Attach mode!) OR enabled in Settings
  if (tabBtn) {
    tabBtn.style.display = st.running || st.enabled_in_config ? "" : "none";
  }
  if (dot) {
    dot.className = "tg-dot";
    if (st.status === "BUSY" || st.status === "STARTING") dot.classList.add("busy");
    else if (st.status === "ERROR") dot.classList.add("err");
    else if (st.status === "STOPPED") dot.style.opacity = "0.35";
    else dot.style.opacity = "1";
    dot.title = `${st.status}${st.detail ? ": " + st.detail : ""}`;
  }
  if (pill) {
    pill.textContent = `${st.status}${st.pid ? " · PID " + st.pid : ""}`;
    pill.className = `panel-status-pill ${st.status === "IDLE" ? "ok" : st.status === "ERROR" ? "err" : st.running ? "warn" : ""}`;
  }
  if (ownerBadge) {
    ownerBadge.innerHTML = `<span class="lbl">OWNER:</span> ${escapeHtml(st.owner_telegram_id || "NOT PAIRED")}`;
  }
  if (tokBadge) {
    tokBadge.textContent = st.token_configured ? "TOKEN SAVED" : "NO TOKEN";
    tokBadge.className = `panel-status-pill ${st.token_configured ? "ok" : "warn"}`;
  }
  if (st.pair_code) {
    document.getElementById("tgPairCodeBox").style.display = "";
    document.getElementById("tgPairCodeVal").textContent = st.pair_code;
  }

  // Sync Start / Stop Bot button states in both Settings and Telegram tab
  const isRunning = Boolean(st.running);
  for (const id of ["btnSettingsStartBot", "btnTgStart"]) {
    const btn = document.getElementById(id);
    if (!btn) continue;
    btn.disabled = isRunning;
    btn.className = isRunning ? "menu-disabled" : "menu-active";
  }
  for (const id of ["btnSettingsStopBot", "btnTgStop"]) {
    const btn = document.getElementById(id);
    if (!btn) continue;
    btn.disabled = !isRunning;
    btn.className = isRunning ? "menu-active warn-active" : "menu-disabled";
  }
  if (Array.isArray(st.logs)) {
    const box = document.getElementById("botLogsBox");
    if (box) {
      box.textContent = st.logs.join("\n") + (st.logs.length ? "\n" : "");
      box.scrollTop = box.scrollHeight;
    }
  }
}

function updateControlBanner(ctrl) {
  const banner = document.getElementById("controlLeaseBanner");
  if (!banner) return;
  const iAmController = !ctrl?.controller_id || ctrl.controller_id === CLIENT_ID;
  if (!isLocalClient && !iAmController) {
    banner.classList.add("visible");
  } else if (ctrl?.controller_id && ctrl.controller_id !== CLIENT_ID) {
    banner.classList.add("visible");
  } else {
    banner.classList.remove("visible");
  }
}

// --- Init & Event Bindings ---
async function init() {
  const themeMgr = new ThemeManager(() => {
    if (visuals) visuals.tick();
  });
  await themeMgr.init();

  visuals = new VisualEngine(
    audio,
    (sec) => audio.seek(sec),
    (start, end) => {
      audio.setLoop(true, start, end);
      document.getElementById("btnLoop").className = "menu-active warn-active icon-btn";
      document.getElementById("loopRangeLabel").textContent = `LOOP: ${formatTime(start)} → ${formatTime(end)}`;
    }
  );

  function switchTab(target) {
    document.querySelectorAll(".tab-nav-btn").forEach((b) => {
      b.className = b.dataset.tab === target ? "menu-active tab-nav-btn" : "menu-default tab-nav-btn";
    });
    document.querySelectorAll(".tab-view").forEach((v) => {
      v.classList.toggle("active", v.id === `tab-${target}`);
    });
    if (target === "studio" && visuals) {
      visuals.tick();
    } else if (target === "settings" && settingsCtrl) {
      settingsCtrl.loadStorage();
      settingsCtrl.loadPerf();
    }
  }

  // Top-level tabs: Библиотека / Студия / Настройки / (Telegram)
  document.querySelectorAll(".tab-nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.getElementById("librarySearch").addEventListener("input", renderLibraryTree);

  // Desktop Library chronological filters (Audio / Reports / Lyrics)
  const bindLibFlt = (id, key) => {
    document.getElementById(id)?.addEventListener("click", (e) => {
      libFilters[key] = !libFilters[key];
      e.target.className = libFilters[key] ? "menu-active" : "menu-default";
      renderLibraryTree();
    });
  };
  bindLibFlt("libFltAudio", "audio");
  bindLibFlt("libFltReport", "report");
  bindLibFlt("libFltLyrics", "lyrics");

  const bindProjFlt = (id, key) => {
    document.getElementById(id)?.addEventListener("click", (e) => {
      libProjFilters[key] = !libProjFilters[key];
      e.target.className = libProjFilters[key] ? "menu-active" : "menu-default";
      renderLibraryTree();
    });
  };
  bindProjFlt("libProjVersions", "versions");
  bindProjFlt("libProjLyrics", "lyrics");
  bindProjFlt("libProjTg", "telegram");

  const sortSel = document.getElementById("libSortSelect");
  if (sortSel) {
    sortSel.value = libSortMode;
    sortSel.addEventListener("change", () => {
      libSortMode = sortSel.value;
      try { localStorage.setItem("kaw_lib_sort", libSortMode); } catch (_) {}
      renderLibraryTree();
    });
  }

  document.getElementById("btnLibToggleAll")?.addEventListener("click", (e) => {
    const allOpen = projectTrees.length > 0 && projectTrees.every((p) => expandedProjects.has(p.root_sha256));
    if (allOpen) {
      expandedProjects.clear();
      e.target.textContent = "▾ ВСЕ";
    } else {
      for (const p of projectTrees) expandedProjects.add(p.root_sha256);
      e.target.textContent = "▸ ВСЕ";
    }
    renderLibraryTree();
  });

  document.getElementById("btnCloseReportTab")?.addEventListener("click", () => {
    document.getElementById("tabBtnReport").style.display = "none";
    document.getElementById("reportViewerFrame").src = "about:blank";
    switchTab("library");
  });

  // Studio single-column Far/Ranger Project Explorer
  explorer = new ProjectExplorer({
    onLoadSlotA: async (sha) => {
      document.getElementById("selectSlotA").value = sha;
      await assignSlot("A", sha);
    },
    onLoadSlotB: async (sha) => {
      document.getElementById("selectSlotB").value = sha;
      await assignSlot("B", sha);
    },
    onOpenVirtual: async (entry) => {
      if (entry.type === "virtual_meta") {
        await selectAssetMetadata(entry.sha256);
        switchTab("library");
      } else if (entry.type === "virtual_lyrics") {
        const p04 = document.querySelector('.kaw-panel[data-panel="p04"]');
        if (p04) {
          p04.classList.remove("is-collapsed");
          p04.querySelector(".panel-toggle-glyph").textContent = "-";
          p04.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
        const a = assets.find((x) => x.sha256 === entry.sha256);
        if (a) {
          document.getElementById("lyricsEditor").value = a.lyrics_text || "";
          renderLyricsPreview();
        }
      } else if (entry.type === "virtual_xray") {
        if (!entry.ready) {
          await fetch(`/api/assets/${encodeURIComponent(entry.sha256)}/xray`, { method: "POST" });
        }
        const p01 = document.querySelector('.kaw-panel[data-panel="p01"]');
        if (p01) {
          p01.classList.remove("is-collapsed");
          p01.querySelector(".panel-toggle-glyph").textContent = "-";
        }
        document.getElementById("btnDualModeSpecA").click();
      }
    },
    getActiveState: () => ({
      slotA: audio.slots.A.sha256,
      slotB: audio.slots.B.sha256,
      slotR: audio.slots.R.sha256,
      metaSha: selectedAssetSha,
      lyricsOpen: !document.querySelector('.kaw-panel[data-panel="p04"]')?.classList.contains("is-collapsed"),
      xrayOpen: !document.querySelector('.kaw-panel[data-panel="p01"]')?.classList.contains("is-collapsed"),
    }),
  });

  // Settings Control Center + dynamic Telegram tab
  settingsCtrl = new SettingsController(
    () => loadSystemAndEngines(),
    (tgEnabled) => {
      const btn = document.getElementById("tabBtnTelegram");
      btn.style.display = tgEnabled ? "" : "none";
      if (!tgEnabled && document.getElementById("tab-telegram").classList.contains("active")) {
        switchTab("settings");
      }
    }
  );

  // Run X-Ray manually
  document.getElementById("btnRunXraySide").addEventListener("click", async () => {
    const sha = selectedAssetSha || audio.slots.A.sha256;
    if (!sha) return alert("Сначала выберите или импортируйте аудиофайл.");
    const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/xray?force=true`, { method: "POST" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "X-Ray error" }));
      alert(err.detail);
    }
  });

  // Reveal folders & selected file in Windows Explorer
  const revealPath = async (p) => {
    if (!p) return;
    await fetch("/api/system/reveal-in-explorer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: p }),
    });
  };
  document.getElementById("btnOpenMediaPool").addEventListener("click", () => revealPath(storageDirs.media_pool));
  document.getElementById("btnOpenRendersDir").addEventListener("click", () => revealPath(storageDirs.renders));
  document.getElementById("btnRevealSelectedFile").addEventListener("click", () => {
    const a = assets.find((x) => x.sha256 === selectedAssetSha);
    if (a?.abs_file_path) revealPath(a.abs_file_path);
  });

  // Save edited metadata for selected asset / render
  document.getElementById("btnSaveAssetMeta").addEventListener("click", async () => {
    if (!selectedAssetSha) return alert("Выберите файл или версию в дереве библиотеки.");
    const payload = {
      display_name: document.getElementById("edDisplayName").value.trim(),
      project_group: document.getElementById("edProjectGroup").value.trim(),
      tags: {
        title: document.getElementById("edTagTitle").value.trim(),
        artist: document.getElementById("edTagArtist").value.trim(),
        album: document.getElementById("edTagAlbum").value.trim(),
        genre: document.getElementById("edTagGenre").value.trim(),
        date: document.getElementById("edTagDate").value.trim(),
        comment: document.getElementById("edTagComment").value.trim(),
      },
    };
    const res = await fetch(`/api/assets/${encodeURIComponent(selectedAssetSha)}/metadata`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      document.getElementById("metaEditStatus").textContent = "СОХРАНЕНО";
      setTimeout(() => (document.getElementById("metaEditStatus").textContent = ""), 2500);
      await refreshAssets();
    }
  });

  // Direct audio version export from Library
  document.querySelectorAll(".lib-export-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sha = selectedAssetSha || audio.slots.A.sha256;
      if (!sha) return alert("Выберите трек или рендер в библиотеке.");
      window.location.href = `/api/assets/${encodeURIComponent(sha)}/export?format=${encodeURIComponent(btn.dataset.fmt)}`;
    });
  });

  document.getElementById("btnLibSaveToDisk").addEventListener("click", async () => {
    const sha = selectedAssetSha || audio.slots.A.sha256;
    if (!sha) return alert("Выберите трек или рендер в библиотеке.");
    const fmt = document.getElementById("libSaveDiskFmt").value;
    const msgEl = document.getElementById("libExportDiskMsg");
    msgEl.textContent = "ЭКСПОРТ...";
    const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/export?format=${encodeURIComponent(fmt)}&save_to_disk=true`);
    if (res.ok) {
      const d = await res.json();
      msgEl.textContent = `OK: ${d.filename}`;
      revealPath(d.path);
    } else {
      msgEl.textContent = "ОШИБКА ЭКСПОРТА";
    }
  });

  // Report export buttons (.md / .json / .html)
  document.querySelectorAll(".report-dl-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sha = selectedAssetSha || audio.slots.A.sha256;
      if (!sha) return alert("Выберите файл для генерации отчёта.");
      const fmt = btn.dataset.fmt;
      window.location.href = `/api/assets/${encodeURIComponent(sha)}/report?format=${encodeURIComponent(fmt)}`;
    });
  });

  // Transport controls
  document.getElementById("btnImport").addEventListener("click", () => document.getElementById("fileInput").click());
  document.getElementById("fileInput").addEventListener("change", async (e) => {
    if (e.target.files?.length) {
      await importBatch(e.target.files);
      e.target.value = "";
    }
  });
  const btnImportFolder = document.getElementById("btnImportFolder");
  const folderInput = document.getElementById("folderInput");
  if (btnImportFolder && folderInput) {
    btnImportFolder.addEventListener("click", () => folderInput.click());
    folderInput.addEventListener("change", async (e) => {
      if (e.target.files?.length) {
        await importBatch(e.target.files);
        e.target.value = "";
      }
    });
  }

  document.getElementById("btnPlay").addEventListener("click", () => {
    if (audio.isPlaying) {
      audio.pause();
      document.getElementById("btnPlay").textContent = "▶";
      document.getElementById("btnPlay").className = "menu-default icon-btn";
    } else {
      audio.play();
      if (audio.isPlaying) {
        document.getElementById("btnPlay").textContent = "⏸";
        document.getElementById("btnPlay").className = "menu-active icon-btn";
      }
    }
  });

  document.getElementById("btnStop").addEventListener("click", () => {
    audio.stop();
    document.getElementById("btnPlay").textContent = "▶";
    document.getElementById("btnPlay").className = "menu-default icon-btn";
  });

  document.getElementById("btnLoop").addEventListener("click", () => {
    const next = !audio.loopEnabled;
    if (next && audio.loopEnd <= audio.loopStart) {
      audio.setLoop(true, 0, audio.getDuration());
    } else {
      audio.setLoop(next);
    }
    document.getElementById("btnLoop").className = next ? "menu-active warn-active icon-btn" : "menu-default icon-btn";
  });

  document.getElementById("btnClearLoop").addEventListener("click", () => {
    audio.setLoop(false, 0, audio.getDuration());
    document.getElementById("btnLoop").className = "menu-default icon-btn";
    document.getElementById("loopRangeLabel").textContent = "LOOP: FULL";
  });

  document.getElementById("btnZoomReset").addEventListener("click", () => visuals.resetZoom());

  for (const s of ["A", "B", "R"]) {
    document.getElementById(`btnSlot${s}`).addEventListener("click", () => {
      audio.setActiveSlot(s);
      updateSlotButtons();
    });
    document.getElementById(`selectSlot${s}`).addEventListener("change", async (e) => {
      await assignSlot(s, e.target.value);
    });
  }

  document.getElementById("btnLoudnessMatch").addEventListener("click", (e) => {
    const next = !audio.loudnessMatch;
    audio.setLoudnessMatch(next);
    e.target.title = `Loudness Match (автовыравнивание громкости A/B/R): ${next ? "ON" : "OFF"}`;
    e.target.className = next ? "menu-active icon-btn" : "menu-default icon-btn";
    updateSlotButtons();
  });

  document.querySelectorAll(".audit-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const f = btn.dataset.filter;
      const next = audio.auditFilter === f ? "none" : f;
      audio.setAuditFilter(next);
      document.querySelectorAll(".audit-btn").forEach((b) => {
        b.className = b.dataset.filter === next ? "menu-active warn-active audit-btn" : "menu-default audit-btn";
      });
    });
  });

  document.getElementById("btnMono").addEventListener("click", (e) => {
    const next = !audio.monoCheck;
    audio.setMonoCheck(next);
    e.target.className = next ? "menu-active warn-active" : "menu-default";
    document.getElementById("stereoModeTag").textContent = next ? "MONO SUM" : "STEREO";
  });

  document.getElementById("monVol").addEventListener("input", (e) => audio.setMonitorVolume(parseFloat(e.target.value)));
  document.getElementById("btnDim").addEventListener("click", (e) => {
    const next = !audio.dimActive;
    audio.setDim(next);
    e.target.className = next ? "menu-active warn-active icon-btn" : "menu-default icon-btn";
  });

  // Panel 01 display modes
  const modeBtns = [
    ["btnDualModeOverlay", "overlay"],
    ["btnDualModeSplit", "split"],
    ["btnDualModeSpecA", "specA"],
    ["btnDualModeSpecSplit", "specSplit"],
  ];
  for (const [id, mode] of modeBtns) {
    document.getElementById(id).addEventListener("click", () => {
      visuals.dualMode = mode;
      for (const [bid, bmode] of modeBtns) {
        document.getElementById(bid).className = bmode === mode ? "menu-active" : "menu-default";
      }
    });
  }

  // Accordion panels + Focus border state + Reordering (▲/▼ & Drag-and-Drop) with localStorage persistence
  const panelsStack = document.querySelector("#tab-studio .panels-stack");
  const savePanelOrder = () => {
    const order = Array.from(panelsStack.querySelectorAll(":scope > .kaw-panel")).map((p) => p.dataset.panel);
    try { localStorage.setItem("kaw_panel_order", JSON.stringify(order)); } catch (_) {}
  };
  const restorePanelOrder = () => {
    try {
      const saved = JSON.parse(localStorage.getItem("kaw_panel_order") || "[]");
      if (Array.isArray(saved) && saved.length) {
        for (const id of saved) {
          const el = panelsStack.querySelector(`:scope > .kaw-panel[data-panel="${id}"]`);
          if (el) panelsStack.appendChild(el);
        }
      }
    } catch (_) {}
  };
  restorePanelOrder();

  let draggedPanel = null;
  panelsStack.querySelectorAll(":scope > .kaw-panel").forEach((panel) => {
    const header = panel.querySelector(".panel-header");
    const leftBox = header.querySelector(".panel-header-left");

    // Add compact ▲ / ▼ reorder buttons to every studio panel header
    const moveWrap = document.createElement("span");
    moveWrap.className = "panel-move-btns";
    moveWrap.innerHTML = `<button type="button" class="mini-btn" data-move="up" title="Перемістити панель вище">▲</button><button type="button" class="mini-btn" data-move="down" title="Перемістити панель нижче">▼</button>`;
    leftBox.appendChild(moveWrap);

    moveWrap.querySelector('[data-move="up"]').addEventListener("click", (e) => {
      e.stopPropagation();
      const prev = panel.previousElementSibling;
      if (prev) {
        panelsStack.insertBefore(panel, prev);
        savePanelOrder();
      }
    });
    moveWrap.querySelector('[data-move="down"]').addEventListener("click", (e) => {
      e.stopPropagation();
      const next = panel.nextElementSibling;
      if (next) {
        panelsStack.insertBefore(next, panel);
        savePanelOrder();
      }
    });

    // Drag & Drop reordering by header
    header.setAttribute("draggable", "true");
    header.addEventListener("dragstart", (e) => {
      draggedPanel = panel;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", panel.dataset.panel || "");
    });
    panel.addEventListener("dragover", (e) => {
      if (!draggedPanel || draggedPanel === panel) return;
      e.preventDefault();
      panel.classList.add("drag-over");
    });
    panel.addEventListener("dragleave", () => panel.classList.remove("drag-over"));
    panel.addEventListener("drop", (e) => {
      if (!draggedPanel || draggedPanel === panel) return;
      e.preventDefault();
      panel.classList.remove("drag-over");
      panelsStack.insertBefore(draggedPanel, panel);
      draggedPanel = null;
      savePanelOrder();
    });
    header.addEventListener("dragend", () => {
      draggedPanel = null;
      panelsStack.querySelectorAll(".kaw-panel").forEach((p) => p.classList.remove("drag-over"));
    });

    header.addEventListener("click", (e) => {
      if (e.target.tagName === "BUTTON") return;
      const collapsed = panel.classList.toggle("is-collapsed");
      panel.querySelector(".panel-toggle-glyph").textContent = collapsed ? "+" : "-";
      if (!collapsed) panel.classList.remove("has-update");
    });
    panel.addEventListener("mousedown", () => {
      document.querySelectorAll(".kaw-panel").forEach((p) => p.classList.remove("is-focused"));
      panel.classList.add("is-focused");
    });
  });

  // Studio Widescreen 1 COL / 2 COL Cockpit Toggle (independent of PANEL HELP)
  const btnStudioCols = document.getElementById("btnStudioCols");
  const applyStudioCols = (cols) => {
    const isTwo = cols === "2";
    panelsStack.classList.toggle("cols-2", isTwo);
    if (btnStudioCols) {
      btnStudioCols.textContent = isTwo ? "2 COL" : "1 COL";
      btnStudioCols.className = isTwo ? "menu-active" : "menu-default";
    }
    try { localStorage.setItem("kaw_studio_cols", isTwo ? "2" : "1"); } catch (_) {}
    if (visuals) visuals.tick();
  };
  applyStudioCols(localStorage.getItem("kaw_studio_cols") || "1");
  btnStudioCols?.addEventListener("click", () => {
    const cur = localStorage.getItem("kaw_studio_cols") || "1";
    applyStudioCols(cur === "2" ? "1" : "2");
  });

  // Lyrics & Subtitles vertical full-height docking: STACK -> RIGHT -> LEFT
  const p04Panel = document.querySelector('.kaw-panel[data-panel="p04"]');
  const dockLeft = document.getElementById("studioLyricsDockLeft");
  const dockRight = document.getElementById("studioLyricsDockRight");
  const btnLyricsDock = document.getElementById("btnLyricsDock");

  const applyLyricsDock = (mode) => {
    dockLeft.classList.remove("active");
    dockRight.classList.remove("active");
    if (mode === "right") {
      p04Panel.classList.remove("is-collapsed");
      p04Panel.querySelector(".panel-toggle-glyph").textContent = "-";
      dockRight.appendChild(p04Panel);
      dockRight.classList.add("active");
      btnLyricsDock.textContent = "DOCK: RIGHT";
      btnLyricsDock.className = "menu-active";
    } else if (mode === "left") {
      p04Panel.classList.remove("is-collapsed");
      p04Panel.querySelector(".panel-toggle-glyph").textContent = "-";
      dockLeft.appendChild(p04Panel);
      dockLeft.classList.add("active");
      btnLyricsDock.textContent = "DOCK: LEFT";
      btnLyricsDock.className = "menu-active";
    } else {
      panelsStack.appendChild(p04Panel);
      btnLyricsDock.textContent = "DOCK: STACK";
      btnLyricsDock.className = "menu-default";
    }
    try { localStorage.setItem("kaw_lyrics_dock", mode); } catch (_) {}
    if (visuals) visuals.tick();
  };

  const savedDock = localStorage.getItem("kaw_lyrics_dock") || "stack";
  if (savedDock === "right" || savedDock === "left") {
    applyLyricsDock(savedDock);
  }
  btnLyricsDock.addEventListener("click", () => {
    const cur = localStorage.getItem("kaw_lyrics_dock") || "stack";
    const next = cur === "stack" ? "right" : cur === "right" ? "left" : "stack";
    applyLyricsDock(next);
  });

  // Lyrics, Karaoke Sync & Subtitle Export/Import
  const lyricsEd = document.getElementById("lyricsEditor");
  const triggerLyricsAutoSave = () => {
    renderLyricsPreview();
    document.getElementById("lyricsSaveStatus").textContent = "UNSAVED";
    document.getElementById("lyricsSaveStatus").className = "panel-status-pill warn";
    clearTimeout(lyricsSaveTimer);
    lyricsSaveTimer = setTimeout(saveLyricsToDb, 900);
  };

  for (const id of ["lyricsFont", "lyricsSize", "lyricsLine"]) {
    document.getElementById(id).addEventListener("input", renderLyricsPreview);
  }

  const setLyricsValueKeepScroll = (newValue, selStart, selEnd = selStart, targetLineIdx = null) => {
    const prevScrollTop = lyricsEd.scrollTop;
    const prevScrollLeft = lyricsEd.scrollLeft;
    lyricsEd.value = newValue;
    const s = Math.max(0, Math.min(newValue.length, selStart));
    const e = Math.max(s, Math.min(newValue.length, selEnd));
    lyricsEd.setSelectionRange(s, e);
    lyricsEd.focus({ preventScroll: true });

    let nextScrollTop = prevScrollTop;
    if (targetLineIdx !== null) {
      const cs = getComputedStyle(lyricsEd);
      const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.6 || 24;
      const lineY = targetLineIdx * lh;
      const viewH = lyricsEd.clientHeight;
      if (lineY < prevScrollTop) {
        nextScrollTop = Math.max(0, lineY - lh);
      } else if (lineY + lh * 2 > prevScrollTop + viewH) {
        nextScrollTop = lineY - viewH + lh * 2.5;
      }
    }
    lyricsEd.scrollTop = nextScrollTop;
    lyricsEd.scrollLeft = prevScrollLeft;
    requestAnimationFrame(() => {
      lyricsEd.scrollTop = nextScrollTop;
      lyricsEd.scrollLeft = prevScrollLeft;
    });
  };

  const undoLyrics = () => {
    clearTimeout(lyricsSnapshotTimer);
    // Capture any uncommitted typing burst before undoing
    const top = lyricsUndoStack[lyricsUndoStack.length - 1];
    if (!top || top.value !== lyricsEd.value) {
      pushLyricsSnapshot();
    }
    if (lyricsUndoStack.length <= 1) return;
    const current = lyricsUndoStack.pop();
    lyricsRedoStack.push(current);
    const prev = lyricsUndoStack[lyricsUndoStack.length - 1];
    const pos = Math.min(prev.selStart, prev.value.length);
    setLyricsValueKeepScroll(prev.value, pos, Math.min(prev.selEnd, prev.value.length));
    updateLyricsUndoButtons();
    triggerLyricsAutoSave();
  };

  const redoLyrics = () => {
    if (!lyricsRedoStack.length) return;
    clearTimeout(lyricsSnapshotTimer);
    const next = lyricsRedoStack.pop();
    lyricsUndoStack.push(next);
    const pos = Math.min(next.selStart, next.value.length);
    setLyricsValueKeepScroll(next.value, pos, Math.min(next.selEnd, next.value.length));
    updateLyricsUndoButtons();
    triggerLyricsAutoSave();
  };

  document.getElementById("btnLyricsUndo")?.addEventListener("click", undoLyrics);
  document.getElementById("btnLyricsRedo")?.addEventListener("click", redoLyrics);

  lyricsEd.addEventListener("input", () => {
    triggerLyricsAutoSave();
    clearTimeout(lyricsSnapshotTimer);
    lyricsSnapshotTimer = setTimeout(pushLyricsSnapshot, 400);
  });

  // Layout-independent Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z inside Lyrics Editor
  lyricsEd.addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
    if (e.code === "KeyZ" && !e.shiftKey) {
      e.preventDefault();
      undoLyrics();
    } else if (e.code === "KeyY" || (e.code === "KeyZ" && e.shiftKey)) {
      e.preventDefault();
      redoLyrics();
    }
  });

  document.getElementById("btnSaveLyrics").addEventListener("click", saveLyricsToDb);

  const getNextLineOffset = (lines, idx) => {
    const nextIdx = Math.min(lines.length - 1, idx + 1);
    let pos = 0;
    for (let i = 0; i < nextIdx; i++) pos += lines[i].length + 1;
    return { nextIdx, pos };
  };

  // Bind Waveform Selection [loopStart -> loopEnd] to current line in editor
  const bindSelectionToLine = () => {
    if (!(audio.loopEnd > audio.loopStart + 0.05)) {
      alert("Спочатку виділіть фрагмент на таймлайні (Shift + перетягування мишею).");
      return;
    }
    pushLyricsSnapshot();
    const info = getEditorCurrentLineInfo(lyricsEd);
    const body = stripExistingTimecode(info.lines[info.index]);
    info.lines[info.index] = `[${fmtLrcSec(audio.loopStart)} -> ${fmtLrcSec(audio.loopEnd)}] ${body}`;
    const { nextIdx, pos } = getNextLineOffset(info.lines, info.index);
    setLyricsValueKeepScroll(info.lines.join("\n"), pos, pos, nextIdx);
    pushLyricsSnapshot();
    triggerLyricsAutoSave();
  };
  document.getElementById("btnBindSelectionLine").addEventListener("click", bindSelectionToLine);

  // Tap-to-Sync START [F8] and END [F9]
  const markStart = () => {
    pushLyricsSnapshot();
    const t = audio.getCurrentTime();
    const info = getEditorCurrentLineInfo(lyricsEd);
    const body = stripExistingTimecode(info.lines[info.index]);
    info.lines[info.index] = `[${fmtLrcSec(t)}] ${body}`;
    setLyricsValueKeepScroll(info.lines.join("\n"), info.lineStart, info.lineStart, info.index);
    pushLyricsSnapshot();
    triggerLyricsAutoSave();
  };
  const markEnd = () => {
    pushLyricsSnapshot();
    const t = audio.getCurrentTime();
    const info = getEditorCurrentLineInfo(lyricsEd);
    const curLine = info.lines[info.index];
    const sm = curLine.match(/^\s*\[(\d{1,2}:\d{2}(?:\.\d{1,3})?)\]/);
    const body = stripExistingTimecode(curLine);
    const startStr = sm ? sm[1] : fmtLrcSec(Math.max(0, t - 2.0));
    info.lines[info.index] = `[${startStr} -> ${fmtLrcSec(t)}] ${body}`;
    const { nextIdx, pos } = getNextLineOffset(info.lines, info.index);
    setLyricsValueKeepScroll(info.lines.join("\n"), pos, pos, nextIdx);
    pushLyricsSnapshot();
    triggerLyricsAutoSave();
  };
  document.getElementById("btnMarkStart").addEventListener("click", markStart);
  document.getElementById("btnMarkEnd").addEventListener("click", markEnd);

  // Subtitle export (.srt / .lrc / .vtt) & import
  document.querySelectorAll(".sub-export-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sha = audio.slots.A.sha256 || selectedAssetSha;
      if (!sha) return alert("Немає активного треку для експорту субтитрів.");
      await saveLyricsToDb();
      window.location.href = `/api/assets/${encodeURIComponent(sha)}/subtitles/export?format=${encodeURIComponent(btn.dataset.fmt)}`;
    });
  });

  document.getElementById("btnSubImport").addEventListener("click", () => {
    const sha = audio.slots.A.sha256 || selectedAssetSha;
    if (!sha) return alert("Спочатку завантажте трек у Слот A.");
    document.getElementById("subImportInput").click();
  });
  document.getElementById("subImportInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    const sha = audio.slots.A.sha256 || selectedAssetSha;
    if (!file || !sha) return;
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`/api/assets/${encodeURIComponent(sha)}/subtitles/import`, { method: "POST", body: form });
    if (res.ok) {
      pushLyricsSnapshot();
      const data = await res.json();
      setLyricsValueKeepScroll(data.lyrics_text || "", 0, 0, 0);
      pushLyricsSnapshot();
      renderLyricsPreview();
      document.getElementById("lyricsSaveStatus").textContent = "IMPORTED";
      document.getElementById("lyricsSaveStatus").className = "panel-status-pill ok";
    }
    e.target.value = "";
  });
  document.getElementById("btnInsertTimecode").addEventListener("click", () => {
    pushLyricsSnapshot();
    const cur = audio.getCurrentTime();
    const mm = String(Math.floor(cur / 60)).padStart(2, "0");
    const ss = String(Math.floor(cur % 60)).padStart(2, "0");
    const tc = `[${mm}:${ss}] `;
    const pos = lyricsEd.selectionStart;
    const nextVal = lyricsEd.value.slice(0, pos) + tc + lyricsEd.value.slice(pos);
    setLyricsValueKeepScroll(nextVal, pos + tc.length, pos + tc.length);
    pushLyricsSnapshot();
    triggerLyricsAutoSave();
  });
  lyricsEd.addEventListener("keydown", (e) => {
    if (e.ctrlKey && (e.key === "=" || e.key === "+" || e.key === "-")) {
      e.preventDefault();
      const inp = document.getElementById("lyricsSize");
      const delta = e.key === "-" ? -2 : 2;
      inp.value = Math.max(12, Math.min(32, parseInt(inp.value, 10) + delta));
      renderLyricsPreview();
    }
  });

  // Drag & Drop whole window
  const overlay = document.getElementById("dropOverlay");
  let dragCounter = 0;
  window.addEventListener("dragenter", (e) => {
    if (!Array.from(e.dataTransfer?.types || []).includes("Files")) return;
    e.preventDefault();
    dragCounter++;
    overlay.classList.add("visible");
  });
  window.addEventListener("dragleave", (e) => {
    if (!Array.from(e.dataTransfer?.types || []).includes("Files")) return;
    e.preventDefault();
    dragCounter = Math.max(0, dragCounter - 1);
    if (dragCounter === 0) overlay.classList.remove("visible");
  });
  window.addEventListener("dragover", (e) => {
    if (Array.from(e.dataTransfer?.types || []).includes("Files")) e.preventDefault();
  });
  window.addEventListener("drop", async (e) => {
    if (!Array.from(e.dataTransfer?.types || []).includes("Files")) return;
    e.preventDefault();
    dragCounter = 0;
    overlay.classList.remove("visible");
    const files = await collectFilesFromDataTransfer(e.dataTransfer);
    await importBatch(files);
  });

  document.getElementById("btnRestart").addEventListener("click", async (e) => {
    const btn = e.target;
    btn.disabled = true;
    btn.textContent = "RESTARTING...";
    btn.className = "menu-active warn-active";
    audio.stop();
    let oldBootId = null;
    let newPort = window.location.port || "8765";
    try {
      const res = await fetch("/api/system/restart", { method: "POST", cache: "no-store" });
      const data = await res.json().catch(() => ({}));
      oldBootId = data.old_boot_id || null;
      if (data.new_port) newPort = String(data.new_port);
    } catch (_) {}

    const targetOrigin = `${window.location.protocol}//${window.location.hostname}:${newPort}`;
    const portChanged = String(window.location.port || "8765") !== newPort;

    // Clear browser Cache Storage if present
    if ("caches" in window) {
      try {
        const keys = await caches.keys();
        await Promise.all(keys.map((k) => caches.delete(k)));
      } catch (_) {}
    }

    // If port changed, wait briefly for new server to bind and redirect directly to the new origin
    if (portChanged) {
      setTimeout(() => {
        window.location.replace(`${targetOrigin}/?_r=${Date.now()}`);
      }, 1800);
      return;
    }

    // Poll until new server instance (different boot_id) is up, then hard-reload with cache-buster
    const startedAt = Date.now();
    const waitNewServer = async () => {
      if (Date.now() - startedAt > 20000) {
        window.location.replace(`/?_r=${Date.now()}`);
        return;
      }
      try {
        const r = await fetch(`/api/system/health?_t=${Date.now()}`, { cache: "no-store" });
        if (r.ok) {
          const h = await r.json();
          if (h.status === "ok" && (!oldBootId || h.boot_id !== oldBootId)) {
            window.location.replace(`/?_r=${Date.now()}`);
            return;
          }
        }
      } catch (_) {}
      setTimeout(waitNewServer, 350);
    };
    setTimeout(waitNewServer, 900);
  });

  // Telegram Bot controls (Settings + Dynamic Tab)
  const startBotAction = async () => {
    const res = await fetch("/api/bot/start", { method: "POST" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Cannot start bot" }));
      alert(err.detail);
      return;
    }
    applyBotStatusUI(await res.json());
  };
  const stopBotAction = async () => {
    const res = await fetch("/api/bot/stop", { method: "POST" });
    if (res.ok) applyBotStatusUI(await res.json());
  };

  document.getElementById("btnTgStart")?.addEventListener("click", startBotAction);
  document.getElementById("btnTgStop")?.addEventListener("click", stopBotAction);
  document.getElementById("btnSettingsStartBot")?.addEventListener("click", startBotAction);
  document.getElementById("btnSettingsStopBot")?.addEventListener("click", stopBotAction);

  document.getElementById("btnSaveBotToken")?.addEventListener("click", async () => {
    const tok = document.getElementById("cfgTgToken").value.trim();
    if (!tok) return alert("Введите TELEGRAM_BOT_TOKEN от @BotFather.");
    const res = await fetch("/api/bot/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: tok }),
    });
    if (res.ok) {
      document.getElementById("cfgTgToken").value = "";
      const st = await (await fetch("/api/bot/status")).json();
      applyBotStatusUI(st);
    }
  });

  document.getElementById("btnTgGenPair")?.addEventListener("click", async () => {
    const res = await fetch("/api/bot/pair-code", { method: "POST" });
    if (res.ok) {
      const d = await res.json();
      document.getElementById("tgPairCodeBox").style.display = "";
      document.getElementById("tgPairCodeVal").textContent = d.pair_code;
    }
  });

  // Smart Shutdown: if Telegram Bot is running, ask whether to leave it in background (Headless Core) or stop everything
  const smartExit = document.getElementById("smartExitOverlay");
  document.getElementById("btnShutdown").addEventListener("click", async () => {
    try {
      const st = await (await fetch("/api/bot/status")).json();
      applyBotStatusUI(st);
      if (st.running) {
        smartExit.style.display = "flex";
        return;
      }
    } catch (_) {}
    if (confirm("Остановить локальный сервер KaAnubis Audio Workbench?")) {
      await fetch("/api/system/shutdown", { method: "POST" });
      window.close();
    }
  });
  document.getElementById("btnExitKeepBot")?.addEventListener("click", () => {
    smartExit.style.display = "none";
    window.close();
  });
  document.getElementById("btnExitStopAll")?.addEventListener("click", async () => {
    smartExit.style.display = "none";
    await fetch("/api/system/shutdown", { method: "POST" });
    window.close();
  });
  document.getElementById("btnExitCancel")?.addEventListener("click", () => {
    smartExit.style.display = "none";
  });

  // Load initial bot status (supports instant Attach when bot was started beforehand via start_kaw_bot.bat!)
  fetch("/api/bot/status").then((r) => r.ok ? r.json() : null).then((st) => { if (st) applyBotStatusUI(st); }).catch(() => {});

  window.addEventListener("keydown", (e) => {
    // F8 / F9 Tap-to-Sync works even while editing lyrics!
    if (e.key === "F8") { e.preventDefault(); markStart(); return; }
    if (e.key === "F9") { e.preventDefault(); markEnd(); return; }
    // F2 or Ctrl+B toggles Studio Project Explorer
    if (e.key === "F2" || (e.ctrlKey && e.key.toLowerCase() === "b")) {
      e.preventDefault();
      if (explorer) explorer.toggle();
      return;
    }
    const tag = document.activeElement?.tagName;
    if (tag === "TEXTAREA" || tag === "INPUT" || tag === "SELECT") return;
    if (explorer?.isFocused) return; // Let Explorer handle arrows / Enter / Shift+Enter / Esc
    if (e.code === "Space") { e.preventDefault(); document.getElementById("btnPlay").click(); }
    else if (e.code === "Tab") { e.preventDefault(); audio.setActiveSlot(audio.activeSlot === "A" ? "B" : "A"); updateSlotButtons(); }
    else if (e.key.toLowerCase() === "l") document.getElementById("btnLoop").click();
    else if (e.key.toLowerCase() === "m") document.getElementById("btnMono").click();
    else if (e.key.toLowerCase() === "d") document.getElementById("btnDim").click();
  });

  // VST3 Plugins (Panel 07 + Settings)
  pluginsCtrl = new PluginsController();
  await pluginsCtrl.refresh();

  // Contextual Hover Balloons & Dynamic Help Panel (PANEL HELP)
  helpSys = new HelpSystem();
  await helpSys.init();

  // Unified UI Localization (RU / UA / EN)
  await initI18n();

  // Master Rack (Panel 05)
  masterRack = new MasterRack({
    getSlotA: () => audio.slots.A.sha256,
    getSlotB: () => audio.slots.B.sha256,
    getSlotR: () => audio.slots.R.sha256,
    getActiveSlotSha: () => audio.slots[audio.activeSlot]?.sha256 || audio.slots.A.sha256,
    getLoopRange: () => ({ start: audio.loopStart, end: audio.loopEnd }),
    getVst3Chain: () => (pluginsCtrl ? pluginsCtrl.getActiveChain() : []),
  });

  // Beat Grid & Section Markers (Panel 06)
  beatGridCtrl = new BeatGridController({
    getSlotA: () => audio.slots.A.sha256,
    getDuration: () => audio.getDuration(),
    getCurrentTime: () => audio.getCurrentTime(),
    onSeek: (sec) => audio.seek(sec),
    onGridUpdated: (g) => visuals.setBeatGrid(g),
  });
  beatGridCtrl.init();

  // Stems Mixer & MIDI Piano Roll (Panel 03)
  stemsMidiCtrl = new StemsMidiController({
    getSlotA: () => audio.slots.A.sha256,
    getAudioCtx: () => { audio.ensureContext(); return audio.ctx; },
    pauseMainAudio: () => {
      if (audio.isPlaying) {
        audio.pause();
        document.getElementById("btnPlay").textContent = "▶";
        document.getElementById("btnPlay").className = "menu-default icon-btn";
      }
    },
    getViewState: () => ({ zoom: visuals.zoom, viewStart: visuals.viewStart }),
    getCurrentTime: () => audio.getCurrentTime(),
    getDuration: () => audio.getDuration(),
  });
  stemsMidiCtrl.init();

  // Mobile Companion Mode (<= 720px or /?mode=mobile)
  mobileCtrl = new MobileCompanion(audio, {
    getAssets: () => assets,
    getProjectTrees: () => projectTrees,
    assignSlot: async (slot, sha) => {
      document.getElementById(`selectSlot${slot}`).value = sha || "";
      await assignSlot(slot, sha || null);
    },
  });
  mobileCtrl.init();

  // Control Lease init (local host claims control automatically; remote starts in Monitor mode)
  try {
    const netRes = await fetch("/api/network/info");
    if (netRes.ok) {
      const ni = await netRes.json();
      isLocalClient = Boolean(ni.is_local);
      if (isLocalClient) {
        await fetch("/api/control/claim", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ client_id: CLIENT_ID, label: "Local Host" }),
        });
      }
    }
  } catch (_) {}

  document.getElementById("btnClaimControl")?.addEventListener("click", async () => {
    await fetch("/api/control/claim", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: CLIENT_ID, label: isLocalClient ? "Local Host" : "Remote Client" }),
    });
  });

  await Promise.all([refreshAssets(), loadSystemAndEngines(), settingsCtrl.init(), masterRack.init()]);
  updateSlotPickerWidths();
  connectWebSocket();
  renderLyricsPreview();

  function rafLoop() {
    const cur = mobileCtrl?.isMobile ? audio.getCurrentTime() : visuals.tick();
    if (mobileCtrl?.isMobile) {
      mobileCtrl.tick(cur);
    } else {
      document.getElementById("timeDisplay").textContent = formatTime(cur);
      updateKaraokeHighlight(cur);
      if (stemsMidiCtrl) stemsMidiCtrl.renderPianoRoll(cur);
      if (!audio.isPlaying && document.getElementById("btnPlay").textContent === "⏸") {
        document.getElementById("btnPlay").textContent = "▶";
        document.getElementById("btnPlay").className = "menu-default icon-btn";
      }
    }
    requestAnimationFrame(rafLoop);
  }
  requestAnimationFrame(rafLoop);
}

init();
