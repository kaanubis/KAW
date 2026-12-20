> 🌐 **Язык / Language:** [English](../README.md) · [Українська](README.uk.md) · **Русский**

# KaAnubis Audio Workbench (KAW) `0.1.0-beta`

**Локальная модульная аудио-лаборатория для анализа, мастеринга, караоке-синхронизации, GPU-разделения стемов/MIDI и неразрушающего версионирования аудиофайлов.**

`Windows 10/11` · `Native WebView2 (Zero-Console)` · `Python 3.12 + uv` · `CUDA 4GB VRAM Safe` · `VST3 Native GUI` · `LAN Mobile Companion` · `Telegram Bot` · `RU / UA / EN` · `MIT License`

![KAW Studio — Laser Oscilloscope, Split Spectrogram A/B и Audio X-Ray](screenshots/01_studio_main.png)

---

## Ключевые возможности

- **🔬 Audio X-Ray и A/B/R-сравнение:** мгновенное переключение слотов `A` / `B` / `R` с **Loudness Match** (`⚖`), фильтры аудита (`SUB`, `MID`, `HIGH`, `MONO`, `DIM -18 дБ`), логарифмическая спектрограмма **`SPLIT SPEC A/B`**, живые 6-band RTA, гониометр, фаза, точный **Integrated/Short-Term LUFS**, **4× True Peak (dBTP)**, Crest Factor, BPM, тональность и автоматический **Технический вердикт**.
- **🎚 7-ступенчатый Мастер-рэк + VST3 Inserts (Stage 6.5):** `Input Trim & DC` → `Subtractive EQ` → `M/S & Bass Mono` → `3-Band Multiband` → `Saturator & Glue` → `Reference Match (Slot R)` → **цепочка внешних VST3-плагинов** (с автогенерацией слайдеров и открытием родного GUI-окна `🎛 UI` + сохранением `raw_state`) → `True Peak Limiter (-1.0 dBTP) + TPDF Dither`. Поддержка **`PREVIEW LOOP`**, **`APPLY TO SELECTION`** (Region-Based Mastering с кросфейдом `XFADE`) и **`RENDER FULL TO B`**.
- **🎤 Караоке-субтитры и Beat Grid:** разметка `[start -> end]` выделением на таймлайне или на лету (**Tap-to-Sync `F8`/`F9`**), вертикальный докинг (`DOCK: RIGHT/LEFT`), шрифты с поддержкой ударений (`GPOS mark`), Undo/Redo до 100 шагов, импорт/экспорт **`.SRT` / `.LRC` / `.VTT`**, а также **Beat Grid** (`TAP TEMPO`, `SNAP TO BEAT`, маркеры секций).
- **🎛 GPU-декомпозиция Stems & MIDI (оптимизировано под 4 ГБ VRAM):** **Demucs v4** (`--segment 7`, авто-фолбэк при CUDA OOM) и **BS-Roformer** (`batch_size=1`) под строгим `GPU Semaphore(1)` + **Spotify Basic Pitch** (Canvas Piano Roll и экспорт `.mid`) в изолированных `uv`-окружениях.
- **🗂 Неразрушающее CAS-хранилище (`SHA-256`) и Отчёты:** дедупликация оригиналов, хронологические деревья проектов, наследование тегов (`artist`, `album`, `genre`, `date`, `comment`), экспорт в `WAV 24/16+TPDF`, `FLAC`, `MP3 320k` и генерация автономных отчётов **`.HTML` / `.MD` / `.JSON`** с полной историей DSP-рецептов.
- **📱 LAN Mobile Companion и автономный Telegram-бот:** доступ с телефона по локальной сети (6-значный PIN, `HttpOnly` cookie, 4 сенсорных экрана) и фоновый **Thin Bot Adapter** (`start_kaw_bot.bat`, команды `/recent`, `/status`, `/lan`, `/pair`, мобильный Inbox и удалённый мастеринг).
- **🖥 Нативная Windows-оболочка и персонализация:** запуск без браузера и консоли (`core/kaw_desktop.py` на WebView2 + опциональный системный трей), **3 темы** (*Factory Laser*, *Obsidian Broadcast*, *Vintage Phosphor CRT*) + Песочница тем, локализация **`RU / UA / EN`**, режим **`1 COL / 2 COL`** и встроенная контекстная помощь (`PANEL HELP`).

---

## Галерея интерфейса

### Студия: 2-колоночная сетка (`2 COL`), Project Explorer и Мастер-рэк
![Студия — 2 COL, Project Explorer и Мастер-рэк](screenshots/02_studio_mastering_vst3.png)

### Библиотека: хронологические карточки проектов, фильтры и редактор метаданных
![Библиотека — хронологические деревья, фильтры и экспорт](screenshots/03_library.png)

### Центр настроек: `uv`-движки, GPU-телеметрия, SemVer и Песочница тем
![Настройки — движки, SemVer-аудитор и Песочница тем](screenshots/04_settings.png)

### Mobile Companion Mode (`≤ 720px` или `/?mode=mobile`)
<p align="center">
  <img src="screenshots/05_mobile_companion.png" alt="KAW Mobile Companion Mode" width="320" />
</p>

---

## Архитектура в одном взгляде

```mermaid
flowchart LR
    UI["Нативное окно (WebView2)<br/>Mobile Companion · Telegram Bot"] <-->|REST · HTTP Range · WS| CORE["KAW Core (FastAPI + Uvicorn :8765)"]
    CORE <--> DB[("SQLite WAL<br/>catalog.db")]
    CORE <--> CAS["CAS Storage<br/>media_pool/ · renders/ · .cache/"]
    CORE --> WM["WorkerManager<br/>CPU Sem(2) · GPU Sem(1)"]
    WM --> W["Изолированные uv-воркеры<br/>w_xray · w_master (+VST3) · w_stems · w_midi"]
```

---

## Установка и быстрый старт

### Вариант 1: Онлайн-установщик (`install_kaw.bat`)
1. Запустите **`install_kaw.bat`** — скрипт автоматически:
   - скачает `uv` и статический **FFmpeg/FFprobe (BtbN Static LGPL)** в `./bin/`;
   - создаст изолированное ядро `env_core` (Python 3.12);
   - по выбору установит движки **X-Ray**, **Mastering Rack**, **Telegram Bot** и бесплатный пакет VST3 (**Dragonfly Reverb + Airwindows Consolidated**);
   - создаст чистый `kaw_config.json` и ярлык **`KAW Studio`** на Рабочем столе.
2. Запускайте приложение через ярлык **`KAW Studio`**, **`KAW_Studio.vbs`** (полностью без мигания консоли) или **`start_kaw.bat`**.

### Вариант 2: Фоновый режим с Telegram-ботом
- Запустите **`start_kaw_bot.bat`** (или `./start_kaw_bot.sh` на Linux) — поднимется тихий **Headless Core + Telegram-бот** без окна интерфейса.
- В любой момент откройте **`KAW_Studio.vbs`** — окно автоматически подключится к работающему ядру (**Attach mode**).

---

## Что входит в каждую сборку (из коробки vs. докачка отдельно)

| Сборка | Входит в сборку (работает сразу из коробки) | Докачивается отдельно по желанию |
| :--- | :--- | :--- |
| **`KAW-0.1.0-beta-Portable-win64.zip`** *(~344 МБ)* | Автономный Python 3.12, `uv`, статический LGPL `ffmpeg`/`ffprobe`, `env_core` (FastAPI + WebView2 + трей), **Audio X-Ray** (`xray_librosa_010`), **7-ступенчатый Мастер-рэк + VST3-хост** (`master_pedalboard_v1`), **движок Telegram-бота** (`bot_telegram`), бесплатные VST3 (*Dragonfly Reverb* + *Airwindows Consolidated*). Работает сразу после распаковки без интернета. | Тяжёлые AI-движки (**Demucs v4**, **BS-Roformer**, **Basic Pitch MIDI** — ставятся в 1 клик в *Настройки → Движки*), доп. пакеты из каталога VST3 (*DISTRHO DPF*), ваши сторонние 64-битные VST3-плагины и токен `@BotFather` для Telegram-бота. |
| **`KAW-0.1.0-beta-Online-Setup.zip`** *(~1.2 МБ)* / клон репозитория | Исходный код KAW, лаунчеры (`install_kaw.bat` / `install_kaw.sh`), темы и документация. | При первом запуске установщик сам скачает `uv`, статический LGPL `ffmpeg`/`ffprobe`, Python 3.12 + `env_core` и выбранные вами модули (X-Ray, Мастер-рэк, Telegram-бот, бесплатный пакет VST3). AI-движки Stems/MIDI также докачиваются отдельно в Настройках. |
| **`KAW-0.1.0-beta-Portable-linux-x86_64.tar.gz`** | Автономное окружение Linux, `uv`, ядро FastAPI, базовые движки (`X-Ray`, `Master`, `Bot`) и шаблон сервиса `systemd` (`core/kaw-bot.service`). | Системный пакет `libatomic1` (и опционально `gir1.2-webkit2-4.1` для нативного окна), опциональные GPU-движки Stems/MIDI и Linux-сборки `.vst3`-плагинов. |

> **Почему GPU Stems и MIDI не вшиты в базовый архив?** PyTorch + CUDA (`Demucs v4`, `BS-Roformer`) и `Basic Pitch` занимают ~3–7 ГБ вместе с весами моделей. Установка по требованию в 1 клик через `uv` позволяет держать базовую сборку компактной и быстрой.

---

## Особенности для каждой из платформ

- **Windows 10 / 11 (x64) — основная платформа:**
  - Нативное безконсольное окно **WebView2** (`KAW_Studio.vbs` / `start_kaw.bat`) без браузера + опциональная иконка в системном трее.
  - Полноценный **нативный GUI 64-битных VST3-плагинов** (`🎛 UI`) с сохранением `raw_state`, сканирование `./plugins/vst3/` и `C:\Program Files\Common Files\VST3`.
  - Аппаратное ускорение NVIDIA CUDA, настроенное под 4 ГБ VRAM (напр. RTX 3050 Ti) со строгим `GPU Semaphore(1)` и авто-фолбэком при нехватке памяти.
- **Linux (x86_64) и WSL2:**
  - Требуется `libatomic1` (`sudo apt install -y libatomic1`). Для нативного окна GUI вместо открытия в браузере нужен WebKit2GTK (`gir1.2-webkit2-4.1`); без графической сессии поддерживается режим `./start_kaw.sh --headless`.
  - Отлично подходит для круглосуточного фонового **Headless Core + Telegram-бота** через `systemd` (`core/kaw-bot.service`).
  - VST3-плагины должны быть скомпилированы под **Linux x86_64** (Windows `.vst3` на Linux не работают). Нативное окно плагина (`🎛 UI`) требует активного X11/Wayland-дисплея; в headless/WSL2 без GUI доступны встроенные слайдеры параметров.
- **Смартфоны и планшеты (iOS / Android по LAN):**
  - Не требуют установки приложения — откройте `http://<LAN_IP>:8765/?mode=mobile` в браузере (или отправьте `/lan` вашему Telegram-боту для получения готовой ссылки и PIN).
  - Защита 6-значным PIN (`HttpOnly` cookie) и **Local-Only Guard (`403`)**, запрещающий с удалённых устройств управление хост-системой, перезапуск и открытие нативных окон VST3.

---

## Безопасность, приоритеты заявок и обратная связь

- **Приоритет №1 — Безопасность:** в первую очередь рассматриваются и исправляются заявки, связанные с безопасностью (LAN-авторизация, Local-Only Guard, проверка путей, хранение токенов, изоляция процессов).
- **Приоритет №2 — Функционал:** запросы на изменение или расширение функционала рассматриваются во вторую очередь — после вопросов безопасности и стабильности.
- **Обратная связь и практический опыт:** я буду очень рад вашей обратной связи, сообщениям о багах и особенно — **примерам того, как KAW пригодился вам на практике** (мастеринг, чистка AI-треков, караоке-субтитры, разбор на стемы или ведение аудио-архива). Пишите в Issues / Discussions или на почту!

---

## Основные горячие клавиши

| Клавиша | Действие |
| :--- | :--- |
| **`Space`** | Play / Pause |
| **`Tab`** | Мгновенное переключение **Слот A ↔ Слот B** |
| **`L` / `M` / `D`** | Loop выделения / **MONO**-проверка / **DIM** (-18 дБ) |
| **`F2`** или **`Ctrl+B`** | Открыть / скрыть **Project Explorer** |
| **`F8` / `F9`** | Караоке **Tap-to-Sync** (начало / конец строки + переход к следующей) |
| **`Shift + Drag` / `Колесо` / `Alt + Drag`** | Выделение фрагмента / бесступенчатый зум / панорамирование вейвформы |
| **`←` / `→` / `Ctrl+↓` / `Ctrl+↑`** | Точная навигация по вейвформу в режиме паузы |

---

## Структура директорий

```text
KAW\
├── install_kaw.bat          # Онлайн-установщик (uv, FFmpeg LGPL, env_core, движки, VST3, ярлык)
├── KAW_Studio.vbs           # Безконсольный VBS-лаунчер нативной оболочки
├── start_kaw.bat            # BAT-лаунчер нативной оболочки
├── start_kaw_bot.bat        # Автономный запуск Headless Core + Telegram-бота в фоне
├── core/                    # Ядро FastAPI, менеджеры, kaw_desktop.py, workers/, static/, integrations/
├── bin/                     # Локальные утилиты (uv.exe, ffmpeg.exe, ffprobe.exe)
├── env_core/ · engines/     # Изолированные uv-окружения ядра и воркеров
├── plugins/vst3/            # Портативные VST3-плагины (Dragonfly Reverb, Airwindows Consolidated)
├── themes/                  # factory_laser.json, obsidian_broadcast.json, vintage_phosphor.json
├── media_pool/ · renders/   # CAS-хранилище оригиналов и рендеров мастеринга
├── backups/ · logs/ · .cache/
├── LICENSE                  # Лицензия собственного кода KAW (MIT License)
├── THIRD_PARTY_LICENSES.md  # Реестр лицензий сторонних библиотек, движков, CLI и VST3
└── docs/                    # Техническая документация и скриншоты
```

---

## Навигация по документации

| Документ | Содержание |
| :--- | :--- |
| **[docs/CLI_GUIDE.md](CLI_GUIDE.md)** | Пакетная обработка и командная строка (`kaw-cli.bat` / `kaw-cli.sh`), именованные пресеты `./presets/*.json`, отчёты `.md`/`.json`/`.html` и поиск по короткому хешу. |
| **[docs/USER_GUIDE.md](USER_GUIDE.md)** | Практическое руководство: вкладки, горячие клавиши, Project Explorer, Мастер-рэк + VST3, караоке-субтитры, Beat Grid, Stems/MIDI, LAN Mobile Companion, Telegram-бот, контекстная помощь и системный трей. |
| **[docs/ARCHITECTURE.md](ARCHITECTURE.md)** | Архитектура «Хаб + Изолированные воркеры (`uv`)», CAS (`SHA-256`) + дерево версий, схема SQLite WAL, очереди CPU/GPU, жизненный цикл процессов и модель безопасности LAN. |
| **[docs/API_REFERENCE.md](API_REFERENCE.md)** | Полный справочник REST и WebSocket эндпоинтов `app.py`, CLI-контракт воркеров (`w_xray`, `w_master`, `w_stems`, `w_midi`), схемы `kaw_config.json` и `engines_manifest.json`. |
| **[docs/FEATURES_AND_ROADMAP.md](FEATURES_AND_ROADMAP.md)** | Реестр реализованных (`✅`) и запланированных (`🗺️`) возможностей и полный `Changelog`. |
| **[LICENSE](../LICENSE)** | Текст лицензии **MIT License** для собственного исходного кода KAW. |
| **[THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md)** | Реестр сторонних Open-Source компонентов (SPDX), ссылки на источники и политика совместимости (MIT / LGPL / GPL). |

---

## Автор и лицензия

- **Автор:** KaAnubis (`kaanubis@gmail.com`)
- **Лицензия:** **MIT License** — см. [LICENSE](../LICENSE) и [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md).
