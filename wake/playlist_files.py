"""Open a Windows file picker for media that stays on the workspace drive."""

from base64 import b64encode
import json
import os
from pathlib import Path
import subprocess


AUDIO_EXTENSIONS = frozenset({".aac", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"})
VIDEO_TYPES = {".mp4": "video/mp4", ".webm": "video/webm"}
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_TYPES.keys()


def pick_media_files(drive_root):
    extensions = ";".join("*" + suffix for suffix in sorted(MEDIA_EXTENSIONS))
    script = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Windows.Forms
$owner = [System.Windows.Forms.Form]::new()
$owner.Text = 'Jarvis media picker'
$owner.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen
$owner.Width = 320
$owner.Height = 120
$owner.TopMost = $true
$owner.Show()
$owner.Activate()
$dialog = [System.Windows.Forms.OpenFileDialog]::new()
try {
    $dialog.Title = 'Add audio or video to My Workspace'
    $dialog.InitialDirectory = $env:JARVIS_MEDIA_ROOT
    $dialog.Filter = 'Audio and video|' + $env:JARVIS_MEDIA_FILTER
    $dialog.Multiselect = $true
    $dialog.RestoreDirectory = $true
    $dialog.CheckFileExists = $true
    if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
        ConvertTo-Json -InputObject @($dialog.FileNames) -Compress
    } else {
        '[]'
    }
} finally {
    $dialog.Dispose()
    $owner.Dispose()
}
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Sta", "-EncodedCommand",
             b64encode(script.encode("utf-16-le")).decode("ascii")],
            env={**os.environ, "JARVIS_MEDIA_ROOT": str(drive_root), "JARVIS_MEDIA_FILTER": extensions},
            capture_output=True, encoding="utf-8", check=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Could not open the Windows file picker. Try Add media again.") from exc
