@echo off
chcp 65001 >nul
title KaAnubis Audio Workbench (KAW) 0.1.0-beta - Installer
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0core\install_kaw.ps1"
if %ERRORLEVEL% neq 0 (
    echo.
    echo [ERROR] Installation failed with code %ERRORLEVEL%.
    pause
)
