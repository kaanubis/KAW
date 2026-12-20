# Third-Party Open-Source Licenses & Attributions

**KaAnubis Audio Workbench (KAW)** (`0.1.0-beta`) — собственный исходный код проекта распространяется под лицензией **MIT License** (см. [LICENSE](LICENSE), автор: KaAnubis `<kaanubis@gmail.com>`).

KAW использует перечисленные ниже сторонние библиотеки с открытым исходным кодом, консольные утилиты и опциональные плагины. Каждый компонент остаётся под своей оригинальной лицензией.

---

## 1. Ядро Python, веб-сервер и нативная оболочка (`env_core`)

| Компонент | Лицензия (SPDX) | Назначение | Источник |
| :--- | :--- | :--- | :--- |
| **Python 3.12 (`python-build-standalone`)** | `PSF-2.0` | Изолированная среда выполнения Python | https://www.python.org/ |
| **uv** (Astral) | `MIT` / `Apache-2.0` | Менеджер виртуальных окружений `env_core` и `engines/*` | https://github.com/astral-sh/uv |
| **FastAPI** | `MIT` | Локальный REST / WebSocket API-хаб | https://github.com/fastapi/fastapi |
| **Uvicorn** | `BSD-3-Clause` | ASGI-сервер | https://github.com/encode/uvicorn |
| **Starlette** | `BSD-3-Clause` | Базовый ASGI-фреймворк (зависимость FastAPI) | https://github.com/encode/starlette |
| **Pydantic** | `MIT` | Валидация схем запросов (`BaseModel`) | https://github.com/pydantic/pydantic |
| **aiosqlite** | `MIT` | Асинхронный драйвер SQLite WAL (`catalog.db`) | https://github.com/omnilib/aiosqlite |
| **Mutagen** | `GPL-2.0-or-later` | Чтение и запись аудио-метаданных / обложек (ID3, FLAC, MP4) | https://github.com/quodlibet/mutagen |
| **python-multipart** | `Apache-2.0` | Потоковый парсинг `multipart/form-data` загрузок | https://github.com/Kludex/python-multipart |
| **pywebview** | `BSD-3-Clause` | Нативное окно Windows WebView2 (`kaw_desktop.py`) | https://github.com/r0x0r/pywebview |
| **pythonnet** | `MIT` | .NET-мост для WebView2 под Windows (зависимость `pywebview`) | https://github.com/pythonnet/pythonnet |
| **pystray** | `LGPL-3.0-or-later` | Иконка и меню системного трея Windows | https://github.com/moses-palmer/pystray |
| **Pillow** | `MIT-CMU` | Генерация иконки трея и обработка изображений | https://github.com/python-pillow/Pillow |

---

## 2. Анализ, DSP и мастеринг (изолированные `uv`-окружения и CLI)

| Компонент | Лицензия (SPDX) | Способ запуска | Назначение | Источник |
| :--- | :--- | :--- | :--- | :--- |
| **FFmpeg / FFprobe** *(BtbN Static LGPL)* | `LGPL-2.1-or-later` *(при использовании системной сборки — зависит от её конфигурации, напр. `GPL-3.0`)* | Внешний CLI-процесс (`./bin/ffmpeg.exe` или `PATH`) | Декодирование и экспорт WAV/FLAC/MP3 320k с вшивкой тегов | https://ffmpeg.org/ · https://github.com/BtbN/FFmpeg-Builds |
| **Spotify Pedalboard** | `GPL-3.0-only` | Изолированный воркер `w_master.py` (`engines/master_pedalboard_v1`) | 7-ступенчатый мастеринг-рэк и хостинг VST3 | https://github.com/spotify/pedalboard |
| **Librosa** | `ISC` | Изолированный воркер `w_xray.py` (`engines/xray_librosa_010`) | Спектральный анализ, оценка BPM, Beat Grid и тональности | https://github.com/librosa/librosa |
| **SciPy / NumPy** | `BSD-3-Clause` | Изолированные воркеры `w_xray.py`, `w_master.py` | DSP-фильтры, Linkwitz-Riley кроссоверы, True Peak 4x | https://scipy.org/ · https://numpy.org/ |
| **SoundFile (`libsndfile`)** | `BSD-3-Clause` / `LGPL-2.1-or-later` | Изолированные воркеры | Чтение/запись 16/24-bit WAV и FLAC | https://github.com/bastibe/python-soundfile |
| **pyloudnorm** | `MIT` | Изолированные воркеры `w_xray.py`, `w_master.py` | Измерение громкости ITU-R BS.1770-4 (LUFS) | https://github.com/csteinmetz1/pyloudnorm |
| **Matplotlib** | `PSF-based` (Matplotlib License) | Изолированный воркер `w_xray.py` | Рендер логарифмической мел-спектрограммы (`spectrogram.png`) | https://matplotlib.org/ |

---

## 3. Опциональные AI-движки и интеграции (устанавливаются по запросу)

| Компонент | Лицензия (SPDX) | Окружение | Назначение | Источник |
| :--- | :--- | :--- | :--- | :--- |
| **Demucs v4** (Meta Research) | `MIT` | `engines/stems_demucs_v4` | 4-дорожечное разделение стемов (CUDA/CPU) | https://github.com/facebookresearch/demucs |
| **audio-separator / BS-Roformer** | `MIT` | `engines/stems_roformer_gpu` | Разделение вокала и инструментала | https://github.com/nomadkaraoke/python-audio-separator |
| **ONNX Runtime GPU** | `MIT` | `engines/stems_roformer_gpu` | GPU-инференс ONNX-моделей | https://github.com/microsoft/onnxruntime |
| **PyTorch / Torchaudio** | `BSD-3-Clause` | `engines/stems_*` | CUDA-вычисления нейросетей | https://pytorch.org/ |
| **Basic Pitch** (Spotify) | `Apache-2.0` | `engines/midi_basic_pitch` | Полифоническая транскрипция Audio-to-MIDI | https://github.com/spotify/basic-pitch |
| **pretty_midi** | `MIT` | `engines/midi_basic_pitch` | Формирование и обработка `.mid`-файлов | https://github.com/craffel/pretty-midi |
| **aiogram 3** | `MIT` | `engines/bot_telegram` | Асинхронный Telegram Bot API клиент | https://github.com/aiogram/aiogram |
| **httpx** | `BSD-3-Clause` | `engines/bot_telegram` | HTTP-клиент для связи бота с локальным API KAW | https://github.com/encode/httpx |

---

## 4. Бесплатные Open-Source VST3-плагины (предустановленные и из каталога)

Плагины загружаются динамически по выбору пользователя из `./plugins/vst3/` (или системной директории `C:\Program Files\Common Files\VST3`):

| Плагин | Автор | Лицензия (SPDX) | Примечание | Источник |
| :--- | :--- | :--- | :--- | :--- |
| **Dragonfly Reverb 3.2.10** | Michael Willis | `GPL-3.0-or-later` | Hall, Room, Plate, Early Reflections (`./plugins/vst3/`) | https://github.com/michaelwillis/dragonfly-reverb |
| **Airwindows Consolidated** | Chris Johnson / BaconPaul | `MIT` | 300+ открытых студийных DSP-алгоритмов (`./plugins/vst3/`) | https://github.com/baconpaul/airwin2rack |
| **DISTRHO DPF Plugins v1.7** *(каталог)* | DISTRHO | `ISC` / `GPL-2.0-or-later` | Опциональный пакет (3BandEQ, MVerb и др.) через каталог в Настройках | https://github.com/DISTRHO/DPF-Plugins |

---

## 5. Политика совместимости и дистрибуции (Copyleft / GPL / LGPL)

1. **Собственный код KAW (`MIT`):** весь оригинальный код KAW (ядро FastAPI, менеджеры, веб-интерфейс, скрипты запуска и обёртки воркеров) лицензирован под **MIT License**, совместимой как с пермиссивными (`MIT`, `BSD`, `Apache-2.0`, `ISC`), так и с copyleft-лицензиями (`LGPL`, `GPL`).
2. **Прямые зависимости ядра с copyleft:**
   - `mutagen` (`GPL-2.0-or-later`) напрямую импортируется в `core/app.py` для чтения тегов и обложек.
   - `pystray` (`LGPL-3.0-or-later`) используется в `core/kaw_desktop.py` для иконки системного трея.
   - При распространении исходного кода KAW без сторонних бинарников действуют условия MIT; при распространении **собранных дистрибутивов (Portable ZIP)**, содержащих `mutagen`, необходимо соблюдать условия `GPL-2.0-or-later` в отношении соответствующего бандла (сохранение текстов лицензий и доступность исходного кода).
3. **Изолированные процессы и динамические плагины:**
   - `FFmpeg` / `FFprobe` вызываются как внешние CLI-процессы. Установщик `install_kaw.ps1` скачивает официальную сборку **BtbN Static LGPL** (`win64-lgpl`, `LGPL-2.1-or-later`). Если пользователь использует собственную системную сборку FFmpeg из `PATH`, к ней применяется лицензия конкретной установленной сборки (часто `GPL-3.0`).
   - Движок мастеринга `w_master.py` (использующий `Spotify Pedalboard`, `GPL-3.0`) запускается в отдельном изолированном `uv`-окружении как независимый подпроцесс ОС.
   - VST3-плагины (включая `Dragonfly Reverb`, `GPL-3.0`) загружаются динамически по запросу пользователя.
4. **Сохранение уведомлений:** полные тексты лицензий всех установленных Python-пакетов сохраняются в `*.dist-info/licenses/` внутри `env_core` и `engines/*`.
