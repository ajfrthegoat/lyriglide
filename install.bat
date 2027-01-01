@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "ROOT=%~dp0"
set "VENV=%ROOT%.venv"
set "PYTHON=%VENV%\Scripts\python.exe"
set "PYTHONW=%VENV%\Scripts\pythonw.exe"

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
    echo ERROR: Python 3.11 or newer was not found.
    echo Install 64-bit Python 3.11+ from https://www.python.org/downloads/ and enable "Add python.exe to PATH".
    exit /b 1
)

if not exist "%PYTHON%" (
    echo Creating virtual environment in "%VENV%" ...
    %PY_CMD% -m venv "%VENV%"
    if errorlevel 1 (
        echo ERROR: Could not create the virtual environment.
        exit /b 1
    )
)

echo Installing Python dependencies ...
"%PYTHON%" -m pip install --disable-pip-version-check --upgrade pip
if errorlevel 1 goto :fail
"%PYTHON%" -m pip install --disable-pip-version-check -r "%ROOT%requirements.txt"
if errorlevel 1 goto :fail

echo Checking Windows media support ^(pywinrt^) ...
"%PYTHON%" -c "import winrt.windows.media.control" >nul 2>nul
if errorlevel 1 (
    echo ERROR: pywinrt Windows media packages could not be imported.
    echo Make sure you are using 64-bit Python 3.11 or newer on Windows 10/11 and try again.
    goto :fail
)

if not exist "%PYTHONW%" (
    echo ERROR: pythonw.exe was not found in the virtual environment.
    goto :fail
)

echo Creating desktop shortcut ...
set "LYRIGLIDE_ROOT=%ROOT%"
set "LYRIGLIDE_PYTHONW=%PYTHONW%"
set "LYRIGLIDE_ICON=%ROOT%lyriglide\ui\lyriglide.ico"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $desktop = [Environment]::GetFolderPath('Desktop'); $sc = $ws.CreateShortcut((Join-Path $desktop 'Lyriglide.lnk')); $sc.TargetPath = $env:LYRIGLIDE_PYTHONW; $sc.Arguments = '-m lyriglide gui'; $sc.WorkingDirectory = $env:LYRIGLIDE_ROOT; $sc.IconLocation = $env:LYRIGLIDE_ICON; $sc.Description = 'Lyriglide - synced lyrics for the current song'; $sc.Save()"
if errorlevel 1 goto :fail

echo.
echo Lyriglide is installed.
echo A "Lyriglide" shortcut was created on your Desktop. It opens the live
echo lyric window with no console window.
echo.
echo To start it from a terminal:
echo   "%PYTHON%" -m lyriglide gui
echo To try the self-contained demo:
echo   "%PYTHON%" -m lyriglide --demo
exit /b 0

:fail
echo.
echo Installation failed.
exit /b 1
