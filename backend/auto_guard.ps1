$ErrorActionPreference = "SilentlyContinue"
$repoRoot = Split-Path -Parent $PSScriptRoot
$dataDir  = Join-Path $repoRoot "backend\data"
$logFile  = Join-Path $dataDir "watchdog_cleanup.log"

function Write-GuardLog([string]$msg) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $logFile -Value "[$ts] $msg" -Encoding UTF8
}

# 1. 死んだ PID のロックファイル (*.lock) を自動削除
$locks = Get-ChildItem -Path $dataDir -Filter "*.lock" -File
foreach ($lf in $locks) {
    $raw = (Get-Content -Path $lf.FullName -Raw).Trim()
    $procId = 0
    if ([int]::TryParse($raw, [ref]$procId) -and $procId -gt 0) {
        $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if (-not $p) {
            Remove-Item -Path $lf.FullName -Force
            Write-GuardLog "[LOCK-CLEAN] 存在しない PID=$procId のロック残骸を削除: $($lf.Name)"
        }
    } elseif ($lf.LastWriteTime -lt (Get-Date).AddMinutes(-30)) {
        # PID が読めず 30分以上更新されていない古いロックも削除
        Remove-Item -Path $lf.FullName -Force
        Write-GuardLog "[LOCK-CLEAN] 古いロックファイルを削除: $($lf.Name)"
    }
}

# 2. 多重起動・長時間ハングアップした Python プロセスの自動停止
$keibaProcs = Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
    Where-Object { $_.CommandLine -and ($_.CommandLine -match "keiba-m-system|scheduled_sync_job|import_real_jv|core_race_watcher|live_daemon") } |
    Sort-Object CreationDate

# 2a. 同じスクリプトが2つ以上同時に走っていれば、後から起動した方を停止
$seenCmds = @{}
foreach ($kp in $keibaProcs) {
    $cmdKey = ($kp.CommandLine -replace '\s+', ' ').Trim()
    if ($seenCmds.ContainsKey($cmdKey)) {
        Stop-Process -Id $kp.ProcessId -Force
        Write-GuardLog "[DUP-KILL] 多重起動を検知して停止: PID=$($kp.ProcessId) CMD=$cmdKey"
    } else {
        $seenCmds[$cmdKey] = $kp.ProcessId
    }

    # 2b. 30分以上動き続けて固まっているバッチ系ジョブ（daemon/watcher以外）を停止
    $isDaemon = $cmdKey -match "daemon|watcher"
    if (-not $isDaemon) {
        $runMinutes = ((Get-Date) - $kp.CreationDate).TotalMinutes
        if ($runMinutes -gt 30) {
            Stop-Process -Id $kp.ProcessId -Force
            Write-GuardLog "[HANG-KILL] $([math]::Round($runMinutes,1))分実行中のハング疑いプロセスを停止: PID=$($kp.ProcessId) CMD=$cmdKey"
        }
    }
}
