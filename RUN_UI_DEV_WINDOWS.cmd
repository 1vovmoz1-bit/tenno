@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title TENNO TRADE - Source UI
rem Default: cached production renderer. Pass --dev for Vite hot reload.
set "PY_EXE=python"
set "PY_ARG="
python -c "import sys; sys.exit(not (sys.version_info >= (3,11) and sys.maxsize > 2**32))" >nul 2>&1
if not errorlevel 1 goto :check_node
py -3 -c "import sys; sys.exit(not (sys.version_info >= (3,11) and sys.maxsize > 2**32))" >nul 2>&1
if errorlevel 1 (echo Python 3.11+ x64 required. & goto :error)
set "PY_EXE=py"
set "PY_ARG=-3"
:check_node
set "TENNO_PYTHON=%PY_EXE%"
node -e "const [a,b]=process.versions.node.split('.').map(Number); process.exit(a > 22 || (a===22 && b>=12) ? 0 : 1)" >nul 2>&1
if errorlevel 1 (echo Node.js 22.12+ required. & goto :error)
"%PY_EXE%" %PY_ARG% -c "import cryptography, PIL, websocket, psutil, pytesseract, winotify" >nul 2>&1
if errorlevel 1 (
  echo Python runtime packages missing. Installing once...
  "%PY_EXE%" %PY_ARG% -m pip install -r requirements.txt
  if errorlevel 1 goto :error
)
if not defined LOCALAPPDATA set "LOCALAPPDATA=%TEMP%"
if not defined ELECTRON_CACHE set "ELECTRON_CACHE=%LOCALAPPDATA%\TennoTrade\build_cache\electron"
if not defined npm_config_cache set "npm_config_cache=%LOCALAPPDATA%\TennoTrade\build_cache\npm"
cd /d "%~dp0electron_ui"
if not exist "node_modules\electron\dist\electron.exe" goto :deps
if not exist "node_modules\vite\bin\vite.js" goto :deps
if not exist "node_modules\svelte" goto :deps
rem Reuse installed runtime dependencies when they match this checkout.
call npm ls --depth=0 --offline >nul 2>&1
if errorlevel 1 goto :deps
goto :ready
:deps
echo Installing development dependencies once...
rem npm ci requires a complete, synchronized package-lock.json.
rem npm install repairs stale dependency trees copied from older checkouts.
call npm install --no-audit --no-fund --prefer-offline
if errorlevel 1 goto :error
:ready
if not exist "node_modules\electron\dist\electron.exe" (echo Electron runtime missing. Run npm ci in electron_ui and retry. & goto :error)
rem Optional legacy WebView2 login host: python build_native_webview2.py (run separately).
if /i "%~1"=="--dev" goto :dev
if not "%~1"=="" (echo Usage: RUN_UI_DEV_WINDOWS.cmd [--dev] & goto :error)
set "TENNO_VITE_DEV_SERVER="
node scripts\source-launcher.cjs --build-only
if errorlevel 1 goto :error
echo Starting production source app.
"node_modules\electron\dist\electron.exe" .
if errorlevel 1 goto :error
exit /b 0
:dev
echo Starting source app with Vite hot reload.
node scripts\dev-launcher.cjs
if errorlevel 1 goto :error
exit /b 0
:error
echo Could not start source UI.
pause
exit /b 1
