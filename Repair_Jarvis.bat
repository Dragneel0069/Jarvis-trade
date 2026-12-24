@echo off
setlocal
cd /d "%~dp0"
set "TARGET=C:\AA_Trading\Trading_jarvis"
if not exist "%TARGET%\.venv\Scripts\python.exe" (
 echo Missing Python environment in %TARGET%. Check your installed Jarvis folder.
 pause
 exit /b 1
)
echo Target: %TARGET%
echo This will stop Jarvis including position management, update and restart with STOP active.
echo Do not continue while you need Jarvis to manage positions.
choice /C YN /M "Continue with repair"
if errorlevel 2 exit /b 1
"%TARGET%\.venv\Scripts\python.exe" -u update_jarvis.py "%TARGET%" --repair
if errorlevel 1 echo Repair not verified. Read the error above. Do not enable trading.
pause
