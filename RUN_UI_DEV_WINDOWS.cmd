@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title TENNO TRADE V4 - live Svelte UI
where python >nul 2>&1
if errorlevel 1 (echo Python 3.11+ required. & goto :error)
where node >nul 2>&1
if errorlevel 1 (echo Node.js 22+ required. & goto :error)
python -c "import cryptography, PIL, websocket, psutil" >nul 2>&1
if errorlevel 1 (
  echo Python runtime packages missing. Installing once...
  python -m pip install -r requirements.txt
  if errorlevel 1 goto :error
)
if not defined LOCALAPPDATA set "LOCALAPPDATA=%TEMP%"
if not defined ELECTRON_CACHE set "ELECTRON_CACHE=%LOCALAPPDATA%\TennoTrade\build_cache\electron"
if not defined npm_config_cache set "npm_config_cache=%LOCALAPPDATA%\TennoTrade\build_cache\npm"
cd /d "%~dp0electron_ui"
if not exist "node_modules\electron\dist\electron.exe" goto :deps
if not exist "node_modules\vite\bin\vite.js" goto :deps
if not exist "node_modules\svelte" goto :deps
rem A previous unpacked V4 version can leave incompatible node_modules here.
call npm ls --depth=0 --offline >nul 2>&1
if errorlevel 1 goto :deps
goto :ready
:deps
echo Installing development dependencies once...
rem npm ci requires a complete, synchronized package-lock.json.
rem Older TENNO TRADE folders may contain stale lockfiles from other versions.
rem npm install repairs the lockfile and is needed only when deps are missing.
call npm install --no-audit --no-fund --prefer-offline
if errorlevel 1 goto :error
:ready
echo Live UI mode: Vite hot reload, no PyInstaller or portable packaging.
node scripts\dev-launcher.cjs
if errorlevel 1 goto :error
exit /b 0
:error
echo Could not start live UI.
pause
exit /b 1
