# Builds ClipForge.exe from launcher\ClipForge.cs with the C# compiler of Windows.
#   powershell -ExecutionPolicy Bypass -File launcher\build.ps1
#       the launcher, in the program folder
#   powershell -ExecutionPolicy Bypass -File launcher\build.ps1 -Payload dist\app.zip -Out dist\ClipForge-Setup.exe
#       the installer: the same exe with the program (app.zip) inside
param([string]$Payload = "", [string]$Out = "")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe" }
$ico = Join-Path $root "assets\clipforge.ico"
$png = Join-Path $root "assets\clipforge.png"
if (-not $Out) { $Out = Join-Path $root "ClipForge.exe" }
$cscArgs = @("/nologo", "/target:winexe", "/codepage:65001", "/optimize+", "/platform:anycpu",
             "/win32icon:$ico", "/out:$Out", "/resource:$png,logo.png",
             "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.Management.dll",
             "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll")
if ($Payload) { $cscArgs += "/resource:$((Resolve-Path $Payload).Path),app.zip" }
& $csc @cscArgs (Join-Path $PSScriptRoot "ClipForge.cs")
if ($LASTEXITCODE -ne 0) { throw "csc failed" }
Write-Output $Out
