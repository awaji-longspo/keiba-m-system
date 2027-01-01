param(
    [string]$TargetDate = (Get-Date -Format "yyyy-MM-dd"),
    [ValidateSet("all", "register", "settle")]
    [string]$Mode = "all",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$py = "C:\Users\awaji\AppData\Local\Programs\Python\Python314\python.exe"
$backendDir = "C:\Users\awaji\keiba-m-system\backend"
$registerPy = Join-Path $backendDir "register_shadow_axis_o3_20_mix3.py"
$settlePy   = Join-Path $backendDir "settle_shadow_axis_o3_20_mix3.py"

$logDir = Join-Path $backendDir "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$logFile = Join-Path $logDir ("shadow_axis_o3_20_mix3_{0}.log" -f (Get-Date -Format "yyyyMMdd"))

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Write-Host $line
    Add-Content -LiteralPath $logFile -Value $line -Encoding UTF8
}

# 二重起動防止ロック
$lockFile = Join-Path $logDir "shadow_axis_o3_20_mix3.lock"
if (Test-Path $lockFile) {
    $age = (Get-Date) - (Get-Item $lockFile).LastWriteTime
    if ($age.TotalMinutes -lt 15) {
        Write-Log "SKIP: 前回プロセスが実行中（ロック経過 $([math]::Round($age.TotalMinutes, 1)) 分）"
        exit 0
    } else {
        Remove-Item $lockFile -Force -ErrorAction SilentlyContinue
    }
}

New-Item -ItemType File -Force -Path $lockFile | Out-Null

try {
    Write-Log "START: Mode=$Mode TargetDate=$TargetDate DryRun=$($DryRun.IsPresent)"

    if ($Mode -in @("all", "register")) {
        $regArgs = @("-X", "utf8", $registerPy, "--date", $TargetDate)
        if ($DryRun) { $regArgs += "--dry-run" }
        Write-Log "RUN: register_shadow_axis_o3_20_mix3.py ($TargetDate)"
        $regOut = & $py @regArgs 2>&1 | Out-String
        Write-Log $regOut.TrimEnd()
    }

    if ($Mode -in @("all", "settle")) {
        $setArgs = @("-X", "utf8", $settlePy)
        if ($DryRun) { $setArgs += "--dry-run" }
        Write-Log "RUN: settle_shadow_axis_o3_20_mix3.py"
        $setOut = & $py @setArgs 2>&1 | Out-String
        Write-Log $setOut.TrimEnd()
    }

    Write-Log "DONE"
} catch {
    Write-Log "ERROR: $($_.Exception.Message)"
    exit 1
} finally {
    Remove-Item $lockFile -Force -ErrorAction SilentlyContinue
}
