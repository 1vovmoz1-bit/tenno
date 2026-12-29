@echo off
setlocal EnableExtensions
cd /d "%~dp0.." || exit /b 1
rem No installs, packaging or live app data. For CI, pass --no-pause.
set "PY=python"
python -c "import sys; sys.exit(not (sys.version_info >= (3,11) and sys.maxsize > 2**32))" >nul 2>&1
if not errorlevel 1 goto :check
set "PY=py -3"
py -3 -c "import sys; sys.exit(not (sys.version_info >= (3,11) and sys.maxsize > 2**32))" >nul 2>&1
if errorlevel 1 goto :no_python

:check
%PY% scripts\check_source.py
set "RESULT=%ERRORLEVEL%"
goto :finish
:no_python
echo Missing Python 3.11+ x64. Install Python 3.12 x64 and its launcher.
set "RESULT=2"
:finish
if not "%RESULT%"=="0" echo CHECK FAILED.
if /i not "%~1"=="--no-pause" pause
exit /b %RESULT%
