$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$publicDataDir = Join-Path $repoRoot "frontend\public\data"
if (-not (Test-Path $publicDataDir)) {
    throw "Public data directory not found: $publicDataDir"
}

# [GUARD] 空ファイル（2バイトの [] など）で本番を潰すのを防止
$krPath = Join-Path $publicDataDir "karte_races.json"
if ((Test-Path $krPath) -and ((Get-Item $krPath).Length -lt 50)) {
    throw "[ABORT] karte_races.json が小さすぎます ($( (Get-Item $krPath).Length ) bytes)。空上書きを防止するためデプロイを中止しました。"
}
$rPath = Join-Path $publicDataDir "races.json"
if ((Test-Path $rPath) -and ((Get-Item $rPath).Length -lt 50)) {
    throw "[ABORT] races.json が小さすぎます ($( (Get-Item $rPath).Length ) bytes)。空上書きを防止するためデプロイを中止しました。"
}

$remoteUrl = (git remote get-url origin).Trim()
$wtDir = Join-Path $env:TEMP "keiba_gh_pages_push"
if (Test-Path $wtDir) { Remove-Item -Path $wtDir -Recurse -Force }

Write-Host "[DEPLOY] Cloning gh-pages branch to $wtDir ..."
git clone --depth 1 --branch gh-pages $remoteUrl $wtDir

# [SAFE] 既存ファイル（UI・アワジの部屋・218重賞JSON）を絶対に削除せず data/ のみ上書きマージ
$dstData = Join-Path $wtDir "data"
New-Item -ItemType Directory -Path $dstData -Force | Out-Null
Copy-Item -Path (Join-Path $publicDataDir "*") -Destination $dstData -Recurse -Force
New-Item -ItemType File -Path (Join-Path $wtDir ".nojekyll") -Force | Out-Null

Push-Location $wtDir
try {
    git add data/ .nojekyll
    $changes = git status --porcelain
    if (-not $changes) {
        Write-Host "[DEPLOY] No changes to commit."
        exit 0
    }
    $msg = "Auto deploy data $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    git commit -m $msg
    git push origin gh-pages
    Write-Host "[DEPLOY] Successfully pushed data to gh-pages."
} finally {
    Pop-Location
    if (Test-Path $wtDir) {
        Remove-Item -Path $wtDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
