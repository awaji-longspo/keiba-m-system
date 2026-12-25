import json, subprocess, pathlib, duckdb

BASE_DIR = pathlib.Path("backend")
HIST_FILE = BASE_DIR / "data" / "jv_history10.jsonl"
DB_PATH = BASE_DIR / "data" / "keiba.duckdb"

COURSE_MAP = {
    "01": "Sapporo", "02": "Hakodate", "03": "Fukushima", "04": "Niigata",
    "05": "Tokyo", "06": "Nakayama", "07": "Chukyo", "08": "Kyoto",
    "09": "Hanshin", "10": "Kokura"
}

def s_sub(b: bytes, start_1based: int, length: int) -> str:
    return b[start_1based - 1 : start_1based - 1 + length].decode("cp932", errors="replace").strip()

def fmt_yen(s: str) -> str:
    return f"{int(s):,}円" if s.isdigit() and int(s) > 0 else "-"

def main():
    print("1. Fetching 10-year JRA-VAN history (DIFF + RACE) via 32-bit worker...")
    subprocess.run(
        ["py", "-3.12-32", str(BASE_DIR / "jv_worker_32bit.py"), str(HIST_FILE), "history10", "20160101000000"],
        check=True
    )

    print("2. Parsing RA / SE / HR / UM / BT records...")
    bt_map = {}      # breeding_num -> keito_name
    um_raw = {}      # horse_id_10 -> (sire_name, sire_bnum, bms_name, bms_bnum)
    races_rows = {}
    lap_rows = {}
    se_rows = {}
    sw_rows = {}
    hr_rows = {}

    with HIST_FILE.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line.strip():
                continue
            raw = json.loads(line)
            if not isinstance(raw, str):
                continue
            b = raw.encode("cp932", errors="replace")
            rt = s_sub(b, 1, 2)

            if rt == "BT":
                # BT 系統情報: 12バイト目から繁殖登録番号(10桁) or 系統ID, 31バイト目から系統名
                bnum = s_sub(b, 12, 10)
                kname = s_sub(b, 31, 30).replace("\u3000", " ").strip()
                if bnum and kname:
                    bt_map[bnum] = kname

            elif rt == "UM":
                # UM 競走馬マスタ: 12バイト目から血統登録番号(10桁)
                # 3代血統部: 205バイト目から各46バイト(繁殖登録番号10桁 + 馬名36バイト) × 14頭
                # [0]=父(205), [1]=母(251), [2]=父父(297), [3]=父母(343), [4]=母父(389)
                hid10 = s_sub(b, 12, 10)
                if len(hid10) == 10 and hid10.isdigit():
                    sire_bnum = s_sub(b, 203, 10)
                    sire_name = s_sub(b, 213, 36).replace("\u3000", " ").strip()
                    bms_bnum = s_sub(b, 387, 10)
                    bms_name = s_sub(b, 397, 36).replace("\u3000", " ").strip()
                    if sire_name or bms_name:
                        um_raw[hid10] = (sire_name, sire_bnum, bms_name, bms_bnum)

            elif rt == "RA":
                year, month, day = s_sub(b, 12, 4), s_sub(b, 16, 2), s_sub(b, 18, 2)
                jyo = s_sub(b, 20, 2)
                r_num = s_sub(b, 26, 2)
                if not (year.isdigit() and jyo.isdigit() and r_num.isdigit()):
                    continue
                race_id = f"{year}{month}{day}{jyo}{r_num}"
                date_str = f"{year}-{month}-{day}"
                course_name = COURSE_MAP.get(jyo, jyo)
                rname = s_sub(b, 33, 60).replace("\u3000", " ").strip() or f"{course_name} {int(r_num)}R"
                grade = s_sub(b, 615, 1)
                jyoken = s_sub(b, 618, 3)
                dist_s = s_sub(b, 698, 4)
                track_cd = s_sub(b, 706, 2)
                hhmm = s_sub(b, 874, 4)
                post_time = f"{hhmm[:2]}:{hhmm[2:]}" if len(hhmm) == 4 and hhmm.isdigit() else ""
                surface = "Dirt" if track_cd.startswith("2") else "Turf"
                dist = int(dist_s) if dist_s.isdigit() else 1600

                baba_t = s_sub(b, 887, 1)
                baba_d = s_sub(b, 888, 1)
                baba_cd = baba_d if track_cd.startswith("2") else baba_t
                baba_str = {"1": "良", "2": "稍重", "3": "重", "4": "不良"}.get(baba_cd, "良")

                laps = []
                for idx in range(25):
                    off = 891 + idx * 3
                    if off + 2 <= len(b):
                        v = s_sub(b, off, 3)
                        if v.isdigit() and 90 <= int(v) <= 200:
                            laps.append(round(int(v) / 10.0, 1))
                        elif v == "000":
                            break

                f3 = round(sum(laps[:3]), 1) if len(laps) >= 3 else 0.0
                f5 = round(sum(laps[:5]), 1) if len(laps) >= 5 else 0.0
                b5 = round(sum(laps[-5:]), 1) if len(laps) >= 5 else 0.0
                b3 = round(sum(laps[-3:]), 1) if len(laps) >= 3 else 0.0

                is_2win_plus = 1
                if jyoken in ("701", "703", "005") or any(k in rname for k in ("新馬", "未勝利", "1勝")):
                    is_2win_plus = 0

                races_rows[race_id] = (race_id, date_str, course_name, dist, surface, rname, post_time)
                if race_id not in lap_rows or f3 > 0:
                    lap_rows[race_id] = (race_id, rname, grade, jyoken, is_2win_plus, baba_str, json.dumps(laps), f3, f5, b5, b3)

            elif rt == "SE":
                year, month, day = s_sub(b, 12, 4), s_sub(b, 16, 2), s_sub(b, 18, 2)
                jyo = s_sub(b, 20, 2)
                r_num = s_sub(b, 26, 2)
                if not (year.isdigit() and jyo.isdigit() and r_num.isdigit()):
                    continue
                race_id = f"{year}{month}{day}{jyo}{r_num}"
                hid10 = s_sub(b, 31, 10)
                if not hid10:
                    continue
                hname = s_sub(b, 41, 36).replace("\u3000", " ").strip()
                sex_cd = s_sub(b, 79, 1)
                age_s = s_sub(b, 81, 2)
                sex_age = f"{ {'1':'牡','2':'牝','3':'セ'}.get(sex_cd, '') }{int(age_s) if age_s.isdigit() else ''}"
                jockey = s_sub(b, 307, 8).replace("\u3000", " ").strip()
                pos_s = s_sub(b, 335, 2)
                time_s = s_sub(b, 339, 4)
                c1_s = s_sub(b, 352, 2)
                c2_s = s_sub(b, 354, 2)
                c3_s = s_sub(b, 356, 2)
                c4_s = s_sub(b, 358, 2)
                odds_s = s_sub(b, 360, 4)
                pop_s = s_sub(b, 364, 2)
                l3_s = s_sub(b, 391, 3)

                fin_pos = int(pos_s) if pos_s.isdigit() else 0
                if fin_pos <= 0:
                    continue
                fin_sec = 0.0
                if len(time_s) == 4 and time_s.isdigit() and int(time_s) > 0:
                    fin_sec = round(int(time_s[0]) * 60 + int(time_s[1:3]) + int(time_s[3]) / 10.0, 1)

                se_rows[(race_id, hid10)] = (
                    race_id, hid10, hname, sex_age, jockey, fin_pos, fin_sec,
                    int(c1_s) if c1_s.isdigit() else 0,
                    int(c2_s) if c2_s.isdigit() else 0,
                    int(c3_s) if c3_s.isdigit() else 0,
                    int(c4_s) if c4_s.isdigit() else 0,
                    round(int(odds_s) / 10.0, 1) if odds_s.isdigit() else 0.0,
                    int(pop_s) if pop_s.isdigit() else 0,
                    round(int(l3_s) / 10.0, 1) if l3_s.isdigit() else 0.0,
                )
                w_s = s_sub(b, 325, 3)
                ws_s = s_sub(b, 328, 1)
                wd_s = s_sub(b, 329, 3)
                w_val = int(w_s) if w_s.isdigit() and 300 <= int(w_s) <= 700 else None
                wd_val = None
                if wd_s.isdigit():
                    wd_val = int(wd_s)
                    if ws_s == "-":
                        wd_val = -wd_val
                if w_val is not None:
                    sw_rows[(race_id, hid10)] = (race_id, hid10, w_val, wd_val)

            elif rt == "HR":
                year, month, day = s_sub(b, 12, 4), s_sub(b, 16, 2), s_sub(b, 18, 2)
                jyo = s_sub(b, 20, 2)
                r_num = s_sub(b, 26, 2)
                if not (r_num.isdigit() and 1 <= int(r_num) <= 12):
                    continue
                race_id = f"{year}{month}{day}{jyo}{r_num}"
                # HR 実ダンプ実証済み公式オフセット (1-based, 金額は9桁1円単位)
                win_p = fmt_yen(s_sub(b, 105, 9))
                plc_1 = fmt_yen(s_sub(b, 144, 9))
                plc_2 = fmt_yen(s_sub(b, 157, 9))
                plc_3 = fmt_yen(s_sub(b, 170, 9))
                plc_p = " / ".join([x for x in (plc_1, plc_2, plc_3) if x != "-"]) or "-"
                qui_p = fmt_yen(s_sub(b, 250, 9))
                exa_p = fmt_yen(s_sub(b, 458, 9))
                tri_p = fmt_yen(s_sub(b, 556, 9))
                trf_p = fmt_yen(s_sub(b, 610, 9))
                hr_rows[race_id] = (race_id, win_p, plc_p, qui_p, exa_p, tri_p, trf_p)

    print(f"[PARSED] races={len(races_rows)}, laps={len(lap_rows)}, results={len(se_rows)}, payouts={len(hr_rows)}, pedigree={len(um_raw)}, keito={len(bt_map)}")

    con = duckdb.connect(str(DB_PATH))
    if races_rows:
        con.executemany("INSERT OR IGNORE INTO races (race_id, date, course, distance, surface, race_class, post_time) VALUES (?, ?, ?, ?, ?, ?, ?)", list(races_rows.values()))
    if lap_rows:
        con.executemany("INSERT OR REPLACE INTO race_lap_details VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(lap_rows.values()))
    if se_rows:
        con.executemany("INSERT OR REPLACE INTO horse_full_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(se_rows.values()))
    if sw_rows:
        con.execute("CREATE TABLE IF NOT EXISTS horse_weights_history (race_id VARCHAR, horse_id_10 VARCHAR, weight INTEGER, weight_diff INTEGER, PRIMARY KEY (race_id, horse_id_10))")
        con.executemany("INSERT OR REPLACE INTO horse_weights_history VALUES (?, ?, ?, ?)", list(sw_rows.values()))
        print(f"[DB] horse_weights_history 保存件数: {len(sw_rows)} 件")
    if hr_rows:
        con.executemany("INSERT OR REPLACE INTO race_payouts VALUES (?, ?, ?, ?, ?, ?, ?)", list(hr_rows.values()))
    if um_raw:
        ped_rows = []
        for hid10, (sname, sbnum, bname, bbnum) in um_raw.items():
            sline = bt_map.get(sbnum, "-")
            bline = bt_map.get(bbnum, "-")
            ped_rows.append((hid10, sname or "未登録", sline, bname or "未登録", bline))
        con.executemany("INSERT OR REPLACE INTO horse_pedigree VALUES (?, ?, ?, ?, ?)", ped_rows)

    cc_cnt = con.execute("SELECT COUNT(*) FROM races WHERE race_class LIKE '%チャンピオンズ%'").fetchone()[0]
    valz_cnt = con.execute("SELECT COUNT(*) FROM horse_full_results WHERE horse_id_10 = '2019102437'").fetchone()[0]
    print(f"[DB VERIFIED] チャンピオンズC過去開催数={cc_cnt}件 / ヴァルツァーシャル総戦績={valz_cnt}戦")
    con.close()

if __name__ == "__main__":
    main()
