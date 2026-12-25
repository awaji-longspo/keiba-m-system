$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$outDir = Join-Path $repoRoot "frontend\out_gh"
if (-not (Test-Path $outDir)) {
    throw "Build output directory not found: $outDir"
}

$remoteUrl = (git remote get-url origin).Trim()
$wtDir = Join-Path $env:TEMP "keiba_gh_pages_push"

if (Test-Path $wtDir) {
    Remove-Item -Path $wtDir -Recurse -Force
}

Write-Host "[DEPLOY] Cloning gh-pages branch to $wtDir ..."
git clone --depth 1 --branch gh-pages $remoteUrl $wtDir

# .git 以外をクリアして最新ビルド結果をコピー
Get-ChildItem -Path $wtDir -Force | Where-Object { $_.Name -ne ".git" } | Remove-Item -Recurse -Force
Copy-Item -Path (Join-Path $outDir "*") -Destination $wtDir -Recurse -Force
New-Item -ItemType File -Path (Join-Path $wtDir ".nojekyll") -Force | Out-Null

Push-Location $wtDir
try {
    git add -A
    $changes = git status --porcelain
    if (-not $changes) {
        Write-Host "[DEPLOY] No changes to commit."
        exit 0
    }
    $msg = "Auto deploy $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    git commit -m $msg
    git push origin gh-pages
    Write-Host "[DEPLOY] Successfully pushed to gh-pages."
} finally {
    Pop-Location
    if (Test-Path $wtDir) {
        Remove-Item -Path $wtDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
