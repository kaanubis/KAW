@echo off
chcp 65001 >nul
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

cd /d "%~dp0"
if exist "%~dp0bin" set "PATH=%~dp0bin;%PATH%"
if exist "%~dp0python\python.exe" (
    if exist "%~dp0core\relocate_portable.py" "%~dp0python\python.exe" "%~dp0core\relocate_portable.py" >nul 2>&1
)

set "PY_EXE=%~dp0env_core\Scripts\python.exe"
if not exist "%PY_EXE%" (
    echo [KAW BOT] ERROR: env_core not found. Run install_kaw.bat first.
    pause
    exit /b 1
)

for /f "usebackq delims=" %%H in (`"%PY_EXE%" -c "import json, pathlib; p=pathlib.Path('kaw_config.json'); d=json.loads(p.read_text('utf-8-sig')) if p.exists() else {}; print('0.0.0.0' if d.get('network',{}).get('lan_enabled') else '127.0.0.1')"`) do set "BIND_HOST=%%H"
if not defined BIND_HOST set "BIND_HOST=127.0.0.1"

for /f "usebackq delims=" %%P in (`"%PY_EXE%" -c "import json, pathlib; p=pathlib.Path('kaw_config.json'); d=json.loads(p.read_text('utf-8-sig')) if p.exists() else {}; v=int(d.get('network',{}).get('port', 8765)); print(v if 1024<=v<=65535 else 8765)"`) do set "KAW_PORT=%%P"
if not defined KAW_PORT set "KAW_PORT=8765"

echo [KAW BOT] Starting Headless KAW Core + Telegram Bot (port %KAW_PORT%)...
"%PY_EXE%" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:%KAW_PORT%/api/system/health', timeout=1)" >nul 2>&1
if %ERRORLEVEL%==0 (
    echo [KAW BOT] Core already running on port %KAW_PORT%. Starting Bot via API...
    goto START_BOT
)

start "KAW_Headless_Core" /min "%PY_EXE%" -m uvicorn app:app --app-dir "%~dp0core" --host %BIND_HOST% --port %KAW_PORT% --log-level warning
ping -n 4 127.0.0.1 >nul

:START_BOT
"%PY_EXE%" -c "import urllib.request; req=urllib.request.Request('http://127.0.0.1:%KAW_PORT%/api/bot/start', method='POST'); print(urllib.request.urlopen(req, timeout=10).read().decode('utf-8'))"
echo [KAW BOT] Headless Core + Telegram Bot are running in background on port %KAW_PORT%.
echo [KAW BOT] Launch KAW_Studio.vbs anytime to attach the desktop UI.
timeout /t 4 >nul
endlocal
