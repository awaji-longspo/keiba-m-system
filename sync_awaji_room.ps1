param(
    [string]$Repo = "C:\Users\awaji\keiba-m-system"
)
$ErrorActionPreference = "Stop"
$fe = Join-Path $Repo "frontend"
$pubKarte = Join-Path $fe "public\data\karte"
$outKarte = Join-Path $fe "out\data\karte"
if (Test-Path $pubKarte) {
    New-Item -ItemType Directory -Path $outKarte -Force | Out-Null
    Copy-Item -Path (Join-Path $pubKarte "*") -Destination $outKarte -Recurse -Force
}
Push-Location $fe
npm run build
Pop-Location