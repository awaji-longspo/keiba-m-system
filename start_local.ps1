$ErrorActionPreference = "SilentlyContinue"
Set-Location "C:\Users\awaji\keiba-m-system"

Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "uvicorn|api\.main|next-server|next dev|http\.server" } | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force
}
Start-Sleep -Seconds 1

$env:PYTHONPATH = "C:\Users\awaji\keiba-m-system\backend;C:\Users\awaji\keiba-m-system\backend\src"
Start-Process -FilePath "py" -ArgumentList "-3.14", "-m", "uvicorn", "src.api.main:app", "--host", "127.0.0.1", "--port", "8000" -WorkingDirectory "C:\Users\awaji\keiba-m-system\backend" -WindowStyle Hidden
Start-Process -FilePath "py" -ArgumentList "-3.14", "-m", "http.server", "3000", "--bind", "127.0.0.1" -WorkingDirectory "C:\Users\awaji\keiba-m-system\frontend\out" -WindowStyle Hidden
Start-Sleep -Seconds 2
Write-Host "[OK] Backend (8000) & Frontend 静的配信 (http://127.0.0.1:3000) を起動しました。"
