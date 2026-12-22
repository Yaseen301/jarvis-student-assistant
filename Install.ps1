param([switch]$Wizard)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\Environment.ps1')

function Install-JarvisTool([string]$Id) {
    if (!(Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw 'Install App Installer from Microsoft Store or use the manual downloads in INSTALL.md.'
    }
    Write-Host "Installing $Id with Windows Package Manager..."
    $options = @()
    if ($Wizard) { $options = @("--silent","--disable-interactivity","--accept-source-agreements") }
    & winget.exe install --id $Id --exact --source winget @options
    if ($LASTEXITCODE) { throw "Could not install $Id. Try the download link in INSTALL.md." }
    $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' +
        [Environment]::GetEnvironmentVariable('Path','User') + ';' + $env:Path
}

function Find-JarvisPython {
    $paths = @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:ProgramFiles\Python312\python.exe")
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $found = & py.exe -3.12 -c 'import sys;print(sys.executable)'
        if ($LASTEXITCODE -eq 0) { $paths += $found }
    }
    $paths += @(Get-Command python.exe -All -ErrorAction SilentlyContinue |
        Where-Object Source -NotLike '*\Microsoft\WindowsApps\*' | Select-Object -ExpandProperty Source)
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            & $path -c 'import sys,tkinter;sys.exit(int(sys.version_info[:2] != (3,12) or sys.maxsize < 2**32))'
            if ($LASTEXITCODE -eq 0) { return $path }
        }
    }
}

function New-JarvisShortcut([string]$Name, [string]$Script) {
    $file = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) "$Name.lnk"
    $target = Join-Path $PSScriptRoot $Script
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($file)
    if ((Test-Path -LiteralPath $file) -and !$link.Arguments.Contains($target)) {
        Write-Warning "Skipped existing $file"
        return
    }
    $link.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $link.Arguments = '-NoProfile -ExecutionPolicy RemoteSigned -WindowStyle Hidden -File "' + $target + '"'
    $link.WorkingDirectory = $PSScriptRoot
    $link.Save()
}

if ([Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString() -ne 'X64' -or ![Environment]::Is64BitProcess) {
    throw 'Use 64-bit Windows on an Intel or AMD PC.'
}
Write-Host 'Jarvis Student Assistant | Windows setup' -ForegroundColor Cyan
Write-Host 'Jarvis can listen to your microphone and run desktop commands. Quit any running Jarvis first.'
Write-Host "Keep this folder after setup: $PSScriptRoot"
Write-Host 'Setup installs missing Git and Python tools, voice packages and models.'
if ($Wizard) {
    $name = ([string]$env:JARVIS_SETUP_NAME).Trim()
    if (!$name -or $name.Length -gt 12) { throw "Enter a nickname up to 12 characters." }
    $full = $env:JARVIS_SETUP_AI -eq "1"
    $startup = $env:JARVIS_SETUP_STARTUP -eq "1"
} else {
do { $name = (Read-Host 'What should Jarvis call you? Enter a first name or nickname (1-12 characters)').Trim() }
until ($name.Length -ge 1 -and $name.Length -le 12)
$full = (Read-Host 'Include Ollama and AI study answers? Larger download [Y/n]') -notmatch '^n'
$startup = (Read-Host 'Start Jarvis automatically at Windows sign-in? [y/N]') -match '^y'
if ((Read-Host 'Install and start Jarvis now? [y/N]') -notmatch '^y') { return }

}
Write-Host '[1/3] Checking tools'
if (!(Get-Command git.exe -ErrorAction SilentlyContinue)) { Install-JarvisTool 'Git.Git' }
$python = Find-JarvisPython
if (!$python) {
    Install-JarvisTool 'Python.Python.3.12'
    $python = Find-JarvisPython
}
if (!$python) { throw 'Install 64-bit Python 3.12 with Tcl/Tk, then retry.' }
if ($full -and !(Find-JarvisOllama)) { Install-JarvisTool 'Ollama.Ollama' }
Write-Host '[2/3] Installing packages and models. Leave this window open.'
& (Join-Path $PSScriptRoot 'Setup-Jarvis.ps1') -PythonExe $python -SkipStudyModel:(!$full) -StartOnSignIn:$startup
Set-Content -LiteralPath (Join-Path $jarvisRuntime 'display-name.txt') -Value $name -Encoding UTF8
New-JarvisShortcut 'Jarvis Student Assistant' 'Start-Jarvis.ps1'
New-JarvisShortcut 'Jarvis Workspace' 'Open-MyWorkspace.ps1'
Write-Host '[3/3] Starting Jarvis'
& (Join-Path $PSScriptRoot 'Start-Jarvis.ps1')
for ($n=0; $n -lt 60; $n++) {
    Start-Sleep -Seconds 1
    try { $status = Invoke-RestMethod 'http://127.0.0.1:17654/api/voice' -TimeoutSec 2 }
    catch { continue }
    if ($status.voice -like 'listening*') {
        Write-Host "Ready, $name! Say: Hey Jarvis, open my workspace." -ForegroundColor Green
        return
    }
}
Write-Warning "Check the microphone and $jarvisRuntime\handsfree.log. Try the Jarvis Workspace shortcut."
