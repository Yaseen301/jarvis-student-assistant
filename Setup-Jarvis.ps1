param(
    [string]$PythonExe,
    [string]$OllamaPath,
    [switch]$SkipStudyModel,
    [switch]$StartOnSignIn
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scripts\Environment.ps1')

if ($PythonExe) {
    $pythonArgs = @()
} elseif (Get-Command py.exe -ErrorAction SilentlyContinue) {
    $PythonExe = 'py.exe'
    $pythonArgs = @('-3.12')
} else {
    $PythonExe = 'python.exe'
    $pythonArgs = @()
}
& $PythonExe @pythonArgs -c "import sys, tkinter; sys.exit(0 if sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32 else 1)"
if ($LASTEXITCODE) { throw 'Install 64-bit Python 3.12 with Tkinter, or use -PythonExe.' }
Get-Command git.exe -ErrorAction Stop | Out-Null

$ollama = Find-JarvisOllama $OllamaPath
if (-not $ollama -and -not $SkipStudyModel) {
    throw 'Install Ollama or give its location with -OllamaPath. Use -SkipStudyModel for a voice-only setup.'
}
if ($ollama) {
    Set-Content -LiteralPath (Join-Path $jarvisRuntime 'ollama-path.txt') -Value $ollama -Encoding UTF8
}
$venv = Join-Path $jarvisRuntime 'venv'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    & $PythonExe @pythonArgs -m venv $venv
    if ($LASTEXITCODE) { throw 'Could not create the Python environment.' }
}
Write-Host "Preparing study and audio packages..."
& $python -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE) { throw 'Could not install Python dependencies.' }
Write-Host "Preparing voice models..."
& $python (Join-Path $PSScriptRoot 'scripts\fetch_models.py')
if ($LASTEXITCODE) { throw 'Could not prepare the voice models.' }

if (-not $SkipStudyModel) {
    $portProbe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $portProbe.Start()
    $port = $portProbe.LocalEndpoint.Port
    $portProbe.Stop()
    $env:OLLAMA_HOST = "127.0.0.1:$port"
    $serve = @{
        FilePath = $ollama
        ArgumentList = 'serve'
        WindowStyle = 'Hidden'
        PassThru = $true
        RedirectStandardOutput = (Join-Path $jarvisRuntime 'ollama-setup.log')
        RedirectStandardError = (Join-Path $jarvisRuntime 'ollama-setup-error.log')
    }
    $server = Start-Process @serve
    try {
        $endpoint = "http://127.0.0.1:$port/api/version"
        $ready = $false
        $deadline = (Get-Date).AddSeconds(45)
        while (-not $ready -and (Get-Date) -lt $deadline) {
            if ($server.HasExited) { throw 'Ollama exited during setup. Check .runtime\ollama-setup-error.log.' }
            try {
                $response = Invoke-RestMethod $endpoint -TimeoutSec 2
                $ready = [bool]$response.version
            } catch {
                Start-Sleep -Milliseconds 400
            }
        }
        if (-not $ready) { throw 'Ollama did not start in time.' }
        Write-Host "Downloading the AI study model..."
        & $ollama pull 'qwen3.5:2b'
        if ($LASTEXITCODE) { throw 'Could not download the study model.' }
    } finally {
        if (-not $server.HasExited) { $server.Kill() }
    }
}

if ($StartOnSignIn) { & (Join-Path $PSScriptRoot 'Set-JarvisStartup.ps1') }
Write-Host 'Setup complete. Run Start-Jarvis.ps1, then say Hey Jarvis.'
