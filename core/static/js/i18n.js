/**
 * KAW Unified Localization (i18n) — RU / UK / EN
 * Eliminates mixed-language labels across Tabs, Panels, Hints, and Settings.
 */

export const I18N_DICT = {
  ru: {
    "tab.library": "БИБЛИОТЕКА",
    "tab.studio": "СТУДИЯ",
    "tab.settings": "НАСТРОЙКИ",
    "tab.report": "📊 ОТЧЁТ",
    "lib.filter_audio": "♪ АУДИО",
    "lib.filter_report": "📊 ОТЧЁТЫ",
    "lib.filter_lyrics": "📝 ЛИРИКС",
    "lib.import_btn": "+ ИМПОРТ АУДИО",
    "lib.search_ph": "Поиск трека, версии, отчёта...",
    "panel.p01": "PANEL 01: A/B ВОЛНЫ И СПЕКТРОГРАММА",
    "panel.p02": "PANEL 02: AUDIO X-RAY (СПЕКТР, ФАЗА, ГОНИОМЕТР)",
    "panel.p03": "PANEL 03: СТЕМЫ И MIDI (GPU)",
    "panel.p04": "PANEL 04: ЛИРИКА, СУБТИТРЫ И КАРАОКЕ",
    "panel.p05": "PANEL 05: МАСТЕР-РЭК (7 СТУПЕНЕЙ DSP)",
    "panel.p06": "PANEL 06: СЕТКА БИТА И МАРКЕРЫ СЕКЦИЙ",
    "panel.p07": "PANEL 07: VST3 ПЛАГИНЫ (PEDALBOARD HOST)",
    "panel.p_help": "PANEL HELP: СПРАВКА ПО ФУНКЦИЯМ",
    "hint.stems_empty": "Стемы для этого трека ещё не разделены. Установите stems_demucs_v4 в «Настройках» и нажмите RUN DEMUCS V4.",
    "hint.midi_empty": "MIDI PIANO ROLL — нажмите EXTRACT MIDI (BASIC PITCH) для извлечения нот.",
    "hint.lyrics_ph": "Вставьте текст песни. Выделите фрагмент на таймлайне (Shift+Drag), поставьте курсор в строку и нажмите [BIND SELECTION → LINE] — метки [start -> end] добавятся автоматически!",
    "hint.beatgrid_empty": "Маркеров секций нет — поставьте курсор на таймлайне и нажмите [+ MARKER AT CURSOR].",
    "hint.ref_match": "Загрузите эталон в Слот R и нажмите ON для спектрального подмешивания.",
    "hint.vst3_empty": "Цепочка VST3 пуста. Выберите плагин выше и нажмите [+ ADD TO CHAIN] — он автоматически применится в Мастер-рэке (Stage 6.5, до лимитера).",
    "lbl.sub_export": "ЭКСПОРТ СУБТИТРОВ:",
    "lbl.export_active": "ЭКСПОРТ АКТИВНОГО СЛОТА:",
    "btn.sub_import": "+ ИМПОРТ .SRT/.LRC/.VTT",
    "settings.lang_card": "ЯЗЫК ИНТЕРФЕЙСА (LOCALIZATION)",
    "settings.lang_label": "Язык приложения",
    "settings.desktop_card": "DESKTOP ОБОЛОЧКА & СИСТЕМНЫЙ ТРЕЙ",
    "settings.help_card": "СИСТЕМА ПОДСКАЗОК И СПРАВКА (HELP)",
    "settings.vst3_card": "VST3 ПЛАГИНЫ (PORTABLE & SYSTEM)",
  },
  uk: {
    "tab.library": "БІБЛІОТЕКА",
    "tab.studio": "СТУДІЯ",
    "tab.settings": "НАЛАШТУВАННЯ",
    "tab.report": "📊 ЗВІТ",
    "lib.filter_audio": "♪ АУДІО",
    "lib.filter_report": "📊 ЗВІТИ",
    "lib.filter_lyrics": "📝 ЛІРИКА",
    "lib.import_btn": "+ ІМПОРТ АУДІО",
    "lib.search_ph": "Пошук треку, версії, звіту...",
    "panel.p01": "PANEL 01: A/B ХВИЛІ ТА СПЕКТРОГРАМА",
    "panel.p02": "PANEL 02: AUDIO X-RAY (СПЕКТР, ФАЗА, ГОНІОМЕТР)",
    "panel.p03": "PANEL 03: СТЕМИ ТА MIDI (GPU)",
    "panel.p04": "PANEL 04: ЛІРИКА, СУБТИТРИ ТА КАРАОКЕ",
    "panel.p05": "PANEL 05: МАСТЕР-РЕК (7 СТУПЕНІВ DSP)",
    "panel.p06": "PANEL 06: СІТКА БІТА ТА МАРКЕРИ СЕКЦІЙ",
    "panel.p07": "PANEL 07: VST3 ПЛАГІНИ (PEDALBOARD HOST)",
    "panel.p_help": "PANEL HELP: ДОВІДКА ПО ФУНКЦІЯХ",
    "hint.stems_empty": "Стеми для цього треку ще не розділені. Встановіть stems_demucs_v4 у «Налаштуваннях» та натисніть RUN DEMUCS V4.",
    "hint.midi_empty": "MIDI PIANO ROLL — натисніть EXTRACT MIDI (BASIC PITCH) для витягу нот.",
    "hint.lyrics_ph": "Вставте лірику. Виділіть фрагмент на таймлайні (Shift+Drag), поставте курсор у рядок і натисніть [BIND SELECTION → LINE] — автоматично додадуться мітки [start -> end] для караоке та експорту!",
    "hint.beatgrid_empty": "Маркерів секцій немає — поставте курсор на таймлайні та натисніть [+ MARKER AT CURSOR].",
    "hint.ref_match": "Завантажте еталон у Слот R і натисніть ON для спектрального підмішування.",
    "hint.vst3_empty": "Ланцюжок VST3 порожній. Оберіть плагін вище та натисніть [+ ADD TO CHAIN] — він автоматично застосується у Мастер-реку (Stage 6.5, до лімітера).",
    "lbl.sub_export": "ЕКСПОРТ СУБТИТРІВ:",
    "lbl.export_active": "ЕКСПОРТ АКТИВНОГО СЛОТУ:",
    "btn.sub_import": "+ ІМПОРТ .SRT/.LRC/.VTT",
    "settings.lang_card": "МОВА ІНТЕРФЕЙСУ (LOCALIZATION)",
    "settings.lang_label": "Мова застосунку",
    "settings.desktop_card": "DESKTOP ОБОЛОНКА & СИСТЕМНИЙ ТРЕЙ",
    "settings.help_card": "СИСТЕМА ПІДКАЗОК ТА ДОВІДКА (HELP)",
    "settings.vst3_card": "VST3 ПЛАГІНИ (PORTABLE & SYSTEM)",
  },
  en: {
    "tab.library": "LIBRARY",
    "tab.studio": "STUDIO",
    "tab.settings": "SETTINGS",
    "tab.report": "📊 REPORT",
    "lib.filter_audio": "♪ AUDIO",
    "lib.filter_report": "📊 REPORTS",
    "lib.filter_lyrics": "📝 LYRICS",
    "lib.import_btn": "+ IMPORT AUDIO",
    "lib.search_ph": "Search track, render, report...",
    "panel.p01": "PANEL 01: A/B DUAL WAVEFORM & SPECTROGRAM",
    "panel.p02": "PANEL 02: AUDIO X-RAY (SPECTRUM, PHASE & GONIOMETER)",
    "panel.p03": "PANEL 03: STEMS & MIDI DECOMPOSITION (GPU)",
    "panel.p04": "PANEL 04: LYRICS, SUBTITLES & KARAOKE SYNC",
    "panel.p05": "PANEL 05: MASTERING RACK (7-STAGE DSP CHAIN)",
    "panel.p06": "PANEL 06: BEAT GRID & SECTION MARKERS",
    "panel.p07": "PANEL 07: VST3 PLUGINS (PEDALBOARD HOST)",
    "panel.p_help": "PANEL HELP: CONTEXTUAL GUIDE",
    "hint.stems_empty": "Stems have not been separated for this track yet. Install stems_demucs_v4 in Settings and click RUN DEMUCS V4.",
    "hint.midi_empty": "MIDI PIANO ROLL — click EXTRACT MIDI (BASIC PITCH) to display notes.",
    "hint.lyrics_ph": "Paste lyrics here. Select a timeline region (Shift+Drag), place cursor on a line, and click [BIND SELECTION → LINE] to auto-tag [start -> end] for karaoke & .SRT/.LRC/.VTT export!",
    "hint.beatgrid_empty": "No section markers yet — place cursor on timeline and click [+ MARKER AT CURSOR].",
    "hint.ref_match": "Load a reference track into Slot R and toggle ON for spectral matching.",
    "hint.vst3_empty": "VST3 chain is empty. Pick a plugin above and click [+ ADD TO CHAIN] — it runs automatically in Mastering Rack (Stage 6.5, pre-limiter).",
    "lbl.sub_export": "SUBTITLES EXPORT:",
    "lbl.export_active": "EXPORT ACTIVE SLOT:",
    "btn.sub_import": "+ IMPORT .SRT/.LRC/.VTT",
    "settings.lang_card": "INTERFACE LANGUAGE (LOCALIZATION)",
    "settings.lang_label": "App Language",
    "settings.desktop_card": "DESKTOP SHELL & SYSTEM TRAY",
    "settings.help_card": "CONTEXTUAL TOOLTIPS & HELP",
    "settings.vst3_card": "VST3 PLUGINS (PORTABLE & SYSTEM)",
  },
};

let currentLang = localStorage.getItem("kaw_lang") || "ru";

export function getLang() {
  return currentLang;
}

export function t(key) {
  return I18N_DICT[currentLang]?.[key] || I18N_DICT.ru[key] || key;
}

export function applyLanguage(lang) {
  if (!I18N_DICT[lang]) lang = "ru";
  currentLang = lang;
  document.documentElement.lang = lang;
  try { localStorage.setItem("kaw_lang", lang); } catch (_) {}

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.dataset.i18n;
    const val = t(key);
    if (val) el.textContent = val;
  });
  document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
    const key = el.dataset.i18nPh;
    const val = t(key);
    if (val) el.setAttribute("placeholder", val);
  });

  const sel = document.getElementById("cfgUiLanguage");
  if (sel && sel.value !== lang) sel.value = lang;
}

export async function initI18n() {
  try {
    const res = await fetch("/api/ui/config");
    if (res.ok) {
      const data = await res.json();
      if (data.language && I18N_DICT[data.language]) {
        currentLang = data.language;
      }
    }
  } catch (_) {}

  applyLanguage(currentLang);

  document.getElementById("cfgUiLanguage")?.addEventListener("change", async (e) => {
    const lang = e.target.value;
    applyLanguage(lang);
    await fetch("/api/ui/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: lang }),
    });
  });
}
