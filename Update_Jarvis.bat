@echo off
setlocal
cd /d "%~dp0"
set "TARGET=C:\AA_Trading\Trading_jarvis"
"%TARGET%\.venv\Scripts\python.exe" update_jarvis.py "%TARGET%"
if errorlevel 1 echo Update failed. Check the error above before restarting.
pause
