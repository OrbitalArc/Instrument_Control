@echo off
setlocal

cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" instrument_gui.py
) else (
    py instrument_gui.py
)

if errorlevel 1 (
    echo.
    echo The application exited with an error.
    pause
)

endlocal
