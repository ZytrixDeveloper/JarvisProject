@echo off
rem Opens the window for publishing a new Jarvis version.
cd /d "%~dp0app"
if not exist ".venv\Scripts\pythonw.exe" (
  echo The Python environment app\.venv is missing.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" tools\publish.py %*
