/**
 * KAW Contextual Help Catalog — semantic, sound-focused descriptions for hover balloons
 * and links to sections of USER_GUIDE.md (/api/docs/guide).
 */

export const HELP_CATALOG = {
  // --- Transport & Global Controls ---
  "transport.play": {
    title: "Воспроизведение / Пауза (Space)",
    desc: "Синхронно запускает или ставит на паузу активный слот (A, B или R). В режиме паузы стрелки ← / → при фокусе на вейвформе листают трек по секциям.",
    section: "transport",
    sectionLabel: "Транспорт и навигация",
  },
  "transport.loop": {
    title: "Режим цикла — Loop (L)",
    desc: "Зацикливает выделенный участок вейвформы (Shift + перетяжка мышью). Идеально для отслушивания переходов, вокала и тонкой настройки Мастер-рэка.",
    section: "studio",
    sectionLabel: "Таймлайн и Loop",
  },
  "transport.slot_a": {
    title: "Слот A — Основной трек (Tab: A/B)",
    desc: "Рабочий исходник, на котором запускаются X-Ray, Мастеринг, Beat Grid, Стем-разделение и синхронизация лирики. Клавиша Tab мгновенно переключает A ↔ B без паузы.",
    section: "transport",
    sectionLabel: "Слоты A / B / R",
  },
  "transport.slot_b": {
    title: "Слот B — Сравнение / Рендер (Tab: A/B)",
    desc: "Слот для отслушивания обработанной версии или альтернативного микса синхронно с оригиналом в Слоте A. После рендера Мастер-рэка результат загружается сюда автоматически.",
    section: "transport",
    sectionLabel: "Слоты A / B / R",
  },
  "transport.slot_r": {
    title: "Слот R — Референс (Reference Track)",
    desc: "Эталонный коммерческий трек. Можно переключаться на него для проверки баланса и использовать как цель для Stage 6 (Reference Spectral Match) в Мастер-рэке.",
    section: "master",
    sectionLabel: "Мастер-рэк → Reference",
  },
  "transport.lufs_match": {
    title: "Loudness Match (Компенсация громкости)",
    desc: "Выравнивает воспринимаемую громкость слотов A, B и R по ITU-R BS.1770 LUFS. Убирает «иллюзию громче = лучше», позволяя честно оценивать тембр и динамику.",
    section: "transport",
    sectionLabel: "Транспорт → Loudness Match",
  },
  "transport.dim": {
    title: "DIM -18 дБ (D)",
    desc: "Мгновенно приглушает мониторинг на 18 дБ без изменения настроек громкости. Удобно, чтобы отдохнуть ушам, поговорить или проверить баланс на тихой громкости.",
    section: "transport",
    sectionLabel: "Транспорт → Мониторинг",
  },
  "transport.restart": {
    title: "Перезапуск сервера KAW",
    desc: "Безопасно перезапускает локальный сервер KAW Core и обновляет окно с очисткой кэша браузера. Фоновые данные и база сохраняются.",
    section: "transport",
    sectionLabel: "Навигация и управление",
  },
  "transport.off": {
    title: "Выход / Умное завершение",
    desc: "Останавливает сервер KAW. Если запущен автономный Telegram-бот, предложит выбор: оставить бота работать в фоне (Headless Core) или остановить всё.",
    section: "telegram",
    sectionLabel: "Умный выход (OFF)",
  },

  // --- Studio: Audit Filters, Explorer & Visuals ---
  "studio.explorer": {
    title: "Project Explorer (F2 / Ctrl+B)",
    desc: "Выдвижной одноколоночный файловый менеджер (в стиле Far/Ranger). Стрелки ↑↓, Enter — в Слот A, Shift+Enter — в Слот B. Показывает аудио и виртуальные узлы (*metadata, *lyrics, *xray).",
    section: "studio",
    sectionLabel: "Студия → Project Explorer",
  },
  "studio.sub": {
    title: "Audit Filter: SUB (20–120 Гц)",
    desc: "Изолирует только саб-бас в мониторинге (не влияет на рендер!). Помогает проверить читаемость бочки/баса, лишний гул и фазовые конфликты внизу.",
    section: "studio",
    sectionLabel: "Студия → Audit Filters",
  },
  "studio.mid": {
    title: "Audit Filter: MID (250 Гц – 4 кГц)",
    desc: "Изолирует середину — главный диапазон вокала, гитар и читаемости на телефонах и маленьких колонках.",
    section: "studio",
    sectionLabel: "Студия → Audit Filters",
  },
  "studio.high": {
    title: "Audit Filter: HIGH (> 6 кГц)",
    desc: "Изолирует верхний воздух и сибилянты («с/ц/ш»). Удобно проверять резкость тарелок, хрип лимитера и чистоту реверберации.",
    section: "studio",
    sectionLabel: "Студия → Audit Filters",
  },
  "studio.mono": {
    title: "MONO Check (M)",
    desc: "Суммирует левый и правый каналы в моно. Если вокал, бас или синты заметно провалились по громкости — в миксе есть противофаза.",
    section: "studio",
    sectionLabel: "Студия → Audit Filters",
  },
  "studio.dual_mode": {
    title: "Режимы A/B визуализации и Спектрограммы",
    desc: "Переключает отображение между наложением волн (Overlay), раздельными дорожками (Split) и высокодетальной спектрограммой X-Ray для сравнения A и B.",
    section: "studio",
    sectionLabel: "Студия → Panel 01",
  },

  // --- Mastering Rack (Panel 05) ---
  "master.preset": {
    title: "Пресет Мастер-рэка",
    desc: "Стартовая точка для всех 7 ступеней обработки (от прозрачного Streaming -14 LUFS и воздушного «Больше воздуха» до плотного «Клуб» и «Стена звука»). Все ручки можно подкрутить вручную.",
    section: "master",
    sectionLabel: "Мастер-рэк → Пресеты",
  },
  "master.hpf_hz": {
    title: "HPF — Обрезной фильтр НЧ (24 дБ/окт)",
    desc: "Срезает неслышимый инфраниз ниже выбранной частоты. Убирает лишний гул, разгружает лимитер и делает бас более собранным и громким без искажений.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 2 EQ",
  },
  "master.cut1": {
    title: "Вырез нижней середины (~300 Гц)",
    desc: "Ослабляет область «коробки» и мутности. Отрицательные значения (-1…-3 дБ) расчищают микс и освобождают место для вокала и баса.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 2 EQ",
  },
  "master.cut2": {
    title: "Вырез резкости (~4.2 кГц)",
    desc: "Смягчает жёсткие, утомительные частоты в верхней середине (резкие гитары, крикливый вокал, хоровые «с/ц» на кульминациях).",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 2 EQ",
  },
  "master.low_shelf": {
    title: "Low Shelf — Полка низких частот",
    desc: "Плавно поднимает или ослабляет вес и теплоту баса. Плюс добавляет глубины, минус делает трек суше и легче.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 2 EQ",
  },
  "master.high_shelf": {
    title: "High Shelf — Полка воздуха (ВЧ)",
    desc: "Добавляет искристость, дыхание вокала и открытость верхов (+1…+2.5 дБ). При слишком больших значениях может подчеркнуть шипение.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 2 EQ",
  },
  "master.bass_mono": {
    title: "Bass Mono Maker (Гц)",
    desc: "Сводит все частоты ниже выбранного порога строго в моно (обычно 90–130 Гц). Делает фундамент трека плотным, предсказуемым в клубах и на сабвуферах.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 3 M/S",
  },
  "master.stereo_width": {
    title: "Stereo Width (M/S Ширина)",
    desc: "Регулирует ширину стереополя: 1.0 — оригинал, >1.0 — шире и объёмнее, <1.0 — ближе к центру. Значения выше 1.25 стоит проверять кнопкой MONO.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 3 M/S",
  },
  "master.multiband": {
    title: "3-полосный многополосный компрессор",
    desc: "Независимо контролирует динамику Low, Mid и High полос (кроссоверы Linkwitz-Riley). Уплотняет бас и сдерживает пики верхов без «проседания» всего микса.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 4 Multiband",
  },
  "master.sat_drive": {
    title: "Analog Saturation Drive (%)",
    desc: "Добавляет мягкие чётные гармоники (ламповая/ленточная теплота) с автокомпенсацией громкости. Придаёт «аналоговую» плотность, но выше 25% может подгружать чистый вокал/хор.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 5 Glue",
  },
  "master.glue_ratio": {
    title: "Glue Compressor Ratio",
    desc: "Степень «склеивания» микса на мастер-шине (1.5–2.5:1 — мягкая музыкальная склейка, 3+:1 — агрессивный плотный памп).",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 5 Glue",
  },
  "master.ref_mix": {
    title: "Reference Spectral Match (%)",
    desc: "Подтягивает тональный баланс вашего трека к частотной кривой референса из Слота R. Рекомендуется начинать с 15–35% для естественного звучания.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 6 Reference",
  },
  "master.target_lufs": {
    title: "Target LUFS (Целевая громкость)",
    desc: "Двухпроходная точная калибровка итоговой громкости: -14 LUFS — стандарт Spotify/YouTube, -11…-9 LUFS — громкий клубный/электронный мастер.",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 7 Limiter",
  },
  "master.ceiling_dbtp": {
    title: "True Peak Ceiling (dBTP)",
    desc: "Жёсткий потолок межсэмпловых пиков (4x oversampling). Стандарт стриминга: -1.0 dBTP (защищает от клиппинга при кодировании в MP3/AAC/Opus).",
    section: "master",
    sectionLabel: "Мастер-рэк → Stage 7 Limiter",
  },
  "master.xfade": {
    title: "Crossfade (мс) для регионального мастеринга",
    desc: "Длительность плавной сшивки (raised-cosine) при применении обработки к выделенному фрагменту [APPLY TO SELECTION]. Исключает щелчки на границах.",
    section: "master",
    sectionLabel: "Мастер-рэк → Региональный рендер",
  },
  "master.preview": {
    title: "Preview Loop (Быстрое прослушивание)",
    desc: "Рендерит только выделенный фрагмент таймлайна (или первые 15 с) и мгновенно загружает в Слот B — удобно для быстрого подбора настроек.",
    section: "master",
    sectionLabel: "Мастер-рэк → Preview / Render",
  },
  "master.apply_region": {
    title: "Apply to Selection (Региональный мастеринг)",
    desc: "Применяет текущую цепочку (включая VST3) ТОЛЬКО к выделенному участку трека с плавным кросфейдом и сохраняет результат как новую версию в дереве проекта.",
    section: "master",
    sectionLabel: "Мастер-рэк → Региональный рендер",
  },
  "master.render_full": {
    title: "Render Full to B (Полный мастер)",
    desc: "Прогоняет весь трек через 7 ступеней + активные VST3, сохраняет новую версию в renders/, наследует теги автора, запускает X-Ray и загружает в Слот B.",
    section: "master",
    sectionLabel: "Мастер-рэк → Полный рендер",
  },

  // --- Lyrics & Karaoke (Panel 04) ---
  "lyrics.bind_selection": {
    title: "Bind Selection → Line",
    desc: "Привязывает выделенный на таймлайне фрагмент (Shift+Drag) как [start -> end] к текущей строке текста и переводит курсор на следующую строку — без прыжка скролла.",
    section: "lyrics",
    sectionLabel: "Караоке и субтитры (Panel 04)",
  },
  "lyrics.start_f8": {
    title: "Start [F8] — Начало строки на лету",
    desc: "Ставит таймкод начала текущей строки по текущему времени воспроизведения (удобно нажимать прямо во время прослушивания трека).",
    section: "lyrics",
    sectionLabel: "Караоке и субтитры (Panel 04)",
  },
  "lyrics.end_f9": {
    title: "End [F9] — Конец строки и переход ниже",
    desc: "Закрывает интервал [start -> end] для текущей строки и сразу переводит курсор на следующую строку для караоке-разметки.",
    section: "lyrics",
    sectionLabel: "Караоке и субтитры (Panel 04)",
  },
  "lyrics.dock": {
    title: "Режим стыковки панели лирики",
    desc: "Переключает панель между обычным стеком (STACK) и полноразмерной вертикальной колонкой справа (RIGHT) или слева (LEFT) от Студии.",
    section: "lyrics",
    sectionLabel: "Караоке и субтитры (Panel 04)",
  },

  // --- Beat Grid (Panel 06) ---
  "beatgrid.tap": {
    title: "Tap Tempo",
    desc: "Нажимайте в ритм трека (4+ нажатий), чтобы точно определить BPM вручную, если авто-детекция X-Ray ошиблась на сложной ритмике.",
    section: "beatgrid",
    sectionLabel: "Beat Grid и маркеры (Panel 06)",
  },
  "beatgrid.snap": {
    title: "Snap to Beat (Прилипание к сетке)",
    desc: "Притягивает клики по таймлайну, выделение Loop и стрелки ←/→ в режиме паузы строго к ближайшим долям такта.",
    section: "beatgrid",
    sectionLabel: "Beat Grid и маркеры (Panel 06)",
  },

  // --- Stems & MIDI (Panel 03) ---
  "stems.demucs": {
    title: "Demucs v4 (CUDA GPU)",
    desc: "Разделяет трек на 4 дорожки (Vocals, Drums, Bass, Other) на видеокарте NVIDIA с защитой от переполнения 4 ГБ VRAM (--segment 7).",
    section: "stems",
    sectionLabel: "GPU Stems & MIDI (Panel 03)",
  },
  "stems.roformer": {
    title: "BS-Roformer (CUDA GPU)",
    desc: "Топовая нейросеть для сверхчистого выделения вокала и инструментала (2 стема) на видеокарте NVIDIA.",
    section: "stems",
    sectionLabel: "GPU Stems & MIDI (Panel 03)",
  },
  "stems.midi": {
    title: "Extract MIDI (Basic Pitch)",
    desc: "Извлекает полифонические ноты (вокал, бас или полный микс) в интерактивный Piano Roll и файл .MID для DAW.",
    section: "stems",
    sectionLabel: "GPU Stems & MIDI (Panel 03)",
  },

  // --- VST3 Plugins (Panel 07) ---
  "vst3.add": {
    title: "Добавить VST3 в цепочку",
    desc: "Загружает выбранный 64-битный VST3-плагин через Pedalboard, автоматически строит слайдеры всех его параметров и включает его в Stage 6.5 Мастер-рэка.",
    section: "vst3",
    sectionLabel: "VST3-плагины (Panel 07)",
  },
};

/**
 * Automatic binding of existing DOM element IDs -> HELP_CATALOG keys
 * (works seamlessly alongside explicit data-help="..." attributes).
 */
export const ID_TO_HELP_KEY = {
  btnPlay: "transport.play",
  btnLoop: "transport.loop",
  btnSlotA: "transport.slot_a",
  btnSlotB: "transport.slot_b",
  btnSlotR: "transport.slot_r",
  btnLoudnessMatch: "transport.lufs_match",
  btnDim: "transport.dim",
  btnRestart: "transport.restart",
  btnShutdown: "transport.off",
  btnToggleExplorer: "studio.explorer",
  btnMono: "studio.mono",
  btnDualModeOverlay: "studio.dual_mode",
  btnDualModeSplit: "studio.dual_mode",
  btnDualModeSpecA: "studio.dual_mode",
  btnDualModeSpecSplit: "studio.dual_mode",
  masterPresetSelect: "master.preset",
  mHpfHz: "master.hpf_hz",
  mCut1Db: "master.cut1",
  mCut2Db: "master.cut2",
  mLowShelf: "master.low_shelf",
  mHighShelf: "master.high_shelf",
  mBassMonoHz: "master.bass_mono",
  mStereoWidth: "master.stereo_width",
  mMbLowRatio: "master.multiband",
  mMbMidRatio: "master.multiband",
  mMbHighRatio: "master.multiband",
  mSatDrive: "master.sat_drive",
  mGlueRatio: "master.glue_ratio",
  mRefMix: "master.ref_mix",
  mTargetLufs: "master.target_lufs",
  mCeilingDbtp: "master.ceiling_dbtp",
  mCrossfadeMs: "master.xfade",
  btnMasterPreview: "master.preview",
  btnMasterApplyRegion: "master.apply_region",
  btnMasterRender: "master.render_full",
  btnBindSelectionLine: "lyrics.bind_selection",
  btnMarkStart: "lyrics.start_f8",
  btnMarkEnd: "lyrics.end_f9",
  btnLyricsDock: "lyrics.dock",
  btnBgTap: "beatgrid.tap",
  btnBgSnap: "beatgrid.snap",
  btnRunDemucs: "stems.demucs",
  btnRunRoformer: "stems.roformer",
  btnRunMidi: "stems.midi",
  btnVst3Add: "vst3.add",
};

export const PANEL_TO_SECTION = {
  p01: "studio",
  p02: "studio",
  p03: "stems",
  p04: "lyrics",
  p05: "master",
  p06: "beatgrid",
  p07: "vst3",
};
