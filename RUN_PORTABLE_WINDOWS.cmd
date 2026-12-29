@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "EXE=%~dp0electron_ui\release\TENNO_TRADE_PORTABLE.exe"
if not exist "%EXE%" goto :no_exe
start "" "%EXE%"
if errorlevel 1 goto :launch_error
exit /b 0
:no_exe
echo Portable EXE has not been built in this source folder.
echo Run BUILD_ELECTRON_WINDOWS.cmd portable first (requires Windows, Python and Node.js).
echo To launch source with live UI instead, use RUN_UI_DEV_WINDOWS.cmd.
pause
exit /b 2
:launch_error
echo Failed to start the portable EXE.
pause
exit /b 1
