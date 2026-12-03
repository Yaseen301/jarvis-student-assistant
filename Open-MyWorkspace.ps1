$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\Environment.ps1')
$python = Join-Path $jarvisRuntime 'venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Run Setup-Jarvis.ps1 first.' }
$window = Join-Path $PSScriptRoot 'wake\open_student.py'
Start-Process -FilePath $python -ArgumentList ('"' + $window + '"') -WorkingDirectory (Join-Path $jarvisRuntime 'workspace') -WindowStyle Hidden
