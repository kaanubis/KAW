> 🌐 **Мова / Language:** [English](../README.md) · **Українська** · [Русский](README.ru.md)

# KaAnubis Audio Workbench (KAW) `v0.1.0-beta`

**KaAnubis Audio Workbench (KAW)** — локальна автономна аудіостанція для Windows 10/11, створена для **технічного аналізу аудіо (X-Ray), неруйнівного A/B/R-порівняння з Loudness Match, 7-ступеневого мастерингу + підтримки 64-бітних VST3-плагінів, караоке-синхронізації субтитрів, Beat Grid, GPU-розділення стемів/MIDI, мобільного доступу по LAN та автономного Telegram-бота**.

Працює у нативному вікні Windows WebView2 **без браузера та чорної консолі** (з опційною іконкою в системному треї).

![KAW Studio](screenshots/01_studio_main.png)

## Основні можливості
- **Нативна оболонка Windows WebView2** (`KAW_Studio.vbs`) без консолі + системний трей у Налаштуваннях + режим Attach до фонового Headless Core.
- **Синхронний A/B/R плеєр:** миттєве перемикання `Tab`, **ITU-R BS.1770 Loudness Match**, фільтри аудиту (`SUB`, `MID`, `HIGH`, `MONO`), `DIM -18 дБ`, 60 FPS RTA/Гоніометр/Фаза, зум без сходинок, `Alt+Drag` панорамування та клавіатурна навігація в паузі (`←/→`, `Shift+←/→`, `Ctrl+↑/↓`).
- **Audio X-Ray та звіти:** LUFS, 4x True Peak (dBTP), Crest Factor, фаза, 6-смугова енергія, BPM, тональність (Krumhansl-Schmuckler), спектрограма та звіти `.HTML` / `.MD` / `.JSON` з історією правок.
- **7-ступеневий Мастер-рек + хост 64-бітних VST3:** Stage 6.5 VST3 (із нативним вікном **`🎛 UI`** і збереженням `raw_state`), регіональний мастеринг (`APPLY TO SELECTION`) із кросфейдом, точна фіксація Target LUFS / True Peak та експорт у `WAV 24/16`, `FLAC`, `MP3 320k`.
- **Караоке-лірика та Beat Grid:** `.SRT` / `.LRC` / `.VTT`, шрифти з OpenType `GPOS mark` для коректних наголосів, Undo/Redo на 100 кроків, вертикальний докінг та маркери секцій.
- **Хронологічна Бібліотека:** згортувані картки проектів (`верс.`, `звітів`, `Lyrics`, `✈ TG`), сортування, фільтри, редактор тегів і клавіатурний `Project Explorer [F2]`.
- **Опційні GPU-двигуни (1 клік):** Demucs v4, BS-Roformer (CUDA), Basic Pitch MIDI.
- **LAN Mobile Companion & Telegram-бот:** мобільний інтерфейс (`≤ 720px`) із 6-значним PIN та Local-Only Guard; автономний Telegram-бот (`start_kaw_bot.bat`, `/recent`, `/lan`, `/status`, меню пресетів).
- **4 теми (включно зі світлою `Studio Daylight`)**, `1 COL / 2 COL`, контекстна **`PANEL HELP`** і миттєве перемикання мови **`EN / UA / RU`** (за замовчуванням — англійська).

## Швидкий старт
1. **Портативна версія (`KAW-0.1.0-beta-Portable-win64.zip`):** розпакуйте в будь-яку папку й запустіть **`KAW_Studio.vbs`** (Python 3.12, статичний LGPL FFmpeg, `uv`, X-Ray, Master Rack, Telegram Bot та безкоштовні VST3 вже всередині).
2. **Мінімальний інсталятор (`KAW-0.1.0-beta-Online-Setup.zip`):** розпакуйте й запустіть **`install_kaw.bat`**.

## Автор та ліцензія
- **Автор:** KaAnubis (`kaanubis@gmail.com`)
- **Ліцензія:** MIT License ([LICENSE](../LICENSE) та [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md)).
