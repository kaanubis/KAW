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

set "PYW_EXE=%~dp0env_core\Scripts\pythonw.exe"
if exist "%PYW_EXE%" (
    start "" "%PYW_EXE%" "%~dp0core\kaw_desktop.py"
    exit /b 0
)

echo [KAW] ERROR: env_core not found. Run install_kaw.bat first.
pause
exit /b 1
