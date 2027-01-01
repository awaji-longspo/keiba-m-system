from db_lock import duckdb_lock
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



# === KINPAI_KEEP_HELPER ===
def _merge_kinpai_karte_races(items, k_dir):
    if not isinstance(items, list):
        items = []
    seen = {str(x.get("race_id") or x.get("id") or "") for x in items if isinstance(x, dict)}
    specs = [
        ("g_日刊スポーツ賞中山金杯", "2027-01-05", "中山", "日刊スポーツ賞中山金杯"),
        ("g_スポーツニッポン賞京都金杯", "2027-01-05", "京都", "スポーツニッポン賞京都金杯"),
    ]
    for rid, dt, venue_jp, label in specs:
        if rid in seen:
            continue
        fp = Path(k_dir) / f"{rid}.json"
        doc = json.loads(fp.read_text(encoding="utf-8-sig")) if fp.exists() else {}
        name = str(doc.get("race_name") or doc.get("title") or doc.get("name") or label)
        items.append({
            "race_id": str(doc.get("race_id") or rid),
            "date": str(doc.get("date") or dt),
            "venue": str(doc.get("venue") or venue_jp),
            "course": str(doc.get("course") or venue_jp),
            "race_num": doc.get("race_num") or 11,
            "race_name": name,
            "name": name,
            "surface": str(doc.get("surface") or ""),
            "distance": doc.get("distance") or "",
        })
        seen.add(rid)
    return items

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

def run_batch_import_safe(timeout_sec: int = 600) -> bool:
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



def _apply_confirmed_entries_to_karte(kid: str, karte_obj: dict) -> dict:
    """race_entries (枠順確定後) と 10桁 horse_id で突合し、確定出走馬のみに絞り込み＆枠番・馬番を反映"""
    if not isinstance(karte_obj, dict):
        return karte_obj
    try:
        import duckdb
        db_path = root_dir / "backend" / "data" / "keiba.duckdb"
        con = duckdb.connect(str(db_path), read_only=True)
        rows = con.execute(
            "SELECT CAST(horse_id AS VARCHAR), bracket_num, horse_num FROM race_entries WHERE race_id = ? AND horse_num > 0",
            [str(kid)],
        ).fetchall()
        con.close()
    except Exception as e:
        print(f"[WARN] _apply_confirmed_entries_to_karte({kid}): {e}", flush=True)
        return karte_obj

    if not rows:
        return karte_obj

    entry_map = {str(hid)[:10]: (bnum, hnum) for hid, bnum, hnum in rows if hid}

    for key in ("horses", "entries", "runners"):
        items = karte_obj.get(key)
        if isinstance(items, list) and items:
            filtered = []
            for h in items:
                if not isinstance(h, dict):
                    filtered.append(h)
                    continue
                hid = str(h.get("horse_id") or h.get("horse_id_10") or "")[:10]
                if hid and hid in entry_map:
                    bnum, hnum = entry_map[hid]
                    if bnum is not None:
                        h["bracket_num"] = int(bnum)
                    if hnum is not None:
                        h["horse_num"] = int(hnum)
                    filtered.append(h)
            if filtered:
                filtered.sort(key=lambda x: int(x.get("horse_num") or 999))
                karte_obj[key] = filtered
    return karte_obj

def sync_all_targets(target_dates: list[str], commit_msg: str, skip_prediction: bool = False) -> int:
    """予測再計算 -> カルテJSON書き出し -> mainプッシュ -> gh-pages公開デプロイ"""
    total_races = 0
    if skip_prediction:
        print("[FastSync] skip_prediction=True ??? run_prediction ????????", flush=True)
    else:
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
        karte_races = _merge_kinpai_karte_races(karte_races, Path(__file__).resolve().parent.parent / 'frontend' / 'public' / 'data' / 'karte')
        (out_dir / "karte_races.json").write_text(json.dumps(karte_races, ensure_ascii=False), encoding="utf-8")
    else:
        print("[WARN] list_karte_races() returned empty; preserving existing karte_races.json", flush=True)
    for kr in [x for x in karte_races if str(x.get("date", "")) >= "2026-12-01"]:
        kid = kr["race_id"]
        (out_dir / "karte" / f"{kid}.json").write_text(json.dumps(_apply_confirmed_entries_to_karte(kid, get_race_karte(kid)), ensure_ascii=False), encoding="utf-8")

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



def _has_races_on(ymd_dash: str) -> bool:
    """????? / jv_schedule / DuckDB / ?????JSON ????????"""
    if ymd_dash in {"2026-12-26", "2026-12-27"}:
        return True
    try:
        from jv_schedule import check_jra_race_day
        ok, _ = check_jra_race_day(ymd_dash)
        if ok:
            return True
    except Exception:
        pass
    try:
        import duckdb
        con = duckdb.connect(str(root_dir / "backend" / "data" / "keiba.duckdb"), read_only=True)
        for tbl, col in [("races", "date"), ("races", "race_date"), ("predictions", "race_date")]:
            try:
                cnt = con.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE SUBSTR(CAST({col} AS VARCHAR),1,10) = ?",
                    [ymd_dash],
                ).fetchone()[0]
                if int(cnt) > 0:
                    con.close()
                    return True
            except Exception:
                continue
        con.close()
    except Exception:
        pass
    ymd_num = ymd_dash.replace("-", "")
    races_dir = root_dir / "frontend" / "public" / "data" / "races"
    return races_dir.exists() and bool(list(races_dir.glob(f"{ymd_num}*.json")))

def _run_quick_odds_sync(target_dash: str, tag: str):
    ymd_num = target_dash.replace("-", "")
    if not _has_races_on(target_dash):
        print(f"[{tag}] {target_dash} ?????????????????", flush=True)
        return
    try:
        with duckdb_lock(owner=tag, timeout_sec=90, poll_sec=1.5):
            ok = fetch_realtime_safe(ymd_num)
            if ok:
                sync_all_targets(
                    [target_dash],
                    f"chore({tag}): auto update live odds for {target_dash}",
                    skip_prediction=(tag == "day-odds-5m"),
                )
            else:
                print(f"[{tag}] fetch_realtime_safe({ymd_num}) ? False ??????????????", flush=True)
    except TimeoutError as e:
        print(f"[{tag}] ?????????????????????: {e}", flush=True)

def run_eve17():
    tmr = datetime.now() + timedelta(days=1)
    ymd_dash = tmr.strftime("%Y-%m-%d")
    if not _has_races_on(ymd_dash):
        print(f"[eve17] 翌日 {ymd_dash} は開催日ではないためスキップします", flush=True)
        return
    print(f"[eve17] 前日17時 出馬表作成開始（対象日: {ymd_dash}）", flush=True)
    run_batch_import_safe()
    fetch_realtime_safe(tmr.strftime("%Y%m%d"))
    sync_all_targets([ymd_dash], f"chore(eve17): create race card for {ymd_dash}")

def run_eve_odds_30m():
    tmr_dash = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    _run_quick_odds_sync(tmr_dash, "eve-odds-30m")

def run_day_odds_5m():
    today_dash = datetime.now().strftime("%Y-%m-%d")
    _run_quick_odds_sync(today_dash, "day-odds-5m")

def main():
    if "--eve17" in sys.argv:
        run_eve17()
        return
    if "--eve-odds-30m" in sys.argv:
        run_eve_odds_30m()
        return
    if "--day-odds-5m" in sys.argv:
        run_day_odds_5m()
        return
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
