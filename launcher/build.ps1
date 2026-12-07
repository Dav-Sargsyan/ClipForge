# Builds ClipForge.exe (in the program folder) from launcher\ClipForge.cs with the C# compiler of Windows.
#   powershell -ExecutionPolicy Bypass -File launcher\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
$ico = Join-Path $root "assets\clipforge.ico"
$out = Join-Path $root "ClipForge.exe"
& $csc /nologo /target:winexe /codepage:65001 /optimize+ /platform:anycpu `
    "/win32icon:$ico" "/out:$out" /r:System.Windows.Forms.dll `
    (Join-Path $PSScriptRoot "ClipForge.cs")
if ($LASTEXITCODE -ne 0) { throw "csc failed" }
Write-Output $out
