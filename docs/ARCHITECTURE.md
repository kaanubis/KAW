# Архитектура KaAnubis Audio Workbench (KAW)

Документ описывает системную архитектуру, модель хранения данных, управление изолированными воркерами, жизненный цикл процессов и модель сетевой безопасности KAW.

---

## 1. Общая архитектура: «Хаб + Изолированные воркеры (`uv`)»

KAW разделяет лёгкое веб-ядро и тяжёлые аудио/ML-вычисления на независимые процессы с отдельными виртуальными окружениями Python (управляемыми через `uv`). Это устраняет конфликты зависимостей (например, Python 3.12 для FastAPI/Pedalboard и Python 3.11 + CUDA 12.1 для Demucs/BS-Roformer/Basic Pitch) и гарантирует полное освобождение RAM/VRAM после завершения каждого воркера.

```mermaid
flowchart LR
    UI["Desktop UI / Mobile Companion<br/>(Web Audio API + Canvas)"] <-->|REST + HTTP Range + WS /ws/events| CORE["KAW Core (env_core, Py 3.12)<br/>FastAPI + Uvicorn :8765"]
    CORE <--> DB[("SQLite WAL<br/>catalog.db")]
    CORE <--> FS["CAS Storage<br/>media_pool/ · renders/ · .cache/"]
    CORE --> EM["EngineManager (uv)"]
    CORE --> WM["WorkerManager<br/>CPU Sem(2) · GPU Sem(1)<br/>In-Flight Dedup"]
    EM -.->|uv venv / uv pip install| ENVS["engines/*"]
    WM -->|subprocess stdout JSON| W1["w_xray.py<br/>(xray_librosa_010)"]
    WM -->|subprocess stdout JSON| W2["w_master.py<br/>(master_pedalboard_v1)"]
    WM -->|subprocess stdout JSON| W3["w_stems.py<br/>(stems_demucs_v4 / roformer)"]
    WM -->|subprocess stdout JSON| W4["w_midi.py<br/>(midi_basic_pitch)"]
```

### Ключевые принципы
- **Единый писатель в БД:** только `app.py` (ядро FastAPI) пишет в `catalog.db`, что исключает блокировки SQLite.
- **Изоляция сбоев и VRAM:** каждый воркер запускается как отдельный дочерний процесс (`asyncio.create_subprocess_exec` с флагом `CREATE_NO_WINDOW`). После завершения процесса ОС мгновенно возвращает всю выделенную RAM и VRAM (критично для RTX 3050 Ti 4 ГБ).
- **Zero-copy стриминг аудио:** `GET /api/audio/{sha256}` поддерживает `HTTP 206 Partial Content` (`Accept-Ranges: bytes`), обеспечивая мгновенную перемотку длинных lossless WAV-файлов.

---

## 2. Content-Addressable Storage (`SHA-256`) и дерево версий

Все аудио-ассеты индексируются по криптографическому хэшу содержимого **`SHA-256`**:

1. **Импорт (`POST /api/assets/import`):** файл потоково читается чанками по 1 МБ во временный файл `.cache/_upload_*` с одновременным расчётом `SHA-256`. Если запись с таким хэшем уже есть в `assets`, временный файл удаляется и возвращается существующий ассет (`deduplicated: true`). Новые оригиналы перемещаются в `media_pool/<sha256><ext>`.
2. **Неразрушающее версионирование (`parent_sha256`):** при мастеринге (`w_master.py`) результат (`master_out.wav`) хэшируется, сохраняется в `renders/<sha256[:16]>.wav` и регистрируется в таблице `assets` со ссылкой `parent_sha256` на исходник и полным JSON-рецептом DSP в `recipe_json`.
3. **Полная родословная (Lineage):** функция `database.get_asset_lineage(sha256)` восстанавливает всю цепочку предков от корневого оригинала до текущего рендера (используется в генераторе отчётов `.md`/`.json`/`.html`).
4. **Кэш артефактов (`.cache/`):** результаты анализа и декомпозиции складываются в `.cache/<sha256>/<task_type>_<engine_id>[_<stem_name>]/` и привязываются в таблице `analyses` по уникальному ключу `(asset_sha256, task_type, engine_id, params_hash)`.

---

## 3. Схема базы данных SQLite WAL (`catalog.db`)

Подключения открываются через `aiosqlite` с прагмами:
`journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`, `foreign_keys=ON`.

Горячий бэкап (`POST /api/system/backup`) выполняется атомарно через `sqlite3.Connection.backup()` в `backups/catalog_backup_YYYYMMDD_HHMMSS.db` — безопасно при активной записи в WAL.

### Таблицы

| Таблица | Назначение | Ключевые колонки |
| :--- | :--- | :--- |
| **`assets`** | Каталог аудиофайлов и дерево версий | `sha256` (PK), `parent_sha256` (FK → `assets.sha256`, `ON DELETE SET NULL`), `project_group`, `display_name`, `file_path`, `duration_sec`, `sample_rate`, `channels`, `metadata_json`, `recipe_json`, `lyrics_text`, `created_at` |
| **`analyses`** | Кэш результатов воркеров (`xray`, `stems`, `midi`) | `id` (PK), `asset_sha256` (FK, `ON DELETE CASCADE`), `task_type`, `engine_id`, `params_hash`, `artifact_path`, `summary_json`, `created_at`. `UNIQUE(asset_sha256, task_type, engine_id, params_hash)` |
| **`engines`** | Реестр движков и тумблеры активности | `engine_id` (PK), `category`, `version`, `venv_path`, `status` (`MISSING`/`INSTALLING`/`READY`/`ERROR`), `hardware` (`CPU`/`CUDA`), `enabled` (`0`/`1`) |
| **`worker_runs`** | Телеметрия производительности воркеров | `id` (PK), `engine_id`, `task_type`, `asset_sha256`, `duration_ms`, `status` (`done`/`error`), `created_at` |
| **`beat_grids`** | Сохранённые сетки бита и маркеры секций | `asset_sha256` (PK, FK `ON DELETE CASCADE`), `bpm`, `offset_sec`, `multiplier`, `beats_json`, `markers_json`, `updated_at` |

Индексы: `idx_assets_parent`, `idx_assets_group`, `idx_analyses_lookup`.

---

## 4. Очереди `WorkerManager` и In-Flight Deduplication

Класс `WorkerManager` (`worker_manager.py`) управляет конкурентным выполнением воркеров:

- **Две независимые очереди (семафоры):**
  - `cpu_sem = asyncio.Semaphore(2)` — до 2 параллельных CPU-задач (`w_xray.py`, `w_master.py`, `w_midi.py`).
  - `gpu_sem = asyncio.Semaphore(1)` — строго 1 GPU-задача одновременно (`w_stems.py`), предотвращая CUDA OOM на видеокартах с 4 ГБ VRAM.
- **In-Flight Deduplication:** для аналитических задач (`xray`, `stems`, `midi`) строится ключ `(sha256, task_type, engine_id, params_hash)` (`params_hash` — первые 16 символов `SHA-256` от отсортированного JSON параметров). Если идентичная задача уже имеет статус `queued` или `running`, новый процесс не запускается — возвращается существующий `job_id` с флагом `already_running: true`.
- **State Sync (синхронизация состояния):** при подключении любого клиента к `/ws/events` сервер немедленно отправляет событие `jobs_snapshot` со списком всех активных задач и текущим владельцем `Control Lease`. Также доступен REST-эндпоинт `GET /api/jobs/active`.
- **Отмена задач (`POST /api/jobs/{job_id}/cancel`):** на Windows используется `taskkill /F /T /PID <pid>` для гарантированного завершения дерева дочерних процессов (например, `python` → `demucs`).
- **Авто-X-Ray после мастеринга:** после успешного завершения `w_master.py` ядро автоматически ставит в очередь `run_xray(render_sha)`, чтобы для новой версии сразу появились точные LUFS, True Peak и Split-спектрограмма.

---

## 5. Жизненный цикл процессов (Attach / Restart / Shutdown)

```mermaid
sequenceDiagram
    participant BAT as start_kaw.bat
    participant CORE as KAW Core (:8765)
    participant UI as Browser / Edge --app

    BAT->>CORE: GET /api/system/health (timeout 1s)
    alt Core уже запущен (HTTP 200)
        BAT->>UI: Attach: открыть http://127.0.0.1:8765
    else Core не запущен
        BAT->>BAT: Прочитать network.lan_enabled из kaw_config.json
        BAT->>CORE: start /min uvicorn app:app --host <127.0.0.1|0.0.0.0> --port 8765
        BAT->>UI: Открыть msedge --app=http://127.0.0.1:8765
    end
    Note over UI,CORE: Каждому запуску присваивается уникальный SERVER_BOOT_ID
```

- **Attach-режим:** повторный запуск `start_kaw.bat` не создаёт дубликат сервера, а открывает новое окно UI к уже работающему процессу.
- **Мягкий перезапуск (`POST /api/system/restart`):** сервер спавнит безконсольный helper-процесс (`pythonw.exe` с флагом `CREATE_NO_WINDOW` без `DETACHED_PROCESS`), который ждёт 0.9 сек, запускает новый экземпляр `uvicorn` с актуальным `bind_host` из `kaw_config.json`, а старый процесс завершается через `os._exit(0)`. Фронтенд опрашивает `/api/system/health`, ждёт смены `boot_id` и перезагружает страницу с обходом кэша.
- **Остановка (`POST /api/system/shutdown`):** возвращает `{"status": "shutting_down"}`, после паузы 0.35 сек завершает процесс (`os._exit(0)`).

---

## 6. Модель безопасности LAN и совместного доступа

По умолчанию сервер слушает только `127.0.0.1:8765`. При включении `network.lan_enabled: true` (и перезапуске сервера) биндинг переключается на `0.0.0.0:8765`, а HTTP middleware `security_and_cache_middleware` в `app.py` активирует 4 уровня защиты для всех удалённых (не-`127.0.0.1` / `::1`) клиентов:

1. **6-значный PIN + `HttpOnly` Cookie:**
   - Запросы без валидной cookie `kaw_lan_auth` перенаправляются на `/lan-auth` (для страниц, `302`) или получают `401 Unauthorized` (для `/api/*`).
   - После ввода PIN на `POST /api/auth/pin` выставляется cookie `kaw_lan_auth` (`httponly=True`, `samesite="lax"`, `max_age=7 дней`), содержащая 32-символьный хэш `SHA-256("kaw-lan-v1:" + pin)`.
   - При смене PIN (`POST /api/network/regenerate-pin`) все ранее выданные удалённые сессии мгновенно аннулируются.
   - `GET /api/network/info` скрывает поле `pin` (`null`) для удалённых IP — PIN виден только на локальном ПК.
2. **Local-Only Guard (`403 Forbidden`):**
   - Удалённым IP безусловно запрещён доступ к эндпоинтам управления хост-системой и ботом:
     - `/api/system/open-external`
     - `/api/system/reveal-in-explorer`
     - `/api/system/shutdown`
     - `/api/system/restart`
     - `/api/network/regenerate-pin`
     - `/api/bot/token`, `/api/bot/start`, `/api/bot/stop`, `/api/bot/pair-code`
     - `/api/plugins/vst3/editor`, `/api/plugins/vst3/editor/close` (открытие и закрытие нативного GUI-окна VST3 на локальном ПК)
   - Внутренние вызовы от процесса Telegram-бота (`/api/bot/verify-pair`, `/api/bot/event`) дополнительно проверяют эфемерный заголовок `X-KAW-Internal-Token`, генерируемый `BotManager` при запуске ядра.
   - Дополнительно `open-external` и `reveal-in-explorer` проверяют, что путь находится внутри разрешённых директорий KAW (`BASE_DIR`, `export_dir`, `import_dir`, `backup_dir`).
3. **Защита занятых файлов (`409 Conflict`):**
   - `DELETE /api/assets/{sha256}` проверяет `worker_manager.is_asset_busy(sha256)`. Если на файле работает любой воркер (`queued` или `running`), удаление блокируется с кодом `409 Conflict`.
4. **Control Lease (Monitor / Active Controller):**
   - Сервер хранит глобальный `CONTROL_LEASE = {"controller_id", "label"}`.
   - Удалённые сессии открываются в режиме наблюдателя (**Monitor Read-Only**) с баннером и кнопкой **`[ ВЗЯТЬ УПРАВЛЕНИЕ ]`** (`POST /api/control/claim`), которая рассылает событие `control_changed` всем клиентам по WebSocket.
