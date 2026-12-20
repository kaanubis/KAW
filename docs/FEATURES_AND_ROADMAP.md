# Реестр возможностей и Дорожная карта (KAW)

Статусы:
- `✅ Реализовано` — присутствует и работает в текущей кодовой базе (`KAW 0.1.0-beta`).
- `🗺️ Запланировано` — спроектировано в плане разработки, предстоит реализация.

---

## Обзор дорожной карты

```mermaid
flowchart LR
    P0["Фаза 0–2<br/>Ядро, UI, X-Ray<br/>✅"] --> P25["Фаза 2.5<br/>Экраны, Explorer, Настройки<br/>✅"]
    P25 --> P3["Фаза 3<br/>uv-Менеджер, Мастер-рэк<br/>✅"]
    P3 --> P35["Фаза 3.5<br/>Караоке, Beat Grid<br/>✅"]
    P35 --> P4["Фаза 4<br/>GPU Stems & MIDI<br/>✅"]
    P4 --> P45A["Фаза 4.5A<br/>LAN Access & Mobile<br/>✅"]
    P45A --> P45B["Фаза 4.5B<br/>Telegram-бот<br/>✅"]
    P45B --> P5["Фаза 5<br/>Релиз в корень и QA<br/>🗺️"]
```

---

## 1. Реализованные возможности (`✅ Реализовано`)

### Фаза 0: Ядро, CAS-хранилище и запуск (`✅ Реализовано`)
- `env_core` на Python 3.12 (`uv`): FastAPI, Uvicorn, `aiosqlite`, `mutagen`.
- База данных **SQLite WAL** (`catalog.db`) с таблицами `assets`, `analyses`, `engines`, `worker_runs`, `beat_grids`.
- **Content-Addressable Storage (`SHA-256`)** с дедупликацией при импорте (`.wav`, `.mp3`, `.flac`, `.ogg`, `.m4a`, `.aac`, `.aiff`, `.opus`), извлечением техметаданных через `ffprobe` и тегов через `mutagen`.
- Потоковый стриминг аудио с поддержкой **HTTP Range (`206 Partial Content`)**.
- **Нативная Windows-оболочка без браузера и консоли (`kaw_desktop.py`, `KAW_Studio.vbs`, `start_kaw.bat`):**
  - Запуск через `env_core\Scripts\pythonw.exe` на базе `pywebview` (Windows WebView2) + `pystray` + `pillow` с авто-подхватом уже запущенного Headless Core (Attach mode).
  - Динамический системный трей (`desktop.tray_enabled` по умолчанию `false`, `desktop.minimize_to_tray_on_close` по умолчанию `true`): включается в Настройках без перезапуска, меню (`Открыть KAW Studio` / `Обновить интерфейс` / `Выход`), сворачивание в трей при закрытии `×`.

### Фаза 1: Движок тем, A/B/R плеер и живые осциллографы (`✅ Реализовано`)
- **3 цветовые темы:**
  - `Factory Laser` (`factory_laser.json`, Read-Only эталон: `#000000` экраны, 1px лазерные контуры, 0px радиусы).
  - `Obsidian Broadcast` (`obsidian_broadcast.json`).
  - `Vintage Phosphor CRT` (`vintage_phosphor.json` — фосфор P31, scanlines, виньетка, phosphor glow).
- **Песочница тем (Live Preview)** с сохранением в `user_default.json` или именованный пресет и сбросом к заводскому эталону.
- **Web Audio A/B/R плеер:** мгновенное переключение слотов `A` / `B` / `R`, **Loudness Match** (автовыравнивание громкости), фильтры аудита (`SUB <250 Гц`, `MID 250–3500 Гц`, `HIGH >3500 Гц`, `MONO`), кнопка **`DIM` (-18 дБ)**.
- **Бесступенчатый зум вейвформы** (колесо мыши на Master Waveform Timeline + кнопка `ZOOM 1X`) и выделение фрагмента `Shift+Drag` для зацикливания (`L`).
- **Живые анализаторы (Panel 02):** 6-band RTA (`SUB · BASS · LMID · HMID · PRES · AIR`), гониометр, коррелометр фазы (`-1.0 ... +1.0`).

### Фаза 2: WorkerManager, Audio X-Ray и генератор отчётов (`✅ Реализовано`)
- `WorkerManager` с очередями `CPU Semaphore(2)` / `GPU Semaphore(1)` и стримингом прогресса в WebSocket.
- Изолированный воркер **`workers/w_xray.py`** (`engines/xray_librosa_010`):
  - Логарифмическая мел-спектрограмма `spectrogram.png` (отображается в Panel 01 в режимах `SPEC A` и `SPLIT SPEC A/B`), пики вейвформы `waveform_peaks.bin`.
  - Точный Integrated LUFS, Short-Term LUFS (окно 3с), 4x oversampled True Peak (dBTP), Sample Peak, RMS, Crest Factor, корреляция фазы, оценка BPM и массива долей (`beat_times_sec`), тональность (Krumhansl-Schmuckler), диагностика пика в первые 2 сек (`initial_transient_spike_db`), 6-полосная энергия и эвристический **Технический вердикт**.
- **Генератор отчётов (`report_generator.py`):** экспорт в `.MD`, `.JSON` и автономный `.HTML` (со встроенной base64-спектрограммой) с **полной историей редактирования и цепочкой DSP-рецептов (`edit_history` / lineage)** от корневого оригинала до текущего рендера.

### Фаза 2.5: Полноэкранные экраны, Project Explorer и Центр настроек (`✅ Реализовано`)
- Полноэкранные вкладки **`БИБЛИОТЕКА` / `СТУДИЯ` / `НАСТРОЙКИ`** с компактной верхней панелью и непрерывным воспроизведением при смене вкладок.
- **Выдвигающийся Project Explorer** в «Студии» (`F2` / `Ctrl+B`): одноколоночное дерево `PROJECTS → Группа → Трек`, реальные аудиофайлы, ветви рендеров, `spectrogram.png` и виртуальные объекты (`*metadata`, `*lyrics`, `*xray`, `*recipe`), полная клавиатурная навигация (`↑`/`↓`, `Enter`, `Shift+Enter`, `Backspace`, `Esc`).
- **Редактор метаданных** во вкладке «Библиотека» (`Name`, `Project`, `Title`, `Artist`, `Album`, `Genre`, `Year`, `Comment`) с автоматической вшивкой тегов через `ffmpeg` при экспорте.
- **Центр настроек:** конфигурация путей (`kaw_config.json`), атомарный **SQLite WAL Backup**, телеметрия дискового пространства и очистка `.cache/`, таблица замеров производительности воркеров (`worker_runs`), тумблеры **`Enable / Disable`** для воркеров без удаления, **SemVer-аудитор пакетов** (проверка PyPI с цветовой оценкой риска `safe` / `caution` / `breaking`).

### Фаза 3: `uv`-Менеджер движков, 7-ступенчатый Мастер-рэк и Экспорт (`✅ Реализовано`)
- **`EngineManager` (`engine_manager.py`):** установка и удаление изолированных `uv`-окружений из `engines_manifest.json` в один клик со стримингом логов в UI.
- **Воркер мастеринга `workers/w_master.py` (`engines/master_pedalboard_v1`):**
  - 7 ступеней (+ **Stage 6.5 `stage_vst3_inserts`**): `Input Trim & DC` → `Subtractive EQ` → `M/S & Bass Mono` → `3-Band Multiband Dynamics` → `Harmonic Saturator & Glue` → `Reference Spectral Matching (Slot R, mix 0–100%)` → **`VST3 Inserts (Panel 07)`** → `True Peak Limiter (-1.0 dBTP, 4x ISP) + Target LUFS + TPDF Dither (16-bit)`.
- **Подсистема VST3-плагинов (`plugin_manager.py`, `static/js/plugins.js`, `PANEL 07`):**
  - Сканирование портативной `./plugins/vst3/` и системной `C:\Program Files\Common Files\VST3`, изолированная инспекция параметров через `pedalboard.load_plugin`, встроенный 1-клик каталог бесплатных Open-Source VST3 (предустановлены **Dragonfly Reverb 3.2.10** и **Airwindows Consolidated**; доступен **DISTRHO DPF Plugins v1.7**).
  - Цепочка VST3 с автогенерацией слайдеров/переключателей и **нативным GUI плагина** (`POST /api/plugins/vst3/editor`, кнопка **`🎛 UI`**, индикатор `[UI STATE]`, сохранение и восстановление `plugin.raw_state` в `stage_vst3_inserts`) автоматически применяется в `PREVIEW LOOP`, `APPLY TO SELECTION` и `RENDER FULL TO B`.
  - **Строгое правило видимости панелей в Студии:** активный (установленный и включённый) модуль имеет видимую панель (вкл. свёрнутое состояние); выключенный модуль полностью скрывает свою панель.
- **Система контекстной помощи (`static/js/help_catalog.js`, `static/js/help_system.js`, `PANEL HELP`):**
  - Умные hover-балуны с настраиваемой задержкой (`0`/`500`/`700`/`1200` мс), интерактивной паузой при наведении внутрь балуна и переходом по ссылке `📖 ... ↗` в нужный раздел `docs/USER_GUIDE.md`.
  - Динамическая панель **`PANEL HELP`** в Студии: автоотслеживание активной панели/вкладки, фиксация **`❄ FREEZE`**, история `←`/`→`, выбор раздела и 4 режима компоновки (`STACK`, `HALF (50%)`, `DOCK: RIGHT`, `DOCK: LEFT`).
  - Подчиняется правилу видимости модулей (`МОДУЛЬ ПОМОЩИ: OFF` скрывает `PANEL HELP` и отключает балуны).
- **Предрелизные улучшения UI (широкоэкранная сетка, тракт VST3 и локализация `i18n`):**
  - Переключатель **`1 COL / 2 COL`** в верхней полосе Студии (рядом с `EXPLORER [F2]`) для 2-колоночной компоновки панелей независимо от `PANEL HELP` (сохраняется в `localStorage`).
  - Интерактивный бейдж **`↳ STAGE 6.5 VST3 [N ACTIVE]`** внутри `PANEL 05: MASTERING RACK` (между `05 REFERENCE MATCH` и `06 TRUE PEAK LIMITER`) с быстрым переходом к `PANEL 07: VST3 PLUGINS`.
  - Единая локализация **`i18n` (`RU / UA / EN`)**: модуль `static/js/i18n.js`, API `GET/POST /api/ui/config`, поле `ui.language` в `kaw_config.json`, карточка «ЯЗЫК ИНТЕРФЕЙСА (LOCALIZATION)» в Настройках с мгновенным переключением без перезагрузки.
  - Индивидуальные кнопки **`ON / OFF`** (bypass) для каждого из 6 модулей в UI.
  - 6 заводских пресетов: *Streaming Clean (-14 LUFS)*, *Club / Electronic (-9.5 LUFS)*, *AI Track De-Harsh (Suno/Udio Fix)*, *Стена звука*, *Больше воздуха*, *Мощные басы*.
  - 3 режима рендера: **`PREVIEW LOOP`** (быстрый срез выделенного фрагмента), **`APPLY TO SELECTION`** (Region-Based Mastering: обработка только выделенного фрагмента с 250 мс pre/post-roll и бесшовным raised-cosine кросфейдом `XFADE` обратно в полный трек), **`RENDER FULL TO B`** (полный рендер в дерево версий + авто-X-Ray).
- **Модуль экспорта аудио:** `WAV 24-bit`, `WAV 16-bit + TPDF Dither`, `FLAC`, `MP3 320k` (скачивание в браузер с поддержкой Unicode-имён RFC 5987 или прямое сохранение в `Export Dir`) с вшивкой отредактированных тегов.

### Фаза 3.5: Караоке-субтитры и Beat Grid (`✅ Реализовано`)
- **Караоке-субтитры (`subtitles.py` + Panel 04):**
  - Формат строк `[MM:SS.xx -> MM:SS.xx] Текст` (и одиночные `[MM:SS.xx]`).
  - Точная привязка выделения на таймлайне (**`BIND SELECTION → LINE`**) и быстрый **Tap-to-Sync** на лету (**`F8`** — начало, **`F9`** — конец + переход к следующей строке).
  - Живая караоке-подсветка активной строки при воспроизведении и клик по таймкоду для перемотки.
  - **Вертикальный докинг (`DOCK: STACK / RIGHT / LEFT`):** открепление панели субтитров на всю высоту окна слева или справа от инструментов студии.
  - Импорт и экспорт **`.srt`**, **`.lrc`** (Enhanced) и **`.vtt`**.
- **Beat Grid & Section Markers (Panel 06 + таблица `beat_grids`):**
  - Автоподгрузка `bpm` и реальных долей `beat_times_sec` из X-Ray.
  - `TAP TEMPO`, множители `0.5X` / `2X`, сдвиг сильной доли (`OFFSET ms` и `DOWNBEAT HERE`), генерация сетки (`GEN GRID`), отображение на таймлайне (`SHOW GRID`), прилипание Seek/Loop к сетке (**`SNAP TO BEAT`**), пользовательские маркеры секций (`[Intro]`, `[Drop]`, `[Chorus]` и т.д.).

### Фаза 4: GPU-декомпозиция Stems и MIDI (`✅ Реализовано`)
- **Воркер стемов `workers/w_stems.py`:** поддержка `stems_demucs_v4` (Demucs `htdemucs`, `--segment 7`, `--shifts 1`, авто-фолбэк `segment=4` → `CPU` при CUDA OOM) и `stems_roformer_gpu` (BS-Roformer, `mdx_batch_size=1`) строго через `GPU Semaphore(1)`.
- **Воркер MIDI `workers/w_midi.py` (`midi_basic_pitch`):** полифоническая транскрипция Spotify Basic Pitch из полного микса (Slot A) или любого выделенного стема с генерацией `notes.mid` и `notes.json`.
- **Panel 03:** синхронный мультитрек-микшер стемов (`Play`, `Mute`, `Solo`, громкость, скачивание отдельных WAV), **Canvas Piano Roll** с бегущим курсором и экспорт `.mid`.

### Фаза 4.5A: Headless Core, LAN Web Access и Mobile Companion Mode (`✅ Реализовано`)
- Переключатель **LAN Web Access (`0.0.0.0:8765`)** в «Настройках» с отображением локального IP/URL и управлением 6-значным PIN (`НОВЫЙ PIN`).
- Безопасность LAN: страница `/lan-auth`, `HttpOnly` cookie `kaw_lan_auth`, **Local-Only Guard (`403`)**, **Control Lease** (`Monitor Read-Only` + кнопка `ВЗЯТЬ УПРАВЛЕНИЕ`), защита занятых файлов (`409 Conflict`), **In-Flight Job Deduplication** и **State Sync** (`jobs_snapshot` + `GET /api/jobs/active`).
- **Mobile Companion Mode** (автоматически при ширине экрана `≤ 720px` или принудительно `/?mode=mobile`): скрывает тяжёлые инструменты обработки и предоставляет 4 сенсорных экрана — **Библиотека** (поиск, ветви, баннер активных задач ПК, `↓ MP3 320k`), **Плеер** (`▶/⏸`, seek, `A / B` + Loudness Match), **Лирика** (читалка с размером шрифта и караоке-подсветкой), **Отчёты** (X-Ray, вердикт, история правок, ссылки на `.HTML`/`.MD`).

### Фаза 4.5B: Автономный Telegram-бот (`✅ Реализовано`)
- **Изолированный движок `engines/bot_telegram/`** в `engines_manifest.json` (`Python 3.12`, `aiogram>=3.10,<4.0`, `httpx>=0.27`).
- **`bot_manager.py`:** управление дочерним процессом бота, хранение `TELEGRAM_BOT_TOKEN` в `.env`, генерация и одноразовая проверка 6-значного кода `/pair` (TTL 10 мин), кольцевой буфер логов (160 строк), защита внутренних вызовов заголовком `X-KAW-Internal-Token`.
- **Thin Bot Adapter (`integrations/telegram_bot/bot.py`):** общается с ядром строго через `http://127.0.0.1:8765` (ноль прямых обращений к SQLite, единый `WorkerManager`). При старте регистрирует меню команд Telegram (`set_my_commands`: `/recent`, `/status`, `/pair`, `/help`). Мобильный Inbox сохраняет `performer`/`title` из Telegram, подпись или reply текстом в `lyrics_text`; inline-кнопки **`🔬 X-Ray + Spec`**, **`🎧 MP3 320k`** (с `performer`), **`🎚 Мастеринг ▸`** (вложенное меню всех пресетов KAW + `⬅ Назад`), **`📄 HTML Report`**.
- **`start_kaw_bot.bat` и Attach/Detach:** запуск тихого Headless Core + бота в фоне без окна браузера; `start_kaw.bat` автоматически подхватывает (Attach) работающее ядро и бота.
- **UI (`index.html`, `app.js`):**
  - Динамический таб **`TELEGRAM ●`** (появляется при запущенном или включённом боте, индикатор 🟢 `IDLE` / 🟡 `BUSY` / 🔴 `ERROR`, кнопки `▶ START BOT`, `■ STOP BOT`, `GENERATE /pair CODE`, живой терминал логов).
  - **Умный выход (`OFF` → `smartExitOverlay`):** при активном боте предлагает **`[ ОСТАВИТЬ БОТА В ФОНЕ ]`** (закрывает только окно GUI), **`[ ОСТАНОВИТЬ ВСЁ ]`** или **`[ ОТМЕНА ]`**.

---

## 2. Безопасные нововведения `v0.2.0` (`✅ Реализовано`)

> **Принцип отбора `v0.2.0`:** внедрены только максимально безопасные функции с нулевым риском для GUI, CAS-целостности и производительности.

- **Пакетный импорт файлов и папок (`index.html`, `static/js/app.js`):**
  - Мультивыбор (`<input id="fileInput" multiple>`), отдельная кнопка **`+ ПАПКА`** (`webkitdirectory`) и рекурсивный Drag & Drop папок через `DataTransferItem.webkitGetAsEntry()`.
  - Функция `importBatch(files)`: тихая фильтрация не-медиа файлов без `alert()`, индикатор прогресса (`IMPORTING N / M...`), однократное обновление библиотеки в конце и защита CPU (`auto_xray=false` при импорте >1 файла одновременно).
- **Безопасное извлечение аудио и текстовых субтитров из видеоконтейнеров (`.mp4`, `.mkv`, `.mov`, `.webm`, `.avi`):**
  - Инспекция потоков через `ffprobe`, zero-reencode stream copy (`-c:a copy`) для 1–2ch стандартных кодеков или stereo FLAC downmix (`-ac 2`) для многоканальных дорожек. Видеопоток полностью отбрасывается; в Telegram-боте видео по-прежнему запрещено.
  - Автоматическое извлечение первой текстовой дорожки субтитров (`subrip`, `ass`/`ssa`, `webvtt`, `mov_text`) с очисткой ASS-тегов напрямую в `lyrics_text` (растровые `PGS`/`VobSub` игнорируются).
- **Пакетный импорт субтитров (`.srt`, `.vtt`, `.lrc`):**
  - Автоматическая привязка субтитров вторым проходом к импортированным или существующим трекам по совпадению базового имени файла (`stem`).
- **Кроссплатформенная поддержка Linux (x86_64 / WSL2) и CI/CD:**
  - `core/platform_utils.py`, `install_kaw.sh`, `start_kaw.sh`, `start_kaw_bot.sh`, `core/kaw-bot.service`, Linux VST3-каталог (`.tar.xz`/`.zip`) и GitHub Actions workflow `.github/workflows/release.yml`.

## 3. Отложенные / пересмотренные идеи (`🗺️ На рассмотрении`)
- **Batch X-Ray & Album Loudness Table:** сводная таблица громкости (`LUFS / dBTP / Crest / BPM / Key`) для нескольких треков.
- **Short-Term LUFS кривая на таймлайне** и замена `mutagen` (GPL-2.0) на MIT-альтернативу (`tinytag` + `ffprobe`).
- *Осознанно исключены из `v0.2.0` по итогам архитектурного аудита:* `Remote URL` (риски SSRF и ненадёжные ссылки), `report_only` / `NO AUDIO` (усложнение и риски для GUI), `Linked`-файлы без копирования (нарушение иммутабельности CAS).

---

## Changelog

### 2026-12-19 — Настройка пресетов Telegram-бота и защита от дубликатов процесса бота
- Добавлены эндпоинты `GET /api/bot/presets` и `POST /api/bot/presets` (`{"allowed_presets": [...]}`) с сохранением в `kaw_config.json → modules.telegram_bot.allowed_presets`.
- В карточку `МОДУЛИ: TELEGRAM BOT BRIDGE` в Настройках добавлен чеклист «Пресеты мастеринга, доступные в боте» (применяется на лету без перезапуска бота).
- Добавлена команда **`/lan`** в Telegram-бот (и в автоменю `set_my_commands`): возвращает владельцу ссылку `http://<LAN_IP>:8765/?mode=mobile` и текущий 6-значный PIN для быстрого входа с телефона.
- Исправлена синхронизация кнопок `START BOT / STOP BOT` и добавлена защита от дубликатов бота через `.cache/bot.pid` + `bot_manager.stop()` при перезапуске сервера.

### 2026-12-19 — Ротируемый debug-лог, UX нативного VST3 GUI и безконсольный рестарт
- Добавлен ротируемый debug-лог `logs/kaw_debug.log` (`kaw_logger.py`, 5 МБ × 3 файла, UTF-8) и эндпоинт `POST /api/system/client-log` для перехвата ошибок фронтенда (`window.onerror` / `unhandledrejection`).
- Добавлен Local-Only эндпоинт `POST /api/plugins/vst3/editor/close` для корректного закрытия нативного окна VST3 с сохранением `raw_state`; окно плагина автоматически позиционируется на основном мониторе `(140, 90)`; во время работы нативного GUI встроенные слайдеры слота в `PANEL 07` скрываются (остаётся компактная строка с `[NATIVE UI OPEN]` и кнопкой `✕ CLOSE UI`).
- Исправлен перезапуск `POST /api/system/restart` (`pythonw.exe` + `CREATE_NO_WINDOW` без `DETACHED_PROCESS`) — после рестарта консольное окно больше не появляется.

### 2026-12-19 — Обновлённое дерево Библиотеки (сводные карточки, сортировка, фильтры проектов и `source`)
- В `POST /api/assets/import` добавлен необязательный параметр `source` (`desktop` | `telegram`, сохраняется в `metadata.source`; Telegram-бот передаёт `source=telegram`).
- В `GET /api/library/timeline-tree` добавлена сводка на корневом уровне каждого проекта: `versions_count`, `reports_count`, `has_lyrics`, `from_telegram`, `duration_sec`, `latest_at`.
- В UI Библиотеки проекты переведены на раскрывающиеся карточки (`▸`/`▾`, кнопка `▾ ВСЕ` / `▸ ВСЕ`) со сводными бейджами (`🎚 N верс.`, `📊 M отч.`, `📝 Lyrics`, `✈ TG`, дата) и компактными однострочными строками отчётов и лирики; добавлены сортировка (`Дата ↓/↑`, `Имя А–Я / Я–А`) и фильтры проектов (`🎚 С версиями`, `📝 Со словами`, `✈ Из ТГ`).

### 2026-12-19 — Нативный GUI для VST3-плагинов (`🎛 UI` и сохранение `raw_state`)
- Добавлен Local-Only эндпоинт `POST /api/plugins/vst3/editor`, открывающий нативное окно VST3-плагина (`plugin.show_editor()`) в изолированном подпроцессе `master_pedalboard_v1` и возвращающий после закрытия `raw_state_b64` и `params`.
- В `PANEL 07: VST3 PLUGINS` добавлена кнопка **`🎛 UI`** в карточке каждого VST3-слота и индикатор `[UI STATE]`.
- В `workers/w_master.py` (`stage_vst3_inserts`) реализовано восстановление `plugin.raw_state` перед применением параметров, сохраняя сложные внутренние состояния плагинов (выбранный алгоритм из 300+ в *Airwindows Consolidated*, кривые реверберации в *DragonflyHallReverb* и т. д.).

### 2026-12-19 — Предрелизные улучшения UI: `1 COL / 2 COL`, бейдж `STAGE 6.5 VST3` и `i18n` (`RU / UA / EN`)
- Добавлен широкоэкранный переключатель **`1 COL / 2 COL`** в верхней полосе Студии (рядом с `EXPLORER [F2]`, сохраняется в `localStorage`, работает независимо от `PANEL HELP`).
- В `PANEL 05: MASTERING RACK` на входе в `06 TRUE PEAK LIMITER` добавлен интерактивный бейдж **`↳ STAGE 6.5 VST3 [N ACTIVE]`**, разворачивающий и прокручивающий к `PANEL 07: VST3 PLUGINS`.
- Реализована единая локализация **`i18n` (`RU / UA / EN`)**: `static/js/i18n.js`, эндпоинты `GET/POST /api/ui/config`, поле `ui.language` в `kaw_config.json` и карточка «ЯЗЫК ИНТЕРФЕЙСА (LOCALIZATION)» в Настройках с мгновенным переключением языка без перезагрузки.

### 2026-12-19 — Нативная Windows-оболочка (`kaw_desktop.py`), безконсольные лаунчеры и системный трей
- Добавлена нативная оболочка `kaw_desktop.py` (`pywebview` / Windows WebView2 + `pystray` + `pillow` в `env_core`) и безконсольные лаунчеры `KAW_Studio.vbs` и обновлённый `start_kaw.bat` (запуск через `pythonw.exe` без браузера и консоли, с Attach mode к фоновому серверу).
- Добавлены настройки `desktop.tray_enabled` (default `false`) и `desktop.minimize_to_tray_on_close` (default `true`) в `kaw_config.json`, эндпоинты `GET/POST /api/desktop/config` и карточка «DESKTOP ОБОЛОЧКА & СИСТЕМНЫЙ ТРЕЙ» в «Настройках».
- Реализовано динамическое включение иконки трея без перезапуска (меню: `Открыть KAW Studio` / `Обновить интерфейс` / `Выход`) и сворачивание в трей по кнопке `×`.

### 2026-12-18 — Система контекстной помощи (`PANEL HELP` и умные hover-балуны)
- Добавлены эндпоинты `GET /api/docs/guide` (парсинг секций `docs/USER_GUIDE.md` + настройки `modules.help_system`) и `POST /api/help/config` (`enabled`, `tooltip_delay_ms`: `0`/`500`/`700`/`1200` мс).
- Реализованы `static/js/help_catalog.js` и `static/js/help_system.js`: умные hover-балуны с интерактивной паузой и ссылкой `📖 ... ↗`, а также динамическая панель **`PANEL HELP`** (автоотслеживание контекста, `❄ FREEZE`, история `←`/`→`, 4 режима компоновки `STACK` / `HALF (50%)` / `DOCK: RIGHT` / `DOCK: LEFT`, скрытие при `МОДУЛЬ ПОМОЩИ: OFF`).

### 2026-12-18 — Подсистема VST3-плагинов (`PANEL 07`, Stage 6.5) и правило видимости модулей
- Добавлен `plugin_manager.py` и REST API `/api/plugins/vst3*` (сканирование `./plugins/vst3/` и `C:\Program Files\Common Files\VST3`, вкл/выкл модуля и отдельных плагинов, изолированная инспекция параметров через `pedalboard.load_plugin`, установка бесплатных Open-Source VST3 из каталога, удаление локальных плагинов).
- В Студии добавлена панель **`PANEL 07: VST3 PLUGINS`** (`static/js/plugins.js`) с автогенерацией контролов; в `workers/w_master.py` добавлен **Stage 6.5 (`stage_vst3_inserts`)** перед лимитером и фиксацией LUFS для всех режимов (`PREVIEW LOOP`, `APPLY TO SELECTION`, `RENDER FULL TO B`).
- Предустановлены 2 бесплатных Open-Source пакета: **Dragonfly Reverb 3.2.10** (4 плагина) и **Airwindows Consolidated** (300+ DSP-алгоритмов).
- Зафиксировано строгое правило видимости панелей в Студии: активный (установленный и включённый) модуль виден в Студии (даже в свёрнутом виде), выключенный — полностью скрыт.

### 2026-12-18 — Наследование тегов при мастеринге и улучшения Telegram-бота
- В `worker_manager.py` добавлено автоматическое наследование тегов (`artist`, `album`, `genre`, `date`, `comment`) от родительского трека ко всем рендерам мастеринга.
- В `integrations/telegram_bot/bot.py`: сохранение `performer`/`title` при загрузке и передача `performer` при отправке MP3/мастеров, вложенное inline-меню **`🎚 Мастеринг ▸`** со всеми пресетами KAW (`GET /api/master/presets`) + **`⬅ Назад`**, авторегистрация меню команд (`set_my_commands`: `/recent`, `/status`, `/pair`, `/help`).

### 2026-12-17 — UX-улучшения Студии (деревья слотов A/B/R, редактор лирики Undo/Redo + GPOS, панорамирование вейвформы)
- Выпадающие списки слотов `A/B/R` переведены на строгую группировку по деревьям проектов (оригинал `♪` → только его собственные рендеры `↳`).
- В редакторе лирики (`PANEL 04`) оставлены шрифты с OpenType `GPOS mark` для корректного отображения ударений, отключён `spellcheck`, добавлена история Undo/Redo до 100 шагов (`Ctrl+Z` / `Ctrl+Y` / `Ctrl+Shift+Z` в любой раскладке + кнопки `↶`/`↷`, включая вставку таймкодов и импорт).
- В `Master Timeline` и `PANEL 01` добавлена горизонтальная навигация при зуме (`zoom > 1`): `Alt + Drag` / средняя кнопка мыши, `Shift + колесо мыши`, интерактивная полоса прокрутки вдоль нижнего края канваса, а также точная клавиатурная навигация в режиме паузы (`←`/`→`, `Shift+←`/`→`, `Ctrl+↓`, `Ctrl+↑`).

### 2026-12-17 — Хронологическое дерево библиотеки, фильтры категорий и встроенный таб `📊 ОТЧЁТ`
- Добавлен эндпоинт `GET /api/library/timeline-tree` (хронологические деревья по входным трекам: аудио → X-Ray отчёт → лирика → рендеры → отчёты версий); `project_group` по умолчанию при импорте задаётся по имени входного файла.
- В десктопной «Библиотеке» и Mobile Companion Mode добавлены фильтры категорий `♪ АУДИО` / `📊 ОТЧЁТЫ` / `📝 ЛИРИКС`.
- Клик по отчёту в десктопе открывает встроенный динамический таб `📊 ОТЧЁТ` (`#tab-report` с `<iframe>` на `?format=html&inline=true` и кнопками скачивания `.MD`/`.JSON`/`.HTML`).
- Упрощён UX мобильной библиотеки: убраны лишние кнопки `SLOT A / SLOT B` — тап по треку/рендеру сразу открывает плеер с авто-подстановкой пары `ОРИГИНАЛ / РЕНДЕР` для A/B.

### 2026-12-17 — Inline-просмотр HTML-отчётов в Mobile Companion Mode
- В `GET /api/assets/{sha256}/report` добавлен query-параметр `inline=false|true` (`Content-Disposition: inline` при `inline=true`).
- В Mobile Companion Mode (`static/js/mobile.js`) кнопка `ОТКРЫТЬ .HTML ОТЧЁТ` переведена на `?format=html&inline=true` для просмотра прямо в мобильном браузере без скачивания.

### 2026-12-17 — Фаза 4.5B: Автономный Telegram-бот (Headless Core + Detachable Bot)
- Добавлен `uv`-движок `bot_telegram` (`aiogram>=3.10,<4.0`, `httpx>=0.27`) в `engines_manifest.json`.
- Реализованы `bot_manager.py`, `integrations/telegram_bot/bot.py` и скрипт автономного фонового запуска `start_kaw_bot.bat`.
- Добавлены REST-эндпоинты `/api/bot/*` (`status`, `token`, `start`, `stop`, `pair-code`, `verify-pair`, `event`), Local-Only Guard и события `bot_status` / `bot_log` в `/ws/events`.
- Обновлён UI: динамический таб `TELEGRAM ●` с живым терминалом логов и умный выход `OFF` (`smartExitOverlay`: оставить бота в фоне или остановить всё).

### 2026-12-17 — Базовый срез документации (Фазы 0–4.5A)
- Зафиксировано актуальное состояние кодовой базы `KAW 0.1.0-beta` по итогам реализации Фаз 0, 1, 2, 2.5, 3, 3.5, 4 и 4.5A.
- Создан полный комплект документации: `README.md`, `docs/ARCHITECTURE.md`, `docs/FEATURES_AND_ROADMAP.md`, `docs/API_REFERENCE.md`, `docs/USER_GUIDE.md`.
