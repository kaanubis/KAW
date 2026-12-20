# Справочник API, воркеров и конфигураций (KAW)

Все эндпоинты и контракты сверены с текущей реализацией в `app.py`, `worker_manager.py`, `engine_manager.py`, `config_manager.py` и `workers/*.py`.

Базовый адрес по умолчанию: `http://127.0.0.1:8765` (или `http://<LAN_IP>:8765` при включённом LAN Access).

---

## 1. REST API (`app.py`)

### 1.1. Система, конфигурация и обслуживание

| Метод | Путь | Описание | Примечания / Безопасность |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Главная страница UI (`static/index.html`) | Поддерживает `?mode=mobile` / `?mode=desktop` |
| `GET` | `/api/system/health` | Статус ядра, `boot_id`, наличие `uv`/`ffmpeg`/`ffprobe`, инфо GPU (`nvidia-smi`), число WS-клиентов | Используется `start_kaw.bat` (Attach) и рестартом |
| `POST` | `/api/system/restart` | Мягкий перезапуск сервера без окна консоли (`pythonw.exe` + `CREATE_NO_WINDOW`) с актуальным `bind_host` | **Local-Only (`403` для LAN)** |
| `POST` | `/api/system/shutdown` | Остановка локального сервера | **Local-Only (`403` для LAN)** |
| `POST` | `/api/system/client-log` | Запись клиентских ошибок (`window.onerror` / `unhandledrejection`) в ротируемый debug-лог `logs/kaw_debug.log` (5 МБ × 3, UTF-8) | Body: JSON события ошибки |
| `GET` | `/api/config` | Текущая конфигурация `kaw_config.json` | — |
| `PUT` | `/api/config` | Сохранение `kaw_config.json` (создаёт директории при необходимости, шлёт WS `config_updated`) | Body: JSON конфига |
| `GET` | `/api/system/storage` | Размеры `catalog.db`, `media_pool`, `renders`, `.cache`, `engines`, `backups` и `total_bytes` | — |
| `POST` | `/api/system/backup` | Атомарный горячий бэкап SQLite WAL (`sqlite3.backup`) в `backup_dir` | Возвращает `path`, `size_bytes` |
| `POST` | `/api/system/clear-cache` | Очистка содержимого `.cache/` | Возвращает `removed_entries` |
| `GET` | `/api/system/perf` | Последние 30 записей телеметрии из `worker_runs` | — |
| `GET` | `/api/system/packages` | Установленные версии пакетов в `env_core` и установленных движках | Query: `?check_updates=true` (запрос PyPI + SemVer-риск) |
| `POST` | `/api/system/open-external` | Открыть файл системной программой (`os.startfile`) | **Local-Only (`403` для LAN)**; проверка allowed roots. Body: `{"path": "..."}` |
| `POST` | `/api/system/reveal-in-explorer` | Показать файл/папку в Проводнике Windows (`explorer.exe /select`) | **Local-Only (`403` для LAN)**; проверка allowed roots. Body: `{"path": "..."}` |

### 1.2. Ассеты, аудио-стриминг, метаданные и Project Explorer

| Метод | Путь | Описание | Параметры / Body |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/assets/import` | Импорт аудиофайла в CAS (`SHA-256` дедупликация + авто-запуск X-Ray) | `multipart/form-data`: `file`, `project_group` (опц., по умолчанию — имя входного файла без расширения), `source` (опц.: `"desktop"` \| `"telegram"`, сохраняется в `metadata.source`) |
| `GET` | `/api/assets` | Список всех ассетов (с `abs_file_path`) + пути `storage_dirs` | — |
| `GET` | `/api/library/timeline-tree` | Хронологические деревья проектов, строго разделённые по входным трекам (`♪ Входной файл → 📊 Отчёт X-Ray → 📝 Лирика → 🎚 Версия (Рендер) → 📊 Отчёт версии → ...`) со сводкой на корневом уровне каждого проекта: `versions_count`, `reports_count`, `has_lyrics`, `from_telegram`, `duration_sec`, `latest_at` | Используется в десктопной «Библиотеке» и Mobile Companion Mode |
| `GET` | `/api/assets/{sha256}` | Детальная информация об ассете | — |
| `PUT` | `/api/assets/{sha256}/metadata` | Обновление `display_name`, `project_group` и словаря `tags` | Body: `{"display_name"?, "project_group"?, "tags"?: {...}}` |
| `DELETE` | `/api/assets/{sha256}` | Удаление ассета из БД, с диска и из `.cache/` | **`409 Conflict`**, если ассет занят активным воркером |
| `GET` | `/api/audio/{sha256}` | Стриминг аудиофайла с поддержкой `Range: bytes=start-end` (`206 Partial Content`) | Header: `Range` (опц.) |
| `GET` | `/api/assets/{sha256}/export` | Экспорт аудио через `ffmpeg` с вшивкой отредактированных тегов | Query: `format` (`wav24`\|`wav16`\|`flac`\|`mp3_320`), `save_to_disk` (`bool`) |
| `GET` | `/api/project-fs` | Виртуальное дерево файлов для Project Explorer (`PROJECTS → Group → Track`) | Включает оригиналы, ветви, `spectrogram.png` и `*metadata`/`*lyrics`/`*xray`/`*recipe` |

### 1.3. X-Ray, Отчёты, Субтитры и Beat Grid

| Метод | Путь | Описание | Параметры / Body |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/assets/{sha256}/xray` | Запуск воркера `w_xray.py` (с проверкой кэша и дедупликацией) | Query: `force` (`bool`, default `false`) |
| `GET` | `/api/assets/{sha256}/xray` | Получить сохранённые метрики (`summary`, `timeline`, `spectrogram_url`) | Возвращает `{"ready": false}` если не вычислено |
| `GET` | `/api/assets/{sha256}/spectrogram.png` | PNG-файл логарифмической мел-спектрограммы | — |
| `GET` | `/api/assets/{sha256}/report` | Генерация и скачивание/просмотр отчёта с полной историей редактирования (lineage) | Query: `format` (`md`\|`json`\|`html`), `inline` (`bool`, default `false` — при `true` отдаёт `Content-Disposition: inline` для просмотра в браузере без скачивания) |
| `PUT` | `/api/assets/{sha256}/lyrics` | Сохранение текста лирики / таймкодов караоке | Body: `{"lyrics_text": "..."}` |
| `GET` | `/api/assets/{sha256}/subtitles/export` | Экспорт субтитров из `lyrics_text` | Query: `format` (`srt`\|`lrc`\|`vtt`) |
| `POST` | `/api/assets/{sha256}/subtitles/import` | Импорт `.srt`/`.lrc`/`.vtt` с конвертацией во внутренний формат KAW | `multipart/form-data`: `file` |
| `GET` | `/api/assets/{sha256}/beatgrid` | Получить сохранённую сетку бита (или авто-фолбэк из X-Ray `beat_times_sec`) | — |
| `PUT` | `/api/assets/{sha256}/beatgrid` | Сохранить сетку бита и маркеры секций | Body: `{"bpm", "offset_sec", "multiplier", "beats": [...], "markers": [...]}` |

### 1.4. Мастеринг, Stems, MIDI и Движки (`uv`)

| Метод | Путь | Описание | Параметры / Body |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/master/presets` | Список 6 заводских пресетов мастеринга | — |
| `POST` | `/api/assets/{sha256}/master` | Запуск 7-ступенчатого мастеринга (`w_master.py`) | Body: `{"recipe": {...}, "label": "Master", "reference_sha256"?: "..."}` |
| `POST` | `/api/assets/{sha256}/stems` | Запуск GPU-разделения стемов (`w_stems.py`, `GPU Semaphore(1)`) | Body: `{"engine_id": "stems_demucs_v4"\|"stems_roformer_gpu", "force": false}` |
| `GET` | `/api/assets/{sha256}/stems` | Список готовых наборов стемов и их URL | — |
| `GET` | `/api/assets/{sha256}/stems/{engine_id}/{filename}` | Стриминг или скачивание WAV-дорожки стема | Query: `download` (`bool`) |
| `POST` | `/api/assets/{sha256}/midi` | Запуск Basic Pitch (`w_midi.py`) на полном миксе или конкретном стеме | Body: `{"stem_engine"?: "...", "stem_name"?: "...", "force": false}` |
| `GET` | `/api/assets/{sha256}/midi` | Получить массив нот `notes` для Canvas Piano Roll и `download_url` | — |
| `GET` | `/api/assets/{sha256}/midi/download` | Скачать `notes.mid` | — |
| `GET` | `/api/engines` | Список движков и их актуальный статус (`READY`/`MISSING`/`INSTALLING`/`ERROR`) | — |
| `POST` | `/api/engines/{engine_id}/toggle` | Включить/отключить движок в UI без удаления с диска | Body: `{"enabled": true\|false}` |
| `POST` | `/api/engines/{engine_id}/install` | Установить движок через `uv venv` + `uv pip install` (асинхронно, логи в WS) | — |
| `DELETE` | `/api/engines/{engine_id}` | Удалить `engines/<engine_id>` с диска | — |
| `GET` | `/api/jobs/active` | Список текущих `queued` / `running` задач `WorkerManager` | — |
| `POST` | `/api/jobs/{job_id}/cancel` | Принудительная отмена активной задачи (`taskkill /F /T`) | — |

### 1.5. Темы, LAN-авторизация и Control Lease

| Метод | Путь | Описание | Примечания |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/themes` | Список всех `.json` тем в `themes/` и активная тема (`user_default.json`) | — |
| `GET` | `/api/themes/{filename}` | Загрузить JSON конкретной темы | — |
| `POST` | `/api/themes/save` | Сохранить тему (обновляет и `user_default.json`) | `403` для `factory_laser.json` |
| `POST` | `/api/themes/reset` | Сбросить `user_default.json` к `factory_laser.json` | — |
| `GET` | `/lan-auth` | HTML-страница ввода 6-значного LAN PIN | Доступна без авторизации |
| `POST` | `/api/auth/pin` | Проверка PIN и установка `HttpOnly` cookie `kaw_lan_auth` (7 дней) | Body: `{"pin": "123456"}` |
| `GET` | `/api/network/info` | `is_local`, `lan_enabled`, `lan_ip`, `lan_url`, `pin` (`null` для удалённых IP) | — |
| `POST` | `/api/network/regenerate-pin` | Генерация нового 6-значного PIN (сбрасывает старые LAN-сессии) | **Local-Only (`403` для LAN)** |
| `GET` | `/api/control/status` | Текущий владелец `CONTROL_LEASE` (`controller_id`, `label`, `is_local`) | — |
| `POST` | `/api/control/claim` | Захватить управление (рассылает WS `control_changed`) | Body: `{"client_id": "...", "label": "..."}` |

### 1.6. Telegram-бот (`bot_manager.py`)

| Метод | Путь | Описание | Примечания / Безопасность |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/bot/status` | Статус бота (`running`, `pid`, `status`, `detail`, `engine_installed`, `token_configured`, `owner_telegram_id`, `pair_code`, `logs`) | — |
| `POST` | `/api/bot/token` | Сохранить `TELEGRAM_BOT_TOKEN` в локальный `.env` | **Local-Only (`403` для LAN)**. Body: `{"token": "..."}` |
| `POST` | `/api/bot/start` | Запустить дочерний процесс `integrations/telegram_bot/bot.py` | **Local-Only (`403` для LAN)** |
| `POST` | `/api/bot/stop` | Остановить процесс бота (`taskkill /F /T`) | **Local-Only (`403` для LAN)** |
| `POST` | `/api/bot/pair-code` | Сгенерировать одноразовый 6-значный код `/pair` (действует 600 сек) | **Local-Only (`403` для LAN)** |
| `POST` | `/api/bot/verify-pair` | Проверить и погасить код `/pair`, записать `owner_telegram_id` | Требует заголовок `X-KAW-Internal-Token`. Body: `{"code", "telegram_id"}` |
| `POST` | `/api/bot/event` | Приём статуса (`IDLE`/`BUSY`/`ERROR`/`STARTING`) и строки лога от бота | Требует заголовок `X-KAW-Internal-Token`. Body: `{"status"?, "message"?}` |
| `GET` | `/api/bot/presets` | Возвращает список всех пресетов мастеринга и текущие разрешённые `allowed_presets` для Telegram-бота | Применяется на лету без перезапуска бота |
| `POST` | `/api/bot/presets` | Сохраняет список пресетов мастеринга, доступных в inline-меню `🎚 Мастеринг ▸` (`kaw_config.json → modules.telegram_bot.allowed_presets`) | Body: `{"allowed_presets": [...]}` |

### 1.7. VST3-плагины (`plugin_manager.py`)

| Метод | Путь | Описание | Параметры / Body |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/plugins/vst3` | Сканирование локальной `./plugins/vst3/` и системной `C:\Program Files\Common Files\VST3`, статус модуля и каталог бесплатных Open-Source VST3 | — |
| `POST` | `/api/plugins/vst3/module` | Включить/выключить модуль VST3-плагинов (показывает/скрывает `PANEL 07` в Студии) | Body: `{"enabled": true\|false}` |
| `POST` | `/api/plugins/vst3/toggle` | Включить/отключить отдельный обнаруженный VST3-плагин | Body: `{"plugin_id": "...", "enabled": true\|false}` |
| `GET` | `/api/plugins/vst3/params` | Изолированная инспекция параметров VST3 через `engines/master_pedalboard_v1` (`pedalboard.load_plugin`) с кэшированием в памяти | Query: `path` (абсолютный путь к `.vst3`) |
| `POST` | `/api/plugins/vst3/editor` | Открывает нативное GUI-окно VST3-плагина (`plugin.show_editor()`, автопозиционирование на основном мониторе `(140, 90)`) в изолированном подпроцессе `master_pedalboard_v1`; после закрытия возвращает обновлённые `raw_state_b64` и `params` | **Local-Only (`403` для LAN)**. Body: `{"path": "...", "params"?: {...}, "raw_state_b64"?: "..."}` |
| `POST` | `/api/plugins/vst3/editor/close` | Корректно закрывает открытое нативное окно VST3-плагина с сохранением `raw_state` | **Local-Only (`403` для LAN)** |
| `POST` | `/api/plugins/vst3/install` | Установка бесплатного Open-Source VST3-пакета из каталога в `./plugins/vst3/` | Body: `{"catalog_id": "dragonfly_reverb"\|"airwindows_consolidated"\|"dpf_plugins"}` |
| `DELETE` | `/api/plugins/vst3/{plugin_id}` | Удаление локального VST3-плагина из `./plugins/vst3/` | Системные плагины не удаляются |

### 1.8. Система контекстной помощи

| Метод | Путь | Описание | Параметры / Body |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/docs/guide` | Возвращает структурированные секции `docs/USER_GUIDE.md` и текущие настройки `modules.help_system` | Используется `PANEL HELP` и hover-балунами |
| `POST` | `/api/help/config` | Сохраняет настройки системы помощи в `kaw_config.json` (`modules.help_system`) | Body: `{"enabled": true\|false, "tooltip_delay_ms": 0\|500\|700\|1200}` |

### 1.9. Нативная Desktop-оболочка и системный трей (`kaw_desktop.py`)

| Метод | Путь | Описание | Параметры / Body |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/desktop/config` | Текущие настройки нативной оболочки и системного трея (`desktop`) | Возвращает `{"tray_enabled": bool, "minimize_to_tray_on_close": bool}` |
| `POST` | `/api/desktop/config` | Сохраняет настройки трея в `kaw_config.json` (изменения подхватываются `kaw_desktop.py` на лету без перезапуска) | Body: `{"tray_enabled": bool, "minimize_to_tray_on_close": bool}` |
| `GET` | `/api/ui/config` | Текущие настройки интерфейса (`ui.language`: `"ru"` \| `"ua"` \| `"en"`) | Используется модулем `static/js/i18n.js` |
| `POST` | `/api/ui/config` | Сохраняет язык интерфейса в `kaw_config.json` (`ui.language`) | Body: `{"language": "ru"\|"ua"\|"en"}` |

---

## 2. WebSocket API (`/ws/events`)

Клиент подключается к `ws://<host>:8765/ws/events`. Поддерживается текстовый heartbeat `"ping"` → `{"event":"pong","payload":{}}`.

Формат всех сообщений сервера: `{"event": "<name>", "payload": { ... }}`.

| Событие (`event`) | Когда отправляется | Основные поля `payload` |
| :--- | :--- | :--- |
| `jobs_snapshot` | Сразу при подключении клиента (State Sync) | `jobs: [...]`, `control: {controller_id, label}`, `bot: {...}` |
| `job_progress` | Постановка в очередь, старт, обновление прогресса из `stdout` воркера | `job_id`, `sha256`, `task_type`, `engine_id`, `status`, `progress`, `stage` |
| `job_done` | Завершение `xray` / `stems` / `midi` | `job_id`, `sha256`, `task_type`, `duration_ms`, `summary` |
| `master_done` | Завершение `w_master.py` и регистрация рендера | `job_id`, `parent_sha256`, `render_sha256`, `display_name`, `summary`, `duration_ms` |
| `job_error` | Ошибка или отмена (`cancelled`) воркера | `job_id`, `sha256`, `status`, `error` |
| `asset_imported` / `asset_updated` / `asset_deleted` | Изменения в таблице `assets` | `sha256`, (`display_name`) |
| `engine_status` / `engine_log` / `engine_toggled` | Установка, удаление или переключение движка | `engine_id`, `status` / `line` / `enabled` |
| `theme_updated` | Сохранение темы | `filename` |
| `config_updated` | Сохранение `kaw_config.json` | `modules` |
| `control_changed` | Смена владельца Control Lease | `controller_id`, `label` |
| `bot_status` | Изменение состояния Telegram-бота (старт, стоп, `IDLE`/`BUSY`/`ERROR`) | Полный объект `bot_manager.get_status()` |
| `bot_log` | Новая строка в терминале логов Telegram-бота | `line` |

---

## 3. CLI-контракт изолированных воркеров (`workers/*.py`)

Все воркеры вызываются `WorkerManager` из своего изолированного окружения `engines/<engine_id>/Scripts/python.exe` с переменными `PYTHONUTF8=1` и `PYTHONIOENCODING=utf-8`.

Общая сигнатура вызова:
```bash
python workers/<script>.py --input <audio_path> --output-dir <dir> --params <params.json>
```

Протокол прогресса в `stdout` (построчный JSON):
```json
{"progress": 52, "stage": "Computing 4x True Peak (ISP)..."}
```

| Воркер | Движок (`engine_id`) | Очередь | Артефакты в `--output-dir` | Ключевые параметры `--params` |
| :--- | :--- | :--- | :--- | :--- |
| `w_xray.py` | `xray_librosa_010` | CPU (2) | `spectrogram.png`, `waveform_peaks.bin`, `xray_metrics.json`, `result.json` | `{"version": "1"}` (опционально) |
| `w_master.py` | `master_pedalboard_v1` | CPU (2) | `master_out.wav`, `result.json` | `trim`, `eq`, `ms`, `multiband`, `glue`, `reference`, `vst3_inserts` (Stage 6.5), `limiter`, `bit_depth` (`16`/`24`), `loop_start`, `loop_end`, `region_mode` (`"slice"`\|`"apply_in_place"`), `crossfade_ms` |
| `w_stems.py` | `stems_demucs_v4`, `stems_roformer_gpu` | **GPU (1)** | `<stem>.wav` (`drums`, `bass`, `vocals`, `other` или `vocals`, `instrumental`), `result.json` | `engine_id`, `model`, `segment` (default `7`), `shifts` (default `1`), `device` (`"auto"`\|`"cpu"`) |
| `w_midi.py` | `midi_basic_pitch` | CPU (2) | `notes.mid`, `notes.json`, `result.json` | `stem_engine`, `stem_name`, `onset_threshold` (`0.5`), `frame_threshold` (`0.3`), `minimum_note_length_ms` (`58.0`) |

---

## 4. Схемы конфигурационных файлов

### `kaw_config.json`
Управляется модулем `config_manager.py` (автоматически создаётся и дополняется недостающими ключами при запуске):
```json
{
  "paths": {
    "import_dir": "./media_pool",
    "export_dir": "./renders",
    "backup_dir": "./backups"
  },
  "network": {
    "lan_enabled": false,
    "pin": "000000"
  },
  "desktop": {
    "tray_enabled": false,
    "minimize_to_tray_on_close": true
  },
  "ui": {
    "language": "ru"
  },
  "modules": {
    "telegram_bot": {
      "enabled": false,
      "owner_telegram_id": "",
      "allowed_presets": ["streaming_14", "club_95", "ai_deharsh", "wall_of_sound", "more_air", "deep_bass"]
    },
    "vst3_plugins": {
      "enabled": true
    },
    "help_system": {
      "enabled": true,
      "tooltip_delay_ms": 700
    }
  }
}
```

### `engines_manifest.json`
Декларативный манифест для `EngineManager` (`uv venv --python <python>` + `uv pip install <extra_args> <packages>`):
```json
{
  "<engine_id>": {
    "category": "xray | master | stems | midi",
    "version": "строка версии",
    "hardware": "CPU | CUDA",
    "python": "3.12 | 3.11",
    "packages": ["pkg1", "pkg2"],
    "extra_args": ["--extra-index-url", "https://download.pytorch.org/whl/cu121"]
  }
}
```
Актуальные движки в манифесте: `xray_librosa_010` (Py 3.12), `master_pedalboard_v1` (Py 3.12), `stems_demucs_v4` (Py 3.11, CUDA 12.1), `stems_roformer_gpu` (Py 3.11, CUDA 12.1), `midi_basic_pitch` (Py 3.11), `bot_telegram` (Py 3.12, `aiogram>=3.10,<4.0`, `httpx>=0.27`).
