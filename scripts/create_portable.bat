@echo off
REM ============================================================================
REM  create_portable.bat — Build a portable (no-install) Xinoobie Photobooth
REM ============================================================================
REM  What this script does
REM  -----------------------
REM   1. Creates a throwaway virtualenv and installs requirements.txt.
REM   2. Copies the app source, config, assets, data and logs into a single
REM      folder next to this script.
REM   3. Runs the entry point so the kiosk starts from the portable folder.
REM
REM  Prerequisites
REM   - Python 3.9+ on PATH (build machine only).
REM   - Windows 10/11.
REM
REM  Usage
REM   > create_portable.bat [destination_folder]
REM
REM   With no argument the portable folder is created next to this script:
REM   XinoobiePhotobooth-portable\
REM ============================================================================

setlocal enabledelayedexpansion

set "PSScriptRoot=%~dp0"
set "PSScriptRoot=%PSScriptRoot:~0,-1%"

set "DEST=%~1"
if "%DEST%"=="" set "DEST=%PSScriptRoot%\XinoobiePhotobooth-portable"

echo.
echo [create_portable] Building portable Xinoobie Photobooth
echo [create_portable] Destination: %DEST%
echo.

if not exist "%DEST%" mkdir "%DEST%"

REM 1) Create a throwaway venv and install dependencies.
set "VENV=%TEMP%\xinoobie-portable-venv-%RANDOM%"
if exist "%VENV%" rmdir /s /q "%VENV%"
python -m venv "%VENV%"
call "%VENV%\Scripts\activate.bat"
pip install --quiet --upgrade pip
pip install --quiet -r "%PSScript_ROOT%\requirements.txt"

REM 2) Copy the app + config + assets into the destination folder.
xcopy /E /I /Y "%PSScript_ROOT%\src"  "%DEST%\src"
xcopy /E /I /Y "%PSScript_ROOT%\config" "%DEST%\config"
xcopy /E /I /Y "%PSScript_ROOT%\assets" "%DEST%\assets"
xcopy /E /I /Y "%PSScript_ROOT%\data"  "%DEST%\data"   2>nul
xcopy /E /I /Y "%PSScript_ROOT%\logs"  "%DEST%\logs"   2>nul

REM 3) Add a launcher that points the app at the portable config/data.
(
echo @echo off
echo set "XINOBIE_CONFIG=%~dp0config\config.json"
echo set "XINOBIE_DATA=%~dp0data"
echo set "XINOBIE_ASSETS=%~dp0assets"
echo "%VENV%\Scripts\python.exe" "%PSScript_ROOT%\src\main.py"
) > "%DEST%\xinoobie_kiosk.bat"

echo.
echo [create_portable] Done.
echo [create_portable] Portable folder: %DEST%
echo [create_portable] Run: %DEST%\xinoobie_kiosk.bat
echo.
endlocal
