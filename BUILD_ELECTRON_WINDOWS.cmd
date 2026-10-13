@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title TENNO TRADE - Windows Installer Builder
set "BUILD_MODE=%~1"
if "%BUILD_MODE%"=="" set "BUILD_MODE=installer"
if /I not "%BUILD_MODE%"=="installer" if /I not "%BUILD_MODE%"=="portable" if /I not "%BUILD_MODE%"=="dir" goto :usage

rem Prefer Python launcher over Microsoft Store alias python.exe.
set "PY_EXE="
set "PY_ARG="
where py >nul 2>&1
if errorlevel 1 goto :check_python_command
py -3.12 -c "import sys;sys.exit(0 if sys.version_info >= (3,11) and sys.maxsize > 2**32 else 1)" >nul 2>&1
if errorlevel 1 goto :try_python3_launcher
set "PY_EXE=py"
set "PY_ARG=-3.12"
goto :check_node
:try_python3_launcher
py -3 -c "import sys;sys.exit(0 if sys.version_info >= (3,11) and sys.maxsize > 2**32 else 1)" >nul 2>&1
if errorlevel 1 goto :check_python_command
set "PY_EXE=py"
set "PY_ARG=-3"
goto :check_node
:check_python_command
where python >nul 2>&1
if errorlevel 1 goto :no_python
python -c "import sys;sys.exit(0 if sys.version_info >= (3,11) and sys.maxsize > 2**32 else 1)" >nul 2>&1
if errorlevel 1 goto :no_python
set "PY_EXE=python"
:check_node
where node >nul 2>&1
if errorlevel 1 goto :no_node
node -e "process.exit(Number(process.versions.node.split('.')[0]) >= 22 ? 0 : 1)" >nul 2>&1
if errorlevel 1 goto :no_node
where npm.cmd >nul 2>&1
if errorlevel 1 goto :no_node

if /I not "%BUILD_MODE%"=="installer" goto :build
rem The installer must include Tesseract. Its language files can be downloaded
rem by the Python builder, but tesseract.exe must be installed on the BUILD PC.
if defined TENNO_TESSERACT_DIR if exist "%TENNO_TESSERACT_DIR%\tesseract.exe" goto :build
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" goto :build
if exist "%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe" goto :build
if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" (
  set "TENNO_TESSERACT_DIR=%LOCALAPPDATA%\Programs\Tesseract-OCR"
  goto :build
)
where tesseract >nul 2>&1
if errorlevel 1 goto :no_tesseract

:build
echo.
echo TENNO TRADE Windows build (%BUILD_MODE%)
echo Source: %~dp0
echo Python: %PY_EXE% %PY_ARG%
echo.
"%PY_EXE%" %PY_ARG% tenno_windows_builder.py "%BUILD_MODE%"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
  echo.
  echo BUILD FAILED. Send the latest file from build_logs to ChatGPT.
  pause
  exit /b %RESULT%
)
echo.
if /I "%BUILD_MODE%"=="installer" (
  echo INSTALLER READY in electron_ui\release\TENNO_TRADE_Setup_*.exe
  start "" explorer "%~dp0electron_ui\release"
) else if /I "%BUILD_MODE%"=="dir" (
  echo Unpacked app in electron_ui\release\win-unpacked
) else (
  echo Portable EXE in electron_ui\release
)
pause
exit /b 0

:usage
echo Usage: BUILD_ELECTRON_WINDOWS.cmd [installer ^| portable ^| dir]
pause
exit /b 2
:no_python
echo ERROR: Python 3.12 x64 not found or not working.
echo Install: winget install -e --id Python.Python.3.12
echo Reopen this CMD after installation.
pause
exit /b 2
:no_node
echo ERROR: Node.js 22+ and npm not found or not working.
echo Install: winget install -e --id OpenJS.NodeJS.LTS
echo Reopen this CMD after installation.
pause
exit /b 2
:no_tesseract
echo ERROR: Tesseract OCR is missing on the build PC.
echo Install: winget install -e --id UB-Mannheim.TesseractOCR
echo Reopen this CMD after installation.
pause
exit /b 2
