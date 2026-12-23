@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "from pathlib import Path;Path('SHUTDOWN').unlink(missing_ok=True)"
start "" ".venv\Scripts\pythonw.exe" supervise.py --open
