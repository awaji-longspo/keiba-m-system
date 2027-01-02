$ErrorActionPreference = "Stop"

$root = "C:\Users\awaji\keiba-m-system"
$backendDir = Join-Path $root "backend"
$py64 = "C:\Users\awaji\AppData\Local\Programs\Python\Python314\python.exe"

# 1) すでに 8000 番が Listen 中なら二重起動しない
$existing = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    exit 0
}

# 2) 環境変数とログ先を設定
$env:PYTHONPATH = "$backendDir;$backendDir\src"
$outLog = Join-Path $env:TEMP "uvicorn_8000_out.log"
$errLog = Join-Path $env:TEMP "uvicorn_8000_err.log"

# 3) --reload なしで非表示起動（ゾンビ子プロセス抑制）
$appArgs = @(
    "-X", "utf8",
    "-m", "uvicorn", "src.api.main:app",
    "--host", "127.0.0.1",
    "--port", "8000"
)

Start-Process -FilePath $py64 `
    -ArgumentList $appArgs `
    -WorkingDirectory $backendDir `
    -RedirectStandardOutput $outLog `
    -RedirectStandardError $errLog `
    -WindowStyle Hidden | Out-Null