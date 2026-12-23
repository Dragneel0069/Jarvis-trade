@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "from pathlib import Path;Path('STOP').unlink(missing_ok=True)"
