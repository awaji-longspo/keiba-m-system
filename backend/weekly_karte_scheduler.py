import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
STATE_FILE = BASE_DIR / "data" / "weekly_karte_state.json"

sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR / "src"))

def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}

def _save_state(st: dict):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")

def _find_32bit_python() -> list[str]:
    for cmd in (["py", "-3.14-32"], ["py", "-3.12-32"], ["py", "-3.11-32"], ["py", "-3-32"]):
        try:
            r = subprocess.run(cmd + ["-c", "import struct; print(struct.calcsize('P')*8)"], capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip() == "32":
                return cmd
        except Exception:
            continue
    return [sys.executable]

def run_jravan_special_entry():
    """通常通りの JRA-VAN Data Lab 蓄積・特別登録データ取得（64bit Python経由で32bitワーカー連携）"""
    target_script = BASE_DIR / "import_real_jv.py"
    print(f"[JRA-VAN] 特別登録・番組表取得開始 ({target_script.name})...", flush=True)
    try:
        res = subprocess.run(
            [sys.executable, str(target_script), "--toku-only"],
            cwd=str(BASE_DIR),
            timeout=90,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        if res.stdout:
            for line in res.stdout.strip().splitlines()[-8:]:
                print("  " + line, flush=True)
        if res.returncode != 0 and res.stderr:
            print("[JRA-VAN 警告]", res.stderr.strip().splitlines()[-1], flush=True)
    except Exception as e:
        print(f"[JRA-VAN スキップ] {e}", flush=True)

def export_and_publish_karte(target_dates: list[str]):
    """重賞カルテ JSON と一覧を更新し、ローカル＆GitHub Pages へ反映"""
    import site_publisher
    from api.karte_router import list_karte_races, get_race_karte

    data_dir = ROOT_DIR / "frontend" / "public" / "data"
    (data_dir / "karte").mkdir(parents=True, exist_ok=True)

    karte_races = list_karte_races()
    (data_dir / "karte_races.json").write_text(json.dumps(karte_races, ensure_ascii=False), encoding="utf-8")

    today_str = datetime.now().strftime("%Y-%m-%d")
    pub_dates = set(target_dates)
    for kr in karte_races:
        if str(kr.get("date", "")) >= today_str:
            pub_dates.add(str(kr["date"]))

    for kr in karte_races:
        if str(kr.get("date", "")) in pub_dates:
            kid = kr["race_id"]
            (data_dir / "karte" / f"{kid}.json").write_text(
                json.dumps(get_race_karte(kid), ensure_ascii=False), encoding="utf-8"
            )
            print(f"[重賞カルテ出力] {kr['date']} {kr['name']} ({kid})", flush=True)

    out_data = ROOT_DIR / "frontend" / "out" / "data"
    if (ROOT_DIR / "frontend" / "out").exists():
        import shutil
        shutil.copytree(data_dir, out_data, dirs_exist_ok=True)

    site_publisher.push_data_to_gh_pages(rebuild=False)

def run_sunday_karte():
    """日曜 20:00: JRA-VAN 特別登録取得 -> 重賞カルテ初回作成 -> netkeiba予想オッズ初期補完"""
    now = datetime.now()
    print(f"=== [日曜20:00] 重賞カルテ初回作成 ({now.strftime('%Y-%m-%d %H:%M')}) ===", flush=True)
    run_jravan_special_entry()

    from netkeiba_expected_odds import sync_expected_odds_for_upcoming_graded
    try:
        from import_jv_pedigree import import_jv_pedigree
        import_jv_pedigree(run_worker=True)
    except Exception as _pe:
        print(f"[JRA-VAN UM/BT スキップ] {_pe}", flush=True)
    updated_dates = sync_expected_odds_for_upcoming_graded()
    export_and_publish_karte(updated_dates)

    st = _load_state()
    st["last_sunday_karte_date"] = now.strftime("%Y-%m-%d")
    st["last_odds_sync_date"] = now.strftime("%Y-%m-%d")
    _save_state(st)

def run_weekday_odds():
    """月〜木 20:00: netkeiba から予想オッズのみ取得 -> 重賞カルテ更新"""
    now = datetime.now()
    print(f"=== [月〜木20:00] netkeiba予想オッズ更新 ({now.strftime('%Y-%m-%d %H:%M')}) ===", flush=True)
    from netkeiba_expected_odds import sync_expected_odds_for_upcoming_graded
    updated_dates = sync_expected_odds_for_upcoming_graded()
    export_and_publish_karte(updated_dates)

    st = _load_state()
    st["last_odds_sync_date"] = now.strftime("%Y-%m-%d")
    _save_state(st)

def run_catchup():
    """起動時キャッチアップ: 日曜20時以降のカルテ未作成、または月〜木20時以降の予想オッズ未取得を補完"""
    now = datetime.now()
    wd = now.weekday()  # 0=月, 1=火, 2=水, 3=木, 4=金, 5=土, 6=日
    st = _load_state()

    # 直近の日曜20:00基準日を算出
    days_since_sun = (wd + 1) % 7
    last_sun = (now - timedelta(days=days_since_sun)).replace(hour=20, minute=0, second=0, microsecond=0)
    if now < last_sun:
        last_sun -= timedelta(days=7)
    sun_key = last_sun.strftime("%Y-%m-%d")

    # 日曜20:00以降でまだ今週分の重賞カルテ初回作成が走っていない場合
    if st.get("last_sunday_karte_date", "") < sun_key:
        print(f"[キャッチアップ] 日曜20:00 ({sun_key}) の重賞カルテ初回作成が未実行のため実行します", flush=True)
        run_sunday_karte()
        return

    # 月〜木で「前日20:00〜当日20:00」の未実行分をチェック
    if wd in (0, 1, 2, 3):
        target_slot = now.strftime("%Y-%m-%d") if now.hour >= 20 else (now - timedelta(days=1)).strftime("%Y-%m-%d")
        # 日曜が前日の場合(月曜20時前)は日曜カルテ実行済みならスキップ
        if target_slot > sun_key and st.get("last_odds_sync_date", "") < target_slot:
            print(f"[キャッチアップ] {target_slot} 20:00 の予想オッズ取得が未実行のため実行します", flush=True)
            run_weekday_odds()
            return
    elif wd == 4 and now.hour < 20:
        # 金曜20時前（木曜20時分が未実行だった場合のみ補完）
        thu_key = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        if st.get("last_odds_sync_date", "") < thu_key:
            print(f"[キャッチアップ] 木曜20:00 ({thu_key}) の予想オッズ取得が未実行のため実行します", flush=True)
            run_weekday_odds()
            return

    print("[キャッチアップ] 未実行のカルテ・予想オッズタスクはありません（最新状態）", flush=True)

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "catchup"
    if mode == "sunday_karte":
        run_sunday_karte()
    elif mode == "weekday_odds":
        run_weekday_odds()
    else:
        run_catchup()
