param(
    [Parameter(Mandatory = $true)]
    [string]$AppId
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$managerType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and
        $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*'
}

function Wait-WinRt($operation, [type]$resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}

$manager = Wait-WinRt ($managerType::RequestAsync()) $managerType
$deadline = [Diagnostics.Stopwatch]::StartNew()
do {
    $session = $manager.GetSessions() | Where-Object {
        $_.SourceAppUserModelId -in @($AppId, 'Spotify.exe')
    } | Select-Object -First 1
    if ($session) {
        $playback = $session.GetPlaybackInfo()
        if ($playback.PlaybackStatus -eq 'Playing') {
            'already-playing'
            return
        }
        if ($playback.Controls.IsPlayEnabled) {
            if (Wait-WinRt ($session.TryPlayAsync()) ([bool])) {
                $confirmation = [Diagnostics.Stopwatch]::StartNew()
                do {
                    if ($session.GetPlaybackInfo().PlaybackStatus -eq 'Playing') {
                        'resumed'
                        return
                    }
                    Start-Sleep -Milliseconds 90
                } while ($confirmation.ElapsedMilliseconds -lt 1200)
            }
            break
        }
    }
    Start-Sleep -Milliseconds 150
} while ($deadline.ElapsedMilliseconds -lt 2600)
