import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(r"C:\Users\awaji\keiba-m-system")
LOCK_DIR = ROOT / "logs" / "locks"
STATE_PATH = ROOT / "logs" / "guard_state.json"
DB_PATH = ROOT / "backend" / "data" / "keiba.duckdb"
LOG_DIR = ROOT / "logs"

SPECS = {
    "watcher": {
        "pattern": "core_race_watcher.py",
        "cmd": ["py", "-3.14", "-u", "-X", "utf8", str(ROOT / "backend" / "core_race_watcher.py")],
        "out": LOG_DIR / "watcher_guard.out.log",
        "err": LOG_DIR / "watcher_guard.err.log",
    },
    "odds_5m": {
        "pattern": "scheduled_sync_job.py",
        "arg_must_contain": "--day-odds-5m",
        "cmd": ["py", "-3.14", "-u", "-X", "utf8", str(ROOT / "backend" / "scheduled_sync_job.py"), "--day-odds-5m"],
        "out": LOG_DIR / "sync_5m_guard.out.log",
        "err": LOG_DIR / "sync_5m_guard.err.log",
    },
}


def list_python_procs() -> list[dict]:
    ps = (
        "Get-CimInstance Win32_Process -Filter \"Name LIKE '%python%' OR Name LIKE '%py%'\" "
        "| Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=15)
    if res.returncode != 0 or not res.stdout.strip():
        return []
    data = json.loads(res.stdout)
    if isinstance(data, dict):
        data = [data]
    return [
        {
            "pid": int(d.get("ProcessId") or 0),
            "ppid": int(d.get("ParentProcessId") or 0),
            "cmd": str(d.get("CommandLine") or ""),
        }
        for d in data
        if int(d.get("ProcessId") or 0) > 0
    ]


def kill_pid(pid: int, dry_run: bool) -> None:
    if dry_run:
        print(f"[DRY-RUN] kill PID {pid}")
        return
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True, timeout=15)


def check_db_writable() -> tuple[bool, str]:
    try:
        import duckdb
        con = duckdb.connect(str(DB_PATH), read_only=False)
        con.close()
        return True, "ok"
    except Exception as e:
        return False, str(e)


def check_odds_stale(stale_minutes: int) -> tuple[bool, str]:
    now = datetime.now()
    if not (8 <= now.hour <= 21):
        return False, "outside_race_hours"
    try:
        import duckdb
        con = duckdb.connect(str(DB_PATH), read_only=True)
        mx = con.execute("SELECT MAX(updated_at) FROM live_odds").fetchone()[0]
        con.close()
        if not mx:
            return True, "no_live_odds"
        dt = datetime.fromisoformat(str(mx).replace("Z", "+00:00")).replace(tzinfo=None)
        age_min = (now - dt).total_seconds() / 60.0
        return age_min >= stale_minutes, f"age={age_min:.1f}m"
    except Exception as e:
        return True, f"query_err:{e}"


def start_worker(name: str, spec: dict, dry_run: bool) -> None:
    if dry_run:
        print(f"[DRY-RUN] start {name}: {' '.join(spec['cmd'])}")
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    out_f = open(spec["out"], "a", encoding="utf-8")
    err_f = open(spec["err"], "a", encoding="utf-8")
    proc = subprocess.Popen(
        spec["cmd"],
        cwd=str(ROOT),
        stdout=out_f,
        stderr=err_f,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
    )
    lock_file = LOCK_DIR / f"{name}.lock"
    lock_file.write_text(
        json.dumps({"pid": proc.pid, "started_at": datetime.now().isoformat(), "cmd": spec["cmd"]}, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[START] {name} PID={proc.pid}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--stale-minutes", type=int, default=15)
    ap.add_argument("--cooldown-sec", type=int, default=600)
    args = ap.parse_args()

    now_ts = time.time()
    state = {}
    if STATE_PATH.exists():
        try:
            state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    procs = list_python_procs()
    alive_pids = {p["pid"] for p in procs}

    # 1. 各ワーカーの二重起動を整理
    matched_by_name: dict[str, list[dict]] = {k: [] for k in SPECS}
    for p in procs:
        cmd = p["cmd"]
        if "uvicorn" in cmd or "guard_workers.py" in cmd:
            continue
        for name, spec in SPECS.items():
            if spec["pattern"] in cmd:
                req = spec.get("arg_must_contain")
                if not req or req in cmd:
                    matched_by_name[name].append(p)

    for name, items in matched_by_name.items():
        if len(items) > 1:
            items.sort(key=lambda x: x["pid"])
            keeper = items[0]
            print(f"[DUP] {name}: {len(items)}系統検出 -> PID {keeper['pid']} を残し他を停止")
            for dup in items[1:]:
                kill_pid(dup["pid"], args.dry_run)

    # 2. 孤立した jv_worker_32bit.py を整理（親PIDが死んでいる、または watcher が0本）
    watcher_alive = any(p["pid"] in alive_pids for p in matched_by_name["watcher"])
    workers_32 = [p for p in procs if "jv_worker_32bit.py" in p["cmd"]]
    if workers_32 and not watcher_alive:
        print(f"[ORPHAN] watcher不在のため jv_worker_32bit.py {len(workers_32)}件を停止")
        for w in workers_32:
            kill_pid(w["pid"], args.dry_run)

    # 3. DB書き込みロック＆オッズ鮮度チェック
    writable, db_msg = check_db_writable()
    stale, stale_msg = check_odds_stale(args.stale_minutes)
    last_heal = float(state.get("last_heal_ts", 0))
    need_heal = (not writable) or (stale and (now_ts - last_heal >= args.cooldown_sec))

    print(f"[STATUS] db_writable={writable} ({db_msg}) | stale={stale} ({stale_msg})")

    if need_heal:
        print("[HEAL] 停滞/ロック検知 -> 対象ワーカーをクリーン再起動")
        for name, items in matched_by_name.items():
            for p in items:
                kill_pid(p["pid"], args.dry_run)
        for w in workers_32:
            kill_pid(w["pid"], args.dry_run)
        if not args.dry_run:
            time.sleep(2)
        for name, spec in SPECS.items():
            start_worker(name, spec, args.dry_run)
        state["last_heal_ts"] = now_ts
    else:
        for name, spec in SPECS.items():
            if len(matched_by_name[name]) == 0:
                start_worker(name, spec, args.dry_run)

    if not args.dry_run:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()