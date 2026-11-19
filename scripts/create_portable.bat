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

REM 1) Create a self-contained venv INSIDE the portable folder and install deps.
set "VENV=%DEST%\venv"
if exist "%VENV%" rmdir /s /q "%VENV%"
python -m venv "%VENV%"
call "%VENV%\Scripts\activate.bat"
pip install --quiet --upgrade pip
pip install --quiet -r "%PSScriptRoot%\requirements.txt"

REM 2) Copy the app + config + assets into the destination folder.
xcopy /E /I /Y "%PSScriptRoot%\src"  "%DEST%\src"
xcopy /E /I /Y "%PSScriptRoot%\config" "%DEST%\config"
xcopy /E /I /Y "%PSScriptRoot%\assets" "%DEST%\assets"
xcopy /E /I /Y "%PSScriptRoot%\data"  "%DEST%\data"   2>nul
xcopy /E /I /Y "%PSScriptRoot%\logs"  "%DEST%\logs"   2>nul

REM 3) Add a launcher that runs entirely from the portable folder (%~dp0).
(
echo @echo off
echo set "DATA_DIR=%%~dp0data"
echo set "XINOBIE_ASSETS=%%~dp0assets"
echo "%%~dp0venv\Scripts\python.exe" "%%~dp0src\main.py"
) > "%DEST%\xinoobie_kiosk.bat"

echo.
echo [create_portable] Done.
echo [create_portable] Portable folder: %DEST%
echo [create_portable] Run: %DEST%\xinoobie_kiosk.bat
echo.
endlocal
