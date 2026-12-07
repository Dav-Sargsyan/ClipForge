# Makes a release of the committed program:
#   dist\app.zip              the code only: what the program downloads to update itself
#   dist\ClipForge-Setup.exe  the installer (ClipForge.exe with app.zip inside)
# and with -Publish puts them on GitHub as release v<version.txt> (needs gh, logged in).
#   powershell -ExecutionPolicy Bypass -File launcher\release.ps1 [-Publish] [-Notes "что нового"]
# Before: raise version.txt, rebuild ClipForge.exe if launcher\ClipForge.cs changed (build.ps1), commit, push.
param([switch]$Publish, [string]$Notes = "")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$ver = (Get-Content (Join-Path $root "version.txt") -Raw).Trim()
if (git status --porcelain --untracked-files=no) { throw "Есть незакоммиченные изменения: релиз собирается из коммита" }
$dist = Join-Path $root "dist"
if (Test-Path $dist) { Remove-Item $dist -Recurse -Force }
New-Item -ItemType Directory $dist | Out-Null
$zip = Join-Path $dist "app.zip"
git archive --format=zip -o $zip HEAD
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
$setup = Join-Path $dist "ClipForge-Setup.exe"
& (Join-Path $PSScriptRoot "build.ps1") -Payload $zip -Out $setup | Out-Null
Get-ChildItem $dist | ForEach-Object { "{0,-22} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB) }
if ($Publish) {
    if (-not $Notes) { $Notes = "ClipForge $ver" }
    gh release create "v$ver" $zip $setup --title "ClipForge $ver" --notes $Notes
    if ($LASTEXITCODE -ne 0) { throw "gh release failed" }
}
