import inspect, json, os, shutil, subprocess, sys
from datetime import datetime, timedelta
from pathlib import Path

base_dir = Path(__file__).resolve().parent
root_dir = base_dir.parent
sys.path.insert(0, str(base_dir))
sys.path.insert(0, str(base_dir / "src"))

from notify_discord import notify_eve_card
from run_phase4 import run_prediction
from api.karte_router import list_karte_races, get_race_karte


def cleanup_stale_duckdb_lock():
    import time
    wal = base_dir / "data" / "keiba.duckdb.wal"
    if wal.exists():
        time.sleep(2)

def find_32bit_python() -> list[str]:
    """JV-Link (32bit COM) 用の Python 実行コマンドを自動検出"""
    candidates = [
        ["py", "-3.14-32"],
        ["py", "-3.12-32"],
        ["py", "-3.11-32"],
        ["py", "-3.10-32"],
        ["py", "-3-32"],
    ]
    for cmd in candidates:
        try:
            r = subprocess.run(cmd + ["-c", "import struct; print(struct.calcsize('P')*8)"],
                               capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip() == "32":
                return cmd
        except Exception:
            continue
    return [sys.executable]

def run_batch_import_safe(timeout_sec: int = 180) -> bool:
    """?????????????????? 64bit Python ??? batch ????"""
    print("[JV-Link batch] ????????????...", flush=True)
    try:
        res = subprocess.run(
            [sys.executable, "-u", "-X", "utf8", str(base_dir / "import_real_jv.py")],
            timeout=timeout_sec,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        if res.stdout:
            print(res.stdout.strip(), flush=True)
        if res.returncode != 0 and res.stderr:
            lines = [x for x in res.stderr.strip().splitlines() if x.strip()]
            if lines:
                print(f"[JV-Link batch ??] {lines[-1]}", flush=True)
        return res.returncode == 0
    except subprocess.TimeoutExpired:
        print(f"[JV-Link batch] {timeout_sec}????????????", flush=True)
        return False
    except Exception as e:
        print(f"[JV-Link batch ??] {e}", flush=True)
        return False


def fetch_realtime_safe(yyyymmdd: str) -> bool:
    """JV-Link 速報オッズ取得（32bit Python + 30秒タイムアウトでハング防止）"""
    if "--skip-jv" in sys.argv:
        print("[JV-Link] --skip-jv 指定のためスキップします", flush=True)
        return False
    py32 = find_32bit_python()
    code = f"""
import inspect, sys
sys.path.insert(0, r'{base_dir}')
import import_real_jv
for name, fn in inspect.getmembers(import_real_jv, inspect.isfunction):
    src = inspect.getsource(fn)
    if '"rt"' in src or "'rt'" in src:
        print('[JV-Link 32bit実行]', name)
        fn('{yyyymmdd}')
        break
"""
    try:
        res = subprocess.run([sys.executable, "-c", code], timeout=30, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if res.stdout:
            print(res.stdout.strip(), flush=True)
        if res.returncode != 0 and res.stderr:
            lines = [x for x in res.stderr.strip().splitlines() if x.strip()]
            if lines:
                print(f"[JV-Link 警告] {lines[-1]}", flush=True)
        return res.returncode == 0
    except subprocess.TimeoutExpired:
        print("[JV-Link タイムアウト] 30秒超過のためスキップして次工程へ進みます", flush=True)
        return False
    except Exception as e:
        print(f"[JV-Link スキップ] {e}", flush=True)
        return False

def deploy_github_pages() -> bool:
    import subprocess
    from pathlib import Path
    script_path = Path(__file__).resolve().parent / "deploy_gh_pages.ps1"
    if not script_path.exists():
        print(f"[ERROR] {script_path} ????????")
        return False
    print(f"[DEPLOY] Running {script_path} ...")
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr:
        print("[DEPLOY STDERR]", res.stderr.strip())
    return res.returncode == 0


def sync_all_targets(target_dates: list[str], commit_msg: str) -> int:
    """予測再計算 -> カルテJSON書き出し -> mainプッシュ -> gh-pages公開デプロイ"""
    total_races = 0
    for dt_str in target_dates:
        df = run_prediction(target_date=dt_str, as_of_date=dt_str)
        if df is not None and not df.empty:
            total_races += df["race_id"].nunique()

    # 全レース一覧 (races.json / races/*.json / portfolio.json) を対象日限定で高速最新化
    print("[Export] races.json / portfolio.json / races/*.json 書き出し開始...", flush=True)
    import sync_netlify as sn
    d = root_dir / "frontend" / "public" / "data"
    (d / "races").mkdir(parents=True, exist_ok=True)
    races = sn.list_races() if hasattr(sn, "list_races") else []
    if races:
        import sys as _sys
        if str(root_dir / "backend") not in _sys.path:
            _sys.path.insert(0, str(root_dir / "backend"))
        import site_publisher as _sp
        (d / "races.json").write_text(json.dumps(_sp._sync_all_with_paper_trader(None, race_list=races), ensure_ascii=False), encoding="utf-8")
    if hasattr(sn, "get_portfolio"):
        (d / "portfolio.json").write_text(json.dumps(sn.get_portfolio(), ensure_ascii=False), encoding="utf-8")
    if hasattr(sn, "get_race_detail"):
        target_r = [r for r in races if str(r.get("date") or r.get("race_date") or "")[:10] in target_dates]
        print(f"[Export] 対象日レース詳細 {len(target_r)}件 書き出し中...", flush=True)
        for r in target_r:
            rid = str(r["race_id"])
            (d / "races" / f"{rid}.json").write_text(json.dumps(_sp._sync_all_with_paper_trader(None, rid=rid, detail_obj=sn.get_race_detail(rid)), ensure_ascii=False), encoding="utf-8")
    print("[Export] 全レースJSON書き出し完了", flush=True)

    out_dir = root_dir / "frontend" / "public" / "data"
    (out_dir / "karte").mkdir(parents=True, exist_ok=True)
    karte_races = list_karte_races()
    if karte_races:
        (out_dir / "karte_races.json").write_text(json.dumps(karte_races, ensure_ascii=False), encoding="utf-8")
    else:
        print("[WARN] list_karte_races() returned empty; preserving existing karte_races.json", flush=True)
    for kr in [x for x in karte_races if str(x.get("date", "")) >= "2026-12-01"]:
        kid = kr["race_id"]
        (out_dir / "karte" / f"{kid}.json").write_text(json.dumps(get_race_karte(kid), ensure_ascii=False), encoding="utf-8")

    # 追跡対象を限定して安全に main へコミット・プッシュ（巨大ファイル混入防止）
    subprocess.run(["git", "add", ".gitignore", "frontend/public/data/", "backend/run_phase4.py", "backend/scheduled_sync_job.py"], cwd=str(root_dir), check=False)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(root_dir))
    if diff.returncode != 0:
        subprocess.run(["git", "commit", "-m", commit_msg], cwd=str(root_dir), check=False)
        subprocess.run(["git", "push", "origin", "main"], cwd=str(root_dir), check=False)
        print("[GitHub] main ブランチへ最新JSON・コードをプッシュしました", flush=True)

    # GitHub Pages (gh-pagesブランチ) も必ず同時更新してローカルと一致させる
    deploy_github_pages()
    return total_races

def run_eve20():
    tmr = datetime.now() + timedelta(days=1)
    ymd_dash = tmr.strftime("%Y-%m-%d")
    ymd_num = tmr.strftime("%Y%m%d")
    sun_dash = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 前日20時ジョブ開始（対象日: {ymd_dash}）", flush=True)

    run_batch_import_safe()
    fetch_realtime_safe(ymd_num)

    target_dates = [ymd_dash]
    if tmr.weekday() == 5:
        target_dates.append(sun_dash)

    cnt = sync_all_targets(target_dates, f"chore(auto-eve20): sync odds & karte for {ymd_dash}")
    notify_eve_card(race_count=cnt, target_date=ymd_dash)
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 前日20時ジョブ全工程完了（対象レース数: {cnt}）", flush=True)

def main():
    if "--eve20" in sys.argv:
        run_eve20()
        return
    now = datetime.now()
    print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] 定時同期ジョブ開始", flush=True)
    run_batch_import_safe()
    fetch_realtime_safe(now.strftime("%Y%m%d"))
    sync_all_targets([now.strftime("%Y-%m-%d")], f"chore(auto-sync): update live odds & karte {now.strftime('%Y-%m-%d %H:%M')}")

if __name__ == "__main__":
    main()
