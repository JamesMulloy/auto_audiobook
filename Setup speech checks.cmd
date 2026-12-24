@echo off
setlocal
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\AutoAudiobook\bin;%PATH%"
if not exist ".venv\Scripts\python.exe" (
 echo Run setup.cmd first.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" tools\setup_voices.py --audit
if errorlevel 1 (
 echo Please review the setup message above.
) else (
 echo Restart Folio to enable English speech checks.
)
pause
