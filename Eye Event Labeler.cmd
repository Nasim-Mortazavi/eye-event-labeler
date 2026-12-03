@echo off
rem Start the labelling window: double-click this file.
rem
rem The settings file eyelabel.toml next to this file is opened, if there is
rem one. The first start downloads the Python packages and takes a minute.
setlocal
cd /d "%~dp0"

rem The Python environment lives on the local disk, not in a synced folder.
if not defined UV_PROJECT_ENVIRONMENT set "UV_PROJECT_ENVIRONMENT=%USERPROFILE%\.venvs\eye-event-labeler"

where uv >nul 2>nul
if errorlevel 1 (
    echo uv was not found. Install it from https://docs.astral.sh/uv/ and start again.
    pause
    exit /b 1
)

echo Starting Eye Event Labeler ...
uv sync --quiet
if errorlevel 1 (
    echo.
    echo The Python environment could not be prepared. The message above says why.
    pause
    exit /b 1
)

rem Started from this console, the program moves to a process of its own and
rem gives the console back: this window closes and no other one opens.
"%UV_PROJECT_ENVIRONMENT%\Scripts\python.exe" -m eyelabel.gui.windowed %*
if errorlevel 1 (
    echo.
    echo The program could not be started. The message above says why.
    pause
    exit /b 1
)
