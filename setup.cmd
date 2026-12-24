@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\bootstrap.ps1" %*
if errorlevel 1 goto failed
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\shortcut.ps1"
call "%~dp0Folio.cmd"
exit /b
:failed
echo Setup could not finish. Please read the message above.
pause
exit /b 1
