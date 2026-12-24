$ErrorActionPreference = "Stop"
$project = Split-Path -Path $PSScriptRoot -Parent
$desktop = [Environment]::GetFolderPath('Desktop')
$link = Join-Path $desktop 'Folio Audiobook Studio.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$shortcut.TargetPath = Join-Path $project '.venv\Scripts\pythonw.exe'
$shortcut.Arguments = '"' + (Join-Path $project 'folio.py') + '"'
$shortcut.WorkingDirectory = $project
$shortcut.IconLocation = (Join-Path $project 'ui\dist\folio.ico') + ',0'
$shortcut.Description = "Open Folio Audiobook Studio"
$shortcut.Save()
Write-Host "Desktop shortcut ready at $link"
