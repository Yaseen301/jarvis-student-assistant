param([switch]$Disable)

$ErrorActionPreference = 'Stop'
$startup = [Environment]::GetFolderPath('Startup')
$shortcut = Join-Path $startup 'Jarvis Student Assistant.lnk'
if ($Disable) {
    if (Test-Path -LiteralPath $shortcut) { Remove-Item -LiteralPath $shortcut }
    Write-Host 'Jarvis startup disabled.'
    return
}
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot '.runtime\venv\Scripts\pythonw.exe') -PathType Leaf)) {
    throw 'Run Setup-Jarvis.ps1 first.'
}

$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($shortcut)
$link.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$launcher = Join-Path $PSScriptRoot 'Start-Jarvis.ps1'
$link.Arguments = '-NoProfile -ExecutionPolicy RemoteSigned -WindowStyle Hidden -File "' + $launcher + '"'
$link.WorkingDirectory = $PSScriptRoot
$link.Description = 'Start the Jarvis voice assistant without opening My Workspace.'
$link.Save()
Write-Host 'Jarvis will start in the background when you sign in.'
