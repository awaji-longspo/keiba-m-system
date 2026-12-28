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

# [AUTO-BUILD] races.json に含まれるレースIDの HTML が gh-pages に不足している場合のみ Next.js を自動ビルド
$needBuild = $false
$frontendDir = Join-Path $repoRoot "frontend"
$outDir = Join-Path $frontendDir "out"
if (-not (Test-Path (Join-Path $wtDir "races"))) {
    $needBuild = $true
} elseif (Test-Path $rPath) {
    try {
        $races = Get-Content $rPath -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($r in ($races | Select-Object -First 40)) {
            $rid = if ($r.race_id) { $r.race_id } else { $r.id }
            if ($rid -and (-not (Test-Path (Join-Path $wtDir "races\$rid\index.html")))) {
                Write-Host "[DEPLOY] Missing HTML for race $rid -> auto-rebuild enabled"
                $needBuild = $true
                break
            }
        }
    } catch {
        $needBuild = $true
    }
}

if ($needBuild) {
    Write-Host "[DEPLOY] Building static Next.js export (DEPLOY_TARGET=gh-pages)..."
    Push-Location $frontendDir
    try {
        $env:DEPLOY_TARGET = "gh-pages"
        $env:NEXT_PUBLIC_DEPLOY_TARGET = "gh-pages"
        $env:STATIC_EXPORT = "1"
        npm run build
        if ($LASTEXITCODE -ne 0) {
            throw "npm run build failed with exit code $LASTEXITCODE"
        }
    } finally {
        Pop-Location
    }
    if (Test-Path $outDir) {
        Copy-Item -Path (Join-Path $outDir "*") -Destination $wtDir -Recurse -Force
    }
}

# [SAFE] 既存ファイル（過去データ）を消さず data/ のみ上書きマージ
$dstData = Join-Path $wtDir "data"
New-Item -ItemType Directory -Path $dstData -Force | Out-Null
Copy-Item -Path (Join-Path $publicDataDir "*") -Destination $dstData -Recurse -Force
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
    if ($needBuild) { $msg += " (with static HTML rebuild)" }
    git commit -m $msg
    git push origin gh-pages
    Write-Host "[DEPLOY] Successfully pushed to gh-pages."
} finally {
    Pop-Location
    if (Test-Path $wtDir) {
        Remove-Item -Path $wtDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
