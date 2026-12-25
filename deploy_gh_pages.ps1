[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
cd C:\Users\awaji\keiba-m-system

Write-Host "1) フロントエンドをクリーンビルド..." -ForegroundColor Cyan
if (Test-Path "frontend\out") { Remove-Item "frontend\out" -Recurse -Force }
Push-Location frontend
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm run build failed" }
Pop-Location

Write-Host "2) gh-pages ワークツリーを同期（古い _next を完全削除）..." -ForegroundColor Cyan
$wt = Join-Path (Get-Location) ".gh-pages-sync"
if (Test-Path $wt) {
    git worktree remove --force $wt 2>$null | Out-Null
    Remove-Item -Recurse -Force $wt -ErrorAction SilentlyContinue
}
git fetch origin gh-pages
git worktree add -f $wt origin/gh-pages

# 古いJSチャンクを確実に一掃してから上書きコピー
if (Test-Path (Join-Path $wt "_next")) {
    Remove-Item -Recurse -Force (Join-Path $wt "_next")
}
Copy-Item -Path "frontend\out\*" -Destination $wt -Recurse -Force
Copy-Item -Path "frontend\public\data\karte\*.json" -Destination (Join-Path $wt "data\karte") -Force
Copy-Item -Path "frontend\public\data\karte_races.json" -Destination (Join-Path $wt "data\karte_races.json") -Force

Push-Location $wt
git add -A
git commit -m "deploy(karte): clean rebuild and sync gh-pages ($(Get-Date -Format 'yyyy-MM-dd HH:mm'))"
git push origin HEAD:gh-pages
Pop-Location
git worktree remove --force $wt 2>$null | Out-Null
Write-Host "[OK] クリーンデプロイ完了！" -ForegroundColor Green
