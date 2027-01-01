from __future__ import annotations
import re
import sys
import json
import subprocess
from datetime import datetime
from pathlib import Path
try:
    import duckdb
except ImportError:
    duckdb = None

base_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(base_dir / "src"))
try:
    from features.personality_profiler import PersonalityProfiler
except ImportError:
    PersonalityProfiler = None

COURSE_MAP = {
    "01": "Sapporo", "02": "Hakodate", "03": "Fukushima", "04": "Niigata",
    "05": "Tokyo", "06": "Nakayama", "07": "Chukyo", "08": "Kyoto",
    "09": "Hanshin", "10": "Kokura"
}

_KETTO_RE = re.compile(r"^(19|20)\d{8}$")

def _normalize_tk_ketto(raw_k: str, raw_name: str, conn, race_ymd: str = "") -> tuple[str, str]:
    k = re.sub(r"\D", "", str(raw_k or ""))
    name = str(raw_name or "").replace("\u3000", " ").strip()
    if len(k) > 10:
        m = re.search(r"(19|20)\d{8}", k)
        if m:
            k = m.group(0)
    if _KETTO_RE.match(k):
        return k, name
    if name and conn is not None:
        try:
            row = conn.execute(
                "SELECT horse_id_10 FROM horse_full_results WHERE REPLACE(horse_name, ' ', '') = ? AND horse_id_10 ~ '^(19|20)[0-9]{8}$' ORDER BY race_id DESC LIMIT 1",
                [name.replace(" ", "")]
            ).fetchone()
            if row and _KETTO_RE.match(str(row[0] or "")):
                return str(row[0]), name
        except Exception:
            pass
    return "", name



def s_sub(b: bytes, start_1based: int, length: int) -> str:
    return b[start_1based - 1 : start_1based - 1 + length].decode("cp932", errors="replace").strip()


def parse_signed_int(sign_str: str, val_str: str) -> int:
    if not val_str.isdigit():
        return 0
    v = int(val_str)
    return -v if sign_str == "-" else v


def ensure_tables(conn: duckdb.DuckDBPyConnection):
    try:
        conn.execute("ALTER TABLE races ADD COLUMN post_time VARCHAR")
    except Exception:
        pass
    conn.execute("""
        CREATE TABLE IF NOT EXISTS live_odds (
            race_id VARCHAR,
            horse_num INTEGER,
            win_odds DOUBLE,
            popularity INTEGER,
            updated_at TIMESTAMP,
            PRIMARY KEY (race_id, horse_num)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS live_weights (
            race_id VARCHAR,
            horse_num INTEGER,
            weight INTEGER,
            weight_diff INTEGER,
            updated_at TIMESTAMP,
            PRIMARY KEY (race_id, horse_num)
        )
    """)


def import_rt_data(target_yyyymmdd: str):
    """リアルタイム単勝オッズ(O1)と馬体重速報(WH)のみを高速更新"""
    rt_file = base_dir / "data" / "jv_rt_dump.jsonl"
    tmp_con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"), read_only=True)
    rids = [r[0] for r in tmp_con.execute(f"SELECT race_id FROM races WHERE race_id LIKE '{target_yyyymmdd}%'").fetchall()]
    tmp_con.close()
    rt_key = ",".join(rids) if rids else target_yyyymmdd
    subprocess.run([r"C:\Users\awaji\AppData\Local\Programs\Python\Python312-32\python.exe", str(base_dir / "jv_worker_32bit.py"), str(rt_file), "rt", rt_key], check=True)

    conn = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"))
    ensure_tables(conn)
    now_ts = datetime.now()
    o1_cnt, wh_cnt = 0, 0

    if rt_file.exists():
        with open(rt_file, "r", encoding="utf-8") as f:
            conn.execute("BEGIN TRANSACTION")
            for line in f:
                try:
                    b = json.loads(line).encode("cp932", errors="replace")
                except Exception:
                    continue
                rec_type = s_sub(b, 1, 2)
                if rec_type == "O1":
                    race_id = f"{s_sub(b, 12, 4)}{s_sub(b, 16, 2)}{s_sub(b, 18, 2)}{s_sub(b, 20, 2)}{s_sub(b, 26, 2)}"
                    # O1 単勝オッズ部: 44バイト目から28頭分 (各8バイト: 馬番2桁 + オッズ4桁(0.1倍単位) + 人気2桁)
                    for i in range(28):
                        pos = 44 + i * 8
                        umaban_s = s_sub(b, pos, 2)
                        odds_s = s_sub(b, pos + 2, 4)
                        pop_s = s_sub(b, pos + 6, 2)
                        if umaban_s.isdigit() and int(umaban_s) > 0 and odds_s.isdigit():
                            umaban = int(umaban_s)
                            win_odds = float(odds_s) / 10.0
                            pop = int(pop_s) if pop_s.isdigit() else 0
                            conn.execute(
                                "INSERT OR REPLACE INTO live_odds VALUES (?, ?, ?, ?, ?)",
                                (race_id, umaban, win_odds, pop, now_ts)
                            )
                            o1_cnt += 1

                elif rec_type == "WH":
                    race_id = f"{s_sub(b, 12, 4)}{s_sub(b, 16, 2)}{s_sub(b, 18, 2)}{s_sub(b, 20, 2)}{s_sub(b, 26, 2)}"
                    # WH 馬体重速報部: 36バイト目から18頭分 (各45バイト: 馬番2 + 馬名36 + 馬体重3 + 増減符号1 + 増減値3)
                    for i in range(18):
                        pos = 36 + i * 45
                        umaban_s = s_sub(b, pos, 2)
                        wt_s = s_sub(b, pos + 38, 3)
                        sgn_s = s_sub(b, pos + 41, 1)
                        diff_s = s_sub(b, pos + 42, 3)
                        if umaban_s.isdigit() and int(umaban_s) > 0 and wt_s.isdigit():
                            umaban = int(umaban_s)
                            wt = int(wt_s)
                            wdiff = parse_signed_int(sgn_s, diff_s)
                            conn.execute(
                                "INSERT OR REPLACE INTO live_weights VALUES (?, ?, ?, ?, ?)",
                                (race_id, umaban, wt, wdiff, now_ts)
                            )
                            conn.execute(
                                "UPDATE race_entries SET weight = ? WHERE race_id = ? AND horse_num = ?",
                                (wt, race_id, umaban)
                            )
                            wh_cnt += 1

    try:
        conn.execute("COMMIT")
    except Exception:
        pass
    conn.close()
    print(f"RT Updated: {o1_cnt} odds entries, {wh_cnt} weight entries for {target_yyyymmdd}.")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--rt":
        t_date = sys.argv[2] if len(sys.argv) > 2 else datetime.now().strftime("%Y%m%d")
        import_rt_data(t_date)
        return

    dump_file = base_dir / "data" / "jv_dump.jsonl"
    dump_file.parent.mkdir(parents=True, exist_ok=True)

    print("1. Launching 32-bit Python JV-Link worker...")
    jv_mode = "toku" if "--toku-only" in sys.argv else "batch"
    subprocess.run([r"C:\Users\awaji\AppData\Local\Programs\Python\Python312-32\python.exe", str(base_dir / "jv_worker_32bit.py"), str(dump_file), jv_mode], check=True)

    db_path = str(base_dir / "data" / "keiba.duckdb")
    conn = duckdb.connect(db_path)
    ensure_tables(conn)

    if "--toku-only" not in sys.argv:
        for t in ["races", "race_entries", "race_results", "m_features", "m_personality_scores"]:
            try:
                conn.execute(f"DELETE FROM {t}")
            except Exception:
                pass

    ra_count, se_count = 0, 0

    with open(dump_file, "r", encoding="utf-8") as f:
        conn.execute("BEGIN TRANSACTION")
        for line in f:
            try:
                b = json.loads(line).encode("cp932", errors="replace")
            except Exception:
                continue
            rec_type = s_sub(b, 1, 2)

            if rec_type == "RA":
                year, month, day = s_sub(b, 12, 4), s_sub(b, 16, 2), s_sub(b, 18, 2)
                jyo = s_sub(b, 20, 2)
                r_num = s_sub(b, 26, 2)
                race_name = s_sub(b, 33, 60) or f"{COURSE_MAP.get(jyo, jyo)} {int(r_num)}R"
                dist_str = s_sub(b, 698, 4)
                track_cd = s_sub(b, 706, 2)
                hhmm = s_sub(b, 874, 4)
                post_time = f"{hhmm[:2]}:{hhmm[2:]}" if len(hhmm) == 4 and hhmm.isdigit() else ""
                surface = "Dirt" if track_cd.startswith("2") else "Turf"
                dist = int(dist_str) if dist_str.isdigit() else 1600
                race_id = f"{year}{month}{day}{jyo}{r_num}"
                date_str = f"{year}-{month}-{day}"
                course_name = COURSE_MAP.get(jyo, jyo)

                conn.execute(
                    "INSERT OR REPLACE INTO races (race_id, date, course, distance, surface, race_class, post_time) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (race_id, date_str, course_name, dist, surface, race_name, post_time)
                )
                ra_count += 1

            elif rec_type == "TK":
                ymd = s_sub(b, 12, 8)
                jyo = s_sub(b, 20, 2)
                r_num = s_sub(b, 26, 2)
                race_id = f"{ymd}{jyo}{r_num}"
                if len(race_id) != 12 or not race_id.isdigit():
                    continue
                r_date = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
                course = COURSE_MAP.get(jyo, jyo)
                r_title = s_sub(b, 33, 60) or s_sub(b, 93, 20) or "重賞特別登録"
                kyori_s = s_sub(b, 232, 4)
                track_cd = s_sub(b, 236, 2)
                dist = int(kyori_s) if kyori_s.isdigit() else 1600
                surf = "Dirt" if track_cd.startswith("2") else "Turf"

                exists_ra = conn.execute("SELECT COUNT(*) FROM race_entries WHERE race_id = ? AND bracket_num > 0", [race_id]).fetchone()[0]
                if exists_ra == 0:
                    conn.execute(
                        "INSERT OR REPLACE INTO races (race_id, date, course, distance, surface, race_class, post_time) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (race_id, r_date, course, dist, surf, r_title, "15:30")
                    )
                    if len(b) >= 358:
                        pos_ptr = 304
                        seq_no = 1
                        while pos_ptr + 53 <= len(b):
                            k_num = s_sub(b, pos_ptr + 3, 10)
                            b_mei = s_sub(b, pos_ptr + 13, 36)
                            k_norm, name_norm = _normalize_tk_ketto(k_num, b_mei, conn, ymd)
                            if not k_norm and name_norm:
                                k_alt = s_sub(b, pos_ptr + 1, 10)
                                k_norm, name_norm = _normalize_tk_ketto(k_alt, b_mei, conn, ymd)
                            if k_norm and name_norm:
                                h_lbl = f"{name_norm} ({k_norm})"
                                conn.execute(
                                    "INSERT OR REPLACE INTO race_entries (race_id, horse_id, bracket_num, horse_num, weight) VALUES (?, ?, 0, ?, 0)",
                                    (race_id, h_lbl, seq_no)
                                )
                                seq_no += 1
                            pos_ptr += 54
                    else:
                        reg_no = s_sub(b, 32, 3)
                        k_num = s_sub(b, 35, 10)
                        b_mei = s_sub(b, 45, 36)
                        if k_num.isdigit() and b_mei:
                            h_lbl = f"{b_mei} ({k_num})"
                            h_no = int(reg_no) if reg_no.isdigit() else 0
                            conn.execute(
                                "INSERT OR REPLACE INTO race_entries (race_id, horse_id, bracket_num, horse_num, weight) VALUES (?, ?, 0, ?, 0)",
                                (race_id, h_lbl, h_no)
                            )

            elif rec_type == "SE":
                year, month, day = s_sub(b, 12, 4), s_sub(b, 16, 2), s_sub(b, 18, 2)
                jyo = s_sub(b, 20, 2)
                r_num = s_sub(b, 26, 2)
                race_id = f"{year}{month}{day}{jyo}{r_num}"

                wakuban = s_sub(b, 28, 1)
                umaban = s_sub(b, 29, 2)
                ketto_num = s_sub(b, 31, 10)
                bamei = s_sub(b, 41, 36)
                bataiju = s_sub(b, 325, 3)
                zougen_fugo = s_sub(b, 328, 1)
                zougen_sa = s_sub(b, 329, 3)
                kakutei = s_sub(b, 335, 2)
                c1_s = s_sub(b, 352, 2)
                c3_s = s_sub(b, 356, 2)
                c4_s = s_sub(b, 358, 2)
                odds_str = s_sub(b, 360, 4)
                ninki_str = s_sub(b, 364, 2)
                last3f_s = s_sub(b, 391, 3)

                bracket = int(wakuban) if wakuban.isdigit() else 0
                horse_num = int(umaban) if umaban.isdigit() else 0
                weight = int(bataiju) if bataiju.isdigit() else 480
                w_diff = parse_signed_int(zougen_fugo, zougen_sa)
                c1 = int(c1_s) if c1_s.isdigit() else 0
                c3 = int(c3_s) if c3_s.isdigit() else 0
                c4 = int(c4_s) if c4_s.isdigit() else 0
                last_3f = float(last3f_s) / 10.0 if last3f_s.isdigit() else 0.0
                horse_label = f"{bamei} ({ketto_num})" if bamei else ketto_num

                conn.execute(
                    "INSERT OR REPLACE INTO race_entries (race_id, horse_id, bracket_num, horse_num, weight) VALUES (?, ?, ?, ?, ?)",
                    (race_id, horse_label, bracket, horse_num, weight)
                )

                if kakutei.isdigit() and int(kakutei) > 0:
                    odds_val = float(odds_str) / 10.0 if odds_str.isdigit() else 10.0
                    pop_val = int(ninki_str) if ninki_str.isdigit() else 5
                    conn.execute(
                        """INSERT OR REPLACE INTO race_results
                           (race_id, horse_id, finish_pos, odds, popularity, time_diff, corner1_pos, corner3_pos, corner4_pos, last_3f, weight_diff)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (race_id, horse_label, int(kakutei), odds_val, pop_val, 0.5, c1, c3, c4, last_3f, w_diff)
                    )
                se_count += 1

    conn.execute("COMMIT")
    print(f"Imported {ra_count} races and {se_count} entries into DuckDB.")

    # [auto-clean] remove stray TK records (bracket_num=0) ONLY when confirmed entries exist
    _tk_cnt = conn.execute("""
        SELECT COUNT(*) FROM race_entries e
        WHERE (e.bracket_num = 0 OR e.bracket_num IS NULL)
          AND EXISTS (SELECT 1 FROM race_entries c WHERE c.race_id = e.race_id AND c.bracket_num > 0)
    """).fetchone()[0]
    if _tk_cnt > 0:
        conn.execute("""
            DELETE FROM race_entries AS e
            WHERE (e.bracket_num = 0 OR e.bracket_num IS NULL)
              AND EXISTS (SELECT 1 FROM race_entries c WHERE c.race_id = e.race_id AND c.bracket_num > 0)
        """)
        print(f"Cleaned {_tk_cnt} stray TK/invalid rows (bracket_num=0) from confirmed races.")

    if "--toku-only" in sys.argv:
        conn.close()
        print("Fast --toku-only completed.")
        return

    sql_path = base_dir / "src" / "features" / "features_m.sql"
    if sql_path.exists():
        sql = sql_path.read_text(encoding="utf-8")
        conn.execute("DROP TABLE IF EXISTS temp_m_features")
        conn.execute(f"CREATE TABLE temp_m_features AS {sql}")
        conn.execute("""
            INSERT INTO m_features (race_id, horse_id, interval_days, career_runs, runs_in_current_prep, prev_stress_index, is_rebound_risk, unlucky_loss_score, dist_diff, is_dist_shorten, is_dist_lengthen, surface_change, class_diff)
            SELECT race_id, horse_id, interval_days, career_runs, runs_in_current_prep, prev_stress_index, is_rebound_risk, unlucky_loss_score, dist_diff, is_dist_shorten, is_dist_lengthen, surface_change, class_diff
            FROM temp_m_features
        """)
    conn.close()

    profiler = PersonalityProfiler(db_path)
    profiler.profile_all()
    print("All M-Law features & personality scores generated!")


if __name__ == "__main__":
    main()
