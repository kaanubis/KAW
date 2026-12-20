@echo off
chcp 65001 >nul
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if exist "%~dp0bin" set "PATH=%~dp0bin;%PATH%"
set "PY_EXE=%~dp0env_core\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"
"%PY_EXE%" "%~dp0core\kaw_cli.py" %*
endlocal
