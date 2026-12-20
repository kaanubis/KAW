<#
.SYNOPSIS
  KaAnubis Audio Workbench (KAW) 0.1.0-beta — Minimal Online Installer & Deployer
  License: MIT | Author: KaAnubis <kaanubis@gmail.com>
#>

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Assert-ExitOk([string]$StepName) {
    if ($LASTEXITCODE -ne 0) {
        throw "$StepName failed with exit code $LASTEXITCODE"
    }
}

$SrcDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  KaAnubis Audio Workbench (KAW) v0.1.0-beta - Installer" -ForegroundColor Cyan
Write-Host "  Open-Source (MIT) | Author: KaAnubis <kaanubis@gmail.com>" -ForegroundColor DarkGray
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Ask target directory
$defaultTarget = $SrcDir
$targetInput = Read-Host "Install directory [Enter = current folder: $defaultTarget]"
$TargetDir = if ([string]::IsNullOrWhiteSpace($targetInput)) { $defaultTarget } else { [Environment]::ExpandEnvironmentVariables($targetInput.Trim('"')) }

if (-not (Test-Path $TargetDir)) {
    New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
}
$TargetDir = (Resolve-Path $TargetDir).Path

# Copy app files if installing into a different directory
if ($TargetDir.TrimEnd('\').ToLower() -ne $SrcDir.TrimEnd('\').ToLower()) {
    Write-Host "[1/6] Copying KAW files to $TargetDir ..." -ForegroundColor Yellow
    $items = @(
        "install_kaw.bat","start_kaw.bat","start_kaw_bot.bat","KAW_Studio.vbs",
        "LICENSE","THIRD_PARTY_LICENSES.md","README.md",".gitignore",
        "core","themes","docs"
    )
    foreach ($it in $items) {
        $sp = Join-Path $SrcDir $it
        if (Test-Path $sp) {
            Copy-Item $sp -Destination (Join-Path $TargetDir $it) -Recurse -Force
        }
    }
}

foreach ($d in @("bin","media_pool","renders","backups","plugins\vst3","logs",".cache")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $TargetDir $d) | Out-Null
}

# 2. Ask optional custom Export / Backup paths (default: portable relative paths)
Write-Host ""
$expInput = Read-Host "Export folder [Enter = relative ./renders]"
$bkpInput = Read-Host "Backup folder [Enter = relative ./backups]"
$ExportDir = if ([string]::IsNullOrWhiteSpace($expInput)) { "./renders" } else { $expInput.Trim('"') }
$BackupDir = if ([string]::IsNullOrWhiteSpace($bkpInput)) { "./backups" } else { $bkpInput.Trim('"') }

# 3. Ask which optional modules to install now
Write-Host ""
$ansXray   = Read-Host "Install X-Ray & Mastering Rack engines (recommended)? [Y/n]"
$ansBot    = Read-Host "Install Telegram Bot engine (aiogram 3)? [Y/n]"
$ansVst3   = Read-Host "Download free Open-Source VST3 pack (Dragonfly Reverb + Airwindows, ~35 MB)? [Y/n]"
$ansShort  = Read-Host "Create Desktop shortcut 'KAW Studio'? [Y/n]"

$doXray  = ($ansXray  -notmatch "^[nN]")
$doBot   = ($ansBot   -notmatch "^[nN]")
$doVst3  = ($ansVst3  -notmatch "^[nN]")
$doShort = ($ansShort -notmatch "^[nN]")

$BinDir = Join-Path $TargetDir "bin"
$env:PATH = "$BinDir;$env:PATH"
$env:PYTHONUTF8 = "1"
$env:UV_LINK_MODE = "copy"

# 4. Ensure uv.exe
$uvCmd = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uvCmd) {
    Write-Host "[2/6] Downloading uv (Astral Python manager) into ./bin/ ..." -ForegroundColor Yellow
    $uvZip = Join-Path $TargetDir ".cache\uv.zip"
    $uvTmp = Join-Path $TargetDir ".cache\uv_ext"
    Invoke-WebRequest -Uri "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip" -OutFile $uvZip -UseBasicParsing
    Expand-Archive -Path $uvZip -DestinationPath $uvTmp -Force
    Get-ChildItem $uvTmp -Recurse -Filter "uv*.exe" | Copy-Item -Destination $BinDir -Force
    Remove-Item $uvZip, $uvTmp -Recurse -Force -ErrorAction SilentlyContinue
}
$UvExe = (Get-Command uv).Source
Write-Host "[2/6] uv ready: $UvExe" -ForegroundColor Green

# 5. Ensure static ffmpeg.exe & ffprobe.exe
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host "[3/6] Downloading static LGPL FFmpeg (GitHub BtbN) into ./bin/..." -ForegroundColor Yellow
    $ffZip = Join-Path $TargetDir ".cache\ffmpeg.zip"
    $ffTmp = Join-Path $TargetDir ".cache\ffmpeg_ext"
    Invoke-WebRequest -Uri "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-lgpl.zip" -OutFile $ffZip -UseBasicParsing
    Expand-Archive -Path $ffZip -DestinationPath $ffTmp -Force
    Get-ChildItem $ffTmp -Recurse -Include "ffmpeg.exe","ffprobe.exe" | Copy-Item -Destination $BinDir -Force
    Remove-Item $ffZip, $ffTmp -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "[3/6] FFmpeg ready." -ForegroundColor Green

# 6. Create env_core (FastAPI + WebView2 Desktop + Tray)
Write-Host "[4/6] Setting up Python 3.12 & Core environment (env_core)..." -ForegroundColor Yellow
$envCore = Join-Path $TargetDir "env_core"
& $UvExe venv --clear --python 3.12 $envCore
Assert-ExitOk "uv venv env_core"
$pyCore = Join-Path $envCore "Scripts\python.exe"
& $UvExe pip install --python $pyCore fastapi "uvicorn[standard]" aiosqlite mutagen python-multipart pywebview pystray pillow
Assert-ExitOk "uv pip install env_core"

# 7. Install selected lightweight engines from core\engines_manifest.json
$manifest = Get-Content (Join-Path $TargetDir "core\engines_manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$toInstall = @()
if ($doXray) { $toInstall += @("xray_librosa_010", "master_pedalboard_v1") }
if ($doBot)  { $toInstall += @("bot_telegram") }

foreach ($eid in $toInstall) {
    $spec = $manifest.$eid
    if (-not $spec) { continue }
    Write-Host "[5/6] Installing engine: $eid ..." -ForegroundColor Yellow
    $edir = Join-Path $TargetDir "engines\$eid"
    & $UvExe venv --clear --python "$($spec.python)" $edir
    Assert-ExitOk "uv venv $eid"
    $epy = Join-Path $edir "Scripts\python.exe"
    $argsList = @("pip", "install", "--python", $epy)
    if ($spec.extra_args) { $argsList += $spec.extra_args }
    $argsList += $spec.packages
    & $UvExe @argsList
    Assert-ExitOk "uv pip install $eid"
}

# 8. Optional free Open-Source VST3 pack (pass TargetDir safely via sys.argv)
if ($doVst3) {
    Write-Host "[5/6] Downloading free VST3 pack (Dragonfly Reverb + Airwindows Consolidated)..." -ForegroundColor Yellow
    $vstCode = "import asyncio, os, sys; sys.path.insert(0, os.path.join(sys.argv[1], 'core')); import plugin_manager; asyncio.run(plugin_manager.install_catalog_vst3('dragonfly_reverb')); asyncio.run(plugin_manager.install_catalog_vst3('airwindows_consolidated')); print('  VST3 pack installed OK')"
    & $pyCore -c $vstCode $TargetDir
    Assert-ExitOk "VST3 pack download"
}

# 9. Write clean kaw_config.json WITHOUT UTF-8 BOM (safe for Python json.loads)
$pin = -join ((1..6) | ForEach-Object { Get-Random -Minimum 0 -Maximum 10 })
$cfgObj = [ordered]@{
    paths = [ordered]@{
        import_dir = "./media_pool"
        export_dir = $ExportDir
        backup_dir = $BackupDir
    }
    network = [ordered]@{
        lan_enabled = $false
        pin = $pin
    }
    modules = [ordered]@{
        telegram_bot = [ordered]@{ enabled = $false; owner_telegram_id = "" }
        vst3_plugins = [ordered]@{ enabled = $true }
        help_system  = [ordered]@{ enabled = $true; tooltip_delay_ms = 700 }
    }
    plugins = [ordered]@{ disabled_vst3 = @() }
    desktop = [ordered]@{ tray_enabled = $false; minimize_to_tray_on_close = $true }
    ui = [ordered]@{ language = "ru" }
}
$cfgPath = Join-Path $TargetDir "kaw_config.json"
if (-not (Test-Path $cfgPath)) {
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($cfgPath, ($cfgObj | ConvertTo-Json -Depth 6), $utf8NoBom)
}

# 10. Desktop Shortcut
if ($doShort) {
    Write-Host "[6/6] Creating Desktop shortcut 'KAW Studio'..." -ForegroundColor Yellow
    $wsh = New-Object -ComObject WScript.Shell
    $lnk = $wsh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "KAW Studio.lnk"))
    $lnk.TargetPath = "wscript.exe"
    $lnk.Arguments = "`"$(Join-Path $TargetDir 'KAW_Studio.vbs')`""
    $lnk.WorkingDirectory = $TargetDir
    $lnk.Description = "KaAnubis Audio Workbench (KAW) 0.1.0-beta"
    $lnk.Save()
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  KAW 0.1.0-beta installed successfully!" -ForegroundColor Green
Write-Host "  Launch: $(Join-Path $TargetDir 'KAW_Studio.vbs')" -ForegroundColor Green
Write-Host "  Optional GPU Stems & MIDI can be installed in Settings -> Engines." -ForegroundColor DarkGray
Write-Host "============================================================" -ForegroundColor Green
$launch = Read-Host "Launch KAW Studio now? [Y/n]"
if ($launch -notmatch "^[nN]") {
    Start-Process "wscript.exe" -ArgumentList "`"$(Join-Path $TargetDir 'KAW_Studio.vbs')`""
}
