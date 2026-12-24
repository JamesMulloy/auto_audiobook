@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto setup
if not exist "ui\dist\index.html" goto setup
start "" ".venv\Scripts\pythonw.exe" "%~dp0folio.py"
exit /b
:setup
call "%~dp0setup.cmd"
