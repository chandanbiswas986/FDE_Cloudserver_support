@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" stop_launcher.py
) else (
  python stop_launcher.py
)
endlocal
