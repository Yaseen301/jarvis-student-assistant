$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $out = New-Item -Type Directory -Force -Path '.runtime\release'
    $zip = Join-Path $out 'app.zip'
    $exe = Join-Path $out 'JarvisSetup.exe'
    # Package tracked application files only. No local settings, data, or caches.
    git archive --format=zip -o $zip HEAD -- assets scripts student wake LICENSE INSTALL.md requirements.txt OpenJarvis.toml '*.ps1' ':!installer'
    if ($LASTEXITCODE) { throw 'Could not package Jarvis.' }
    $compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    Add-Type -AssemblyName System.Drawing
    $icon = Join-Path $out "Jarvis.ico"
    $image = [Drawing.Bitmap]::new(64,64)
    $g = [Drawing.Graphics]::FromImage($image)
    $g.SmoothingMode = "AntiAlias"
    $g.FillEllipse([Drawing.Brushes]::Black,1,1,62,62)
    $g.DrawEllipse([Drawing.Pens]::Silver,4,4,56,56)
    $font = [Drawing.Font]::new("Segoe UI",28,[Drawing.FontStyle]::Bold)
    $g.DrawString("J",$font,[Drawing.Brushes]::White,18,6)
    $stream = [IO.File]::Create($icon)
    try { [Drawing.Icon]::FromHandle($image.GetHicon()).Save($stream) }
    finally { $stream.Dispose(); $g.Dispose(); $font.Dispose(); $image.Dispose() }
    & $compiler "/win32icon:$icon" /nologo /target:winexe /platform:x64 /optimize+ /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll "/resource:$zip,app.zip" "/out:$exe" installer\Setup.cs
    if ($LASTEXITCODE) { throw 'Setup compilation failed.' }
    Copy-Item -LiteralPath $zip -Destination (Join-Path $out 'JarvisUpdate.zip') -Force
    Get-FileHash -Algorithm SHA256 $exe
} finally {
    Pop-Location
}
