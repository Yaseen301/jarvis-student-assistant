$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\Environment.ps1')
$python = Join-Path $jarvisRuntime 'venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Run Setup-Jarvis.ps1 first.' }

$env:HF_HUB_OFFLINE = '1'
$env:JARVIS_OLLAMA_EXE = Find-JarvisOllama
$listener = Join-Path $PSScriptRoot 'wake\handsfree.py'
Start-Process -FilePath $python -ArgumentList ('"' + $listener + '"') -WorkingDirectory (Join-Path $jarvisRuntime 'workspace') -WindowStyle Hidden
