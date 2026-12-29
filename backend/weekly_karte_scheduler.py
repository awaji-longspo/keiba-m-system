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


# === KINPAI_KEEP_HELPER ===

def _write_json_utf8_atomic(path, payload):
    from pathlib import Path as _P
    import json as _j, os as _o, tempfile as _t
    target = _P(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = _j.dumps(payload, ensure_ascii=False)
    # 自己検証: UTF-8 BOMなし・再パース可能であること
    _j.loads(text)
    fd, tmp_name = _t.mkstemp(prefix=".tmp_", suffix=".json", dir=str(target.parent))
    try:
        with _o.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        _o.replace(tmp_name, str(target))
    except Exception:
        try:
            _o.unlink(tmp_name)
        except OSError:
            pass
        raise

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

def _merge_preserve_karte_meta(existing_path: Path, new_data: dict) -> dict:
    if not existing_path.exists() or not isinstance(new_data, dict):
        return new_data
    try:
        import json as _json
        base = _json.loads(existing_path.read_text(encoding='utf-8'))
    except Exception:
        return new_data
    if not isinstance(base, dict):
        return new_data
    merged = dict(base)
    for k in ('race', 'formation', 'danger_horses', 'horses', 'updated_at'):
        if k in new_data and new_data[k] is not None:
            merged[k] = new_data[k]
    old_p10 = ((base.get('past_10_trend') or {}).get('items') if isinstance(base.get('past_10_trend'), dict) else None) or []
    new_p10 = ((new_data.get('past_10_trend') or {}).get('items') if isinstance(new_data.get('past_10_trend'), dict) else None) or []
    if len(new_p10) >= len(old_p10) and len(new_p10) > 0:
        merged['past_10_trend'] = new_data['past_10_trend']
    return merged

def export_and_publish_karte(target_dates: list[str]):
    """重賞カルテ JSON と一覧を更新し、ローカル＆GitHub Pages へ反映"""
    import site_publisher
    from api.karte_router import list_karte_races, get_race_karte

    data_dir = ROOT_DIR / "frontend" / "public" / "data"
    (data_dir / "karte").mkdir(parents=True, exist_ok=True)

    karte_races = list_karte_races()
    karte_races = _merge_kinpai_karte_races(karte_races, Path(__file__).resolve().parent.parent / 'frontend' / 'public' / 'data' / 'karte')
    _write_json_utf8_atomic(data_dir / "karte_races.json", karte_races)

    today_str = datetime.now().strftime("%Y-%m-%d")
    pub_dates = set(target_dates)
    for kr in karte_races:
        if str(kr.get("date", "")) >= today_str:
            pub_dates.add(str(kr["date"]))

    for kr in karte_races:
        if str(kr.get("date", "")) in pub_dates:
            kid = kr["race_id"]
            out_path = data_dir / "karte" / f"{kid}.json"
            new_data = get_race_karte(kid)
            if isinstance(new_data, dict) and not new_data.get("error"):
                if out_path.exists():
                    try:
                        old_data = json.loads(out_path.read_text(encoding="utf-8"))
                        if isinstance(old_data, dict):
                            old_p10 = (old_data.get("past_10_trend") or {}).get("items") or []
                            new_p10 = (new_data.get("past_10_trend") or {}).get("items") or []
                            if old_p10 and not new_p10:
                                new_data["past_10_trend"] = old_data["past_10_trend"]
                                print(f"[ガード] {kid}: past_10_trend の空上書きを防止", flush=True)
                            if old_data.get("sections") and not new_data.get("sections"):
                                new_data["sections"] = old_data["sections"]
                                print(f"[ガード] {kid}: sections の空上書きを防止", flush=True)
                            # highlights (win/partner/danger/buy/fade) はロジック変更時に更新できるようガードしない
                    except Exception as _ge:
                        print(f"[ガード警告] {kid}: 既存JSON読込スキップ ({_ge})", flush=True)
                new_data = _merge_preserve_karte_meta(out_path, new_data)
                _write_json_utf8_atomic(out_path, new_data)
            else:
                print(f"[ガード] {kid}: error または無効データのため上書きスキップ", flush=True)
            print(f"[重賞カルテ出力] {kr['date']} {kr['name']} ({kid})", flush=True)

    out_data = ROOT_DIR / "frontend" / "out" / "data"
    if (ROOT_DIR / "frontend" / "out").exists():
        import shutil
        shutil.copytree(data_dir, out_data, dirs_exist_ok=True)

    try:
        from validate_karte_schema import validate_file as _validate_karte_file
        _gate_targets = [p for p in (data_dir / 'karte').glob('g_*金杯.json')]
        _gate_errs = []
        for _gp in _gate_targets:
            _errs = _validate_karte_file(_gp, min_horses=10, require_p10=True)
            if _errs:
                _gate_errs.append(f'{_gp.name}: ' + ', '.join(_errs))
        if _gate_errs:
            print('[GATE_BLOCK] gh-pages push aborted:', ' | '.join(_gate_errs))
        else:
            site_publisher.push_data_to_gh_pages(rebuild=False)
    except Exception as _ge:
        print(f'[GATE_WARN] {_ge}; skipping push for safety')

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
