@echo off
setlocal
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\AutoAudiobook\bin;%PATH%"
if not exist ".venv\Scripts\python.exe" (
 echo Run setup.cmd first.
 pause
 exit /b 1
)
if "%~1"=="" goto both
".venv\Scripts\python.exe" tools\setup_narrators.py %*
exit /b %errorlevel%

:both
echo Installing Breeze TTS 2 and Fish Audio S2 Pro. Download size is about 13 GB.
".venv\Scripts\python.exe" tools\setup_narrators.py --breeze --fish
if errorlevel 1 (
 pause
 exit /b 1
)
echo Restart Folio and open Voice library to try the new narrators.
pause
