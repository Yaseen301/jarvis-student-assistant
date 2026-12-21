$jarvisRoot = Split-Path -Parent $PSScriptRoot
$jarvisRuntime = Join-Path $jarvisRoot '.runtime'
foreach ($name in @('tmp', 'workspace', 'downloads', 'rain', 'cache', 'openjarvis', 'models\voice', 'models\ollama')) {
    New-Item -ItemType Directory -Path (Join-Path $jarvisRuntime $name) -Force | Out-Null
}
$env:TEMP = Join-Path $jarvisRuntime 'tmp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $jarvisRuntime 'cache\pip'
$env:XDG_CACHE_HOME = Join-Path $jarvisRuntime 'cache'
$env:HF_HOME = Join-Path $jarvisRuntime 'cache\huggingface'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$env:OPENJARVIS_HOME = Join-Path $jarvisRuntime 'openjarvis'
$env:OPENJARVIS_CONFIG = Join-Path $jarvisRoot 'OpenJarvis.toml'
$env:OLLAMA_MODELS = Join-Path $jarvisRuntime 'models\ollama'
$env:OLLAMA_NO_CLOUD = '1'
$env:PYTHONUTF8 = '1'
$profileFile = Join-Path $jarvisRuntime 'display-name.txt'
if (Test-Path -LiteralPath $profileFile -PathType Leaf) {
    $env:JARVIS_DISPLAY_NAME = ([string](Get-Content -LiteralPath $profileFile -Raw -Encoding UTF8)).Trim()
}

function Find-JarvisOllama {
    param([string]$RequestedPath)

    if ($RequestedPath) {
        $resolved = (Resolve-Path -LiteralPath $RequestedPath -ErrorAction Stop).Path
        if (-not (Test-Path -LiteralPath $resolved -PathType Leaf)) { throw 'Give the path to ollama.exe.' }
        return $resolved
    }
    $saved = Join-Path $jarvisRuntime 'ollama-path.txt'
    if (Test-Path -LiteralPath $saved -PathType Leaf) {
        $candidate = (Get-Content -LiteralPath $saved -Raw).Trim()
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
    $command = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $installed = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path -LiteralPath $installed -PathType Leaf) { return $installed }
}
