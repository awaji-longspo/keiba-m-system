param([switch]$SkipPedigree)
Set-Location "C:\Users\awaji\keiba-m-system"

Write-Host "[1/4] DuckDBロック解除のためローカルサーバーを一時停止..."
Get-Process python*, node* -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 500

Write-Host "[2/4] DB更新 & JSON出力 & GitHub Pages反映..."
$flag = if ($SkipPedigree) { "1" } else { "0" }
$env:GIT_REDIRECT_STDERR = "2>&1"
py -3.14 -u -X utf8 backend\scheduled_sync_job.py
if ($LASTEXITCODE -ne 0) {
    Write-Error "同期ジョブでエラーが発生しました (exit=$LASTEXITCODE)"
    exit $LASTEXITCODE
}

Write-Host "[3/4] ローカルサーバー (Port 8000 / 3000) を再起動..."
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd C:\Users\awaji\keiba-m-system\backend; `$env:PYTHONPATH='src'; py -3.14 -X utf8 -m uvicorn api.main:app --host 0.0.0.0 --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd C:\Users\awaji\keiba-m-system\frontend; npm run dev -- -p 3000"
Write-Host "[4/4] すべて正常完了しました！"

