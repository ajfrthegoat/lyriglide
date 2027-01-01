@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PY_CMD="
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
        if not errorlevel 1 set "PY_CMD=python"
    )
)
if not defined PY_CMD (
    echo ERROR: Python 3.11 or newer was not found. Install 64-bit Python 3.11+ and try again.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment .venv ...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo ERROR: Could not create the virtual environment.
        exit /b 1
    )
)
set "PYTHON=.venv\Scripts\python.exe"

echo Installing dependencies and PyInstaller ...
"%PYTHON%" -m pip install --upgrade pip
if errorlevel 1 goto :fail
"%PYTHON%" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

echo Building LyricSync.exe (one-folder) ...
if exist "build" rmdir /s /q "build"
if exist "dist\LyricSync" rmdir /s /q "dist\LyricSync"
"%PYTHON%" -m PyInstaller --noconfirm --clean LyricSync.spec
if errorlevel 1 goto :fail

if not exist "dist\LyricSync\LyricSync.exe" (
    echo ERROR: dist\LyricSync\LyricSync.exe was not created.
    goto :fail
)
if not exist "dist\LyricSync\_internal\lyricsync\ui\LyricsView.qml" (
    echo ERROR: The QML lyric view was not bundled.
    goto :fail
)
if not exist "dist\LyricSync\_internal\PySide6\qml\QtQuick\Effects\qmldir" (
    echo ERROR: The QtQuick.Effects MultiEffect plugin was not bundled.
    goto :fail
)
if not exist "dist\LyricSync\_internal\PySide6\qml\QtQuick\Effects\effectsplugin.dll" (
    echo ERROR: The QtQuick.Effects native plugin was not bundled.
    goto :fail
)
dir /b "dist\LyricSync\_internal\PySide6\plugins\multimedia\*.dll" >nul 2>nul
if errorlevel 1 (
    echo ERROR: Qt multimedia plugins were not bundled.
    goto :fail
)
if not exist "dist\LyricSync\_internal\winrt\windows\media\control\_table.pywinrt" (
    echo ERROR: The pywinrt Windows media backend was not bundled.
    goto :fail
)

echo.
echo Build complete: dist\LyricSync\LyricSync.exe
echo Keep the entire dist\LyricSync folder together when copying or distributing.
exit /b 0

:fail
echo.
echo Build failed.
exit /b 1
