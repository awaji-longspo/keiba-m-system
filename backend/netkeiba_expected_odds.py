import json
import re
import time
import urllib.request
from datetime import datetime
from pathlib import Path
import duckdb

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "keiba.duckdb"
DUMP_FILE = BASE_DIR / "data" / "jv_dump.jsonl"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    "Referer": "https://race.netkeiba.com/",
}

def _norm_horse_name(name: str) -> str:
    s = str(name or "").strip()
    s = re.sub(r"\s*\(\d+\)\s*$", "", s)
    s = re.sub(r"[\s\u3000・]+", "", s)
    return s

def _fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read()
        head = raw[:1200].lower()
        if b"euc-jp" in head:
            return raw.decode("euc-jp", errors="replace")
        if b"utf-8" in head:
            return raw.decode("utf-8", errors="replace")
        for enc in ("utf-8", "euc-jp", "cp932"):
            try:
                return raw.decode(enc)
            except Exception:
                continue
        return raw.decode("utf-8", errors="ignore")

def _build_netkeiba_id_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    if DUMP_FILE.exists():
        with open(DUMP_FILE, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                    b = rec.encode("cp932", errors="replace")
                    rt = b[:2].decode("cp932", errors="ignore")
                    if rt in ("RA", "TK") and len(b) >= 27:
                        ymd = b[11:19].decode("cp932", errors="ignore")
                        jyo = b[19:21].decode("cp932", errors="ignore")
                        kai = b[21:23].decode("cp932", errors="ignore")
                        nichi = b[23:25].decode("cp932", errors="ignore")
                        rnum = b[25:27].decode("cp932", errors="ignore")
                        jv_id = f"{ymd}{jyo}{rnum}"
                        nk_id = f"{ymd[:4]}{jyo}{kai}{nichi}{rnum}"
                        if len(jv_id) == 12 and len(nk_id) == 12 and nk_id.isdigit():
                            mapping[jv_id] = nk_id
                except Exception:
                    continue
    return mapping

def _find_nk_id_from_web(rdate: str, jv_race_id: str) -> str:
    ymd = rdate.replace("-", "")
    jyo = jv_race_id[8:10]
    rnum = jv_race_id[10:12]
    prefix = f"{ymd[:4]}{jyo}"
    try:
        html = _fetch_text(f"https://race.netkeiba.com/top/race_list_sub.html?kaisai_date={ymd}")
        ids = re.findall(r"race_id=(\d{12})", html)
        for cid in ids:
            if cid.startswith(prefix) and cid.endswith(rnum):
                return cid
    except Exception:
        pass
    return ""

def fetch_netkeiba_shutuba_and_odds(nk_race_id: str) -> tuple[list[tuple[int, str, str]], dict[str, tuple[float, int]]]:
    horses_found: list[tuple[int, str, str]] = []
    odds_map: dict[str, tuple[float, int]] = {}

    url = f"https://race.netkeiba.com/race/shutuba.html?race_id={nk_race_id}"
    try:
        html = _fetch_text(url)
    except Exception:
        return horses_found, odds_map

    rows = re.findall(r'<tr[^>]*class=["\'][^"\']*HorseList[^"\']*["\'][^>]*>(.*?)</tr>', html, flags=re.S | re.I)
    for seq_idx, tr in enumerate(rows, 1):
        # <span class="HorseName"><a href="https://db.netkeiba.com/horse/2020100809" ... title="アマイ">
        m_horse = re.search(
            r'class=["\']HorseName["\'][^>]*>.*?href=["\'][^"\']*/horse/(\d{10})/?["\'][^>]*title=["\']([^"\']+)["\']',
            tr,
            flags=re.S | re.I,
        )
        if not m_horse:
            m_horse = re.search(
                r'href=["\'][^"\']*/horse/(\d{10})/?["\'][^>]*>(.*?)</a>',
                tr,
                flags=re.S | re.I,
            )
        if not m_horse:
            continue

        hid10 = m_horse.group(1).strip()
        hname_raw = re.sub(r"<[^>]+>", "", m_horse.group(2)).strip()
        hname_norm = _norm_horse_name(hname_raw)
        if not hname_norm:
            continue

        m_umaban = re.search(r'<td[^>]*class=["\'][^"\']*Umaban[^"\']*["\'][^>]*>\s*(\d+)', tr, flags=re.I)
        m_nk_idx = re.search(r'id=["\'](?:odds-1_|mark_)(\d+)["\']', tr, flags=re.I)
        uma_no = int(m_umaban.group(1)) if m_umaban else (int(m_nk_idx.group(1)) if m_nk_idx else seq_idx)
        horses_found.append((uma_no, hname_raw, hid10))

        # ページ内オッズ/人気セル
        m_odds = re.search(r'id=["\']odds-\d+["\'][^>]*>\s*([0-9]+(?:\.[0-9]+)?)', tr, flags=re.I)
        if not m_odds:
            m_odds = re.search(r'class=["\'][^"\']*Popular[^"\']*["\'][^>]*>\s*([0-9]+\.[0-9])', tr, flags=re.I)
        m_pop = re.search(r'id=["\']ninki-\d+["\'][^>]*>\s*(\d+)', tr, flags=re.I)
        if m_odds:
            od_v = float(m_odds.group(1))
            pp_v = int(m_pop.group(1)) if m_pop else 99
            if od_v > 0:
                odds_map[hname_norm] = (od_v, pp_v)

    # 非同期の単勝オッズAPI (木曜枠順確定後に有効)
    if not odds_map and horses_found:
        time.sleep(0.8)
        api_url = f"https://race.netkeiba.com/api/api_get_jra_odds.html?race_id={nk_race_id}&type=1&action=init&input=UTF-8&output=json"
        try:
            obj = json.loads(_fetch_text(api_url))
            data_odds = obj.get("data", {}).get("odds", {}).get("1", {})
            if isinstance(data_odds, dict) and data_odds:
                no_to_name = {uma: _norm_horse_name(hn) for uma, hn, _ in horses_found}
                for k_no, vals in data_odds.items():
                    try:
                        u_i = int(k_no)
                        od_v = float(vals[0])
                        pp_v = int(vals[2]) if len(vals) > 2 and str(vals[2]).isdigit() else 99
                        if od_v > 0 and u_i in no_to_name:
                            odds_map[no_to_name[u_i]] = (od_v, pp_v)
                    except Exception:
                        continue
        except Exception:
            pass

    if odds_map and any(v[1] == 99 for v in odds_map.values()):
        ordered = sorted(odds_map.items(), key=lambda kv: kv[1][0])
        for rank_i, (hn, (od, _)) in enumerate(ordered, 1):
            odds_map[hn] = (od, rank_i)

    return horses_found, odds_map

def sync_expected_odds_for_upcoming_graded() -> list[str]:
    import sys
    sys.path.insert(0, str(BASE_DIR / "src"))
    from api.karte_router import list_karte_races

    today_str = datetime.now().strftime("%Y-%m-%d")
    karte_races = list_karte_races()
    targets = [r for r in karte_races if str(r.get("date", "")) >= today_str]
    if not targets:
        print("[netkeiba予想オッズ] 本日以降の重賞対象レースなし", flush=True)
        return []

    nk_map = _build_netkeiba_id_map()
    updated_dates = set()
    con = duckdb.connect(str(DB_PATH))
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS live_odds (
                race_id VARCHAR,
                horse_num INTEGER,
                win_odds DOUBLE,
                popularity INTEGER,
                updated_at TIMESTAMP
            )
        """)
        for idx, kr in enumerate(targets):
            rid = str(kr["race_id"])
            rdate = str(kr["date"])
            rname = str(kr["name"])
            nk_id = nk_map.get(rid, "") or _find_nk_id_from_web(rdate, rid)
            if idx > 0:
                time.sleep(1.2)

            settled = con.execute(
                "SELECT COUNT(*) FROM race_results WHERE race_id = ? AND finish_pos > 0",
                [rid]
            ).fetchone()[0]
            if settled > 0 or not nk_id:
                continue

            horses_found, odds_map = fetch_netkeiba_shutuba_and_odds(nk_id)

            has_confirmed_waku = con.execute(
                "SELECT COUNT(*) FROM race_entries WHERE race_id = ? AND bracket_num > 0",
                [rid]
            ).fetchone()[0]
            if has_confirmed_waku == 0 and len(horses_found) > 0:
                existing_rows = con.execute(
                    "SELECT horse_id FROM race_entries WHERE race_id = ?",
                    [rid]
                ).fetchall()
                existing_norms = {_norm_horse_name(str(x[0]).split(" (")[0]) for x in existing_rows}
                next_num = len(existing_rows) + 1
                added_cnt = 0
                for uma_no, hname_raw, hid10 in horses_found:
                    if _norm_horse_name(hname_raw) not in existing_norms:
                        h_lbl = f"{hname_raw} ({hid10})"
                        con.execute(
                            "INSERT INTO race_entries (race_id, horse_id, bracket_num, horse_num, weight) VALUES (?, ?, 0, ?, 0)",
                            [rid, h_lbl, next_num]
                        )
                        next_num += 1
                        added_cnt += 1
                if added_cnt > 0:
                    print(f"[特別登録補完] {rdate} {rname}: 特別登録 {added_cnt}頭を追加（計{len(existing_rows)+added_cnt}頭）", flush=True)

            entries = con.execute(
                "SELECT horse_num, horse_id FROM race_entries WHERE race_id = ? ORDER BY horse_num",
                [rid]
            ).fetchall()

            # 常に該当レースの古い残留オッズを一度クリアし、馬名一致分のみを正確に登録する
            con.execute("DELETE FROM live_odds WHERE race_id = ?", [rid])
            matched = 0
            now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for hnum, raw_hid in entries:
                h_clean = _norm_horse_name(str(raw_hid).split(" (")[0])
                if h_clean in odds_map:
                    od, pp = odds_map[h_clean]
                    con.execute(
                        "INSERT INTO live_odds (race_id, horse_num, win_odds, popularity, updated_at) VALUES (?, ?, ?, ?, ?)",
                        [rid, int(hnum or 0), float(od), int(pp), now_ts]
                    )
                    matched += 1

            print(f"[netkeiba予想オッズ] {rdate} {rname} (nk={nk_id}): 登録{len(entries)}頭 / 予想オッズ反映{matched}頭", flush=True)
            if len(horses_found) > 0 or matched > 0:
                updated_dates.add(rdate)
    finally:
        con.close()

    return sorted(updated_dates)

if __name__ == "__main__":
    sync_expected_odds_for_upcoming_graded()
