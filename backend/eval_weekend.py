import json, re, subprocess
from pathlib import Path
import duckdb, pandas as pd

base_dir = Path(__file__).resolve().parent

def s_sub(b, s, l):
    return b[s-1:s-1+l].decode("cp932", errors="replace").strip()

def main():
    dump_file = base_dir / "data" / "jv_dump.jsonl"
    if not dump_file.exists():
        w = str(base_dir / "jv_worker_32bit.py")
        subprocess.run(["py", "-3.14-32", w, str(dump_file)], check=True)
    con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"))
    con.execute("""CREATE TABLE IF NOT EXISTS horse_rebound_memory (
        horse_id VARCHAR PRIMARY KEY, last_race_id VARCHAR,
        last_date VARCHAR, last_course VARCHAR, last_race_num INTEGER,
        last_pop INTEGER, last_odds DOUBLE, last_fin INTEGER,
        last_wdiff INTEGER, fail_type VARCHAR,
        unlock_condition VARCHAR, is_danger_next INTEGER)""")
    cmap = {"01":"札幌","02":"函館","03":"福島","04":"新潟","05":"東京",
            "06":"中山","07":"中京","08":"京都","09":"阪神","10":"小倉"}
    con.execute("DELETE FROM race_results WHERE finish_pos > 18 OR popularity > 18")
    with open(dump_file, "r", encoding="utf-8") as f:
        for line in f:
            b = json.loads(line).encode("cp932", errors="replace")
            if s_sub(b, 1, 2) != "SE": continue
            jyo = s_sub(b, 20, 2)
            if jyo not in cmap: continue
            yr, md, r_num = s_sub(b, 12, 4), s_sub(b, 16, 4), s_sub(b, 26, 2)
            ketto = s_sub(b, 31, 10)
            bamei = s_sub(b, 41, 36).replace("\u3000", "").strip()
            ks, ps = s_sub(b, 335, 2), s_sub(b, 364, 2)
            if not (yr.isdigit() and md.isdigit() and r_num.isdigit()): continue
            if not (ketto.isdigit() and ks.isdigit() and ps.isdigit()): continue
            if "?" in bamei: continue
            fin, pop = int(ks), int(ps)
            if not (1 <= fin <= 18 and 1 <= pop <= 18): continue
            rid = f"{yr}{md}{jyo}{r_num}"
            dstr = f"{yr}-{md[:2]}-{md[2:]}"
            con.execute(
                "INSERT OR IGNORE INTO races (race_id, date, course, distance) VALUES (?, ?, ?, 1600)",
                (rid, dstr, cmap[jyo]))
            mw = re.search(r'([+-])(\d{1,3})', s_sub(b, 326, 7))
            wd = int(f"{mw.group(1)}{mw.group(2)}") if mw else 0
            c2 = int(s_sub(b, 354, 2)) if s_sub(b, 354, 2).isdigit() else 0
            c3 = int(s_sub(b, 356, 2)) if s_sub(b, 356, 2).isdigit() else 0
            c4 = int(s_sub(b, 358, 2)) if s_sub(b, 358, 2).isdigit() else 0
            od = float(s_sub(b, 360, 4)) / 10.0 if s_sub(b, 360, 4).isdigit() else 0.0
            l3 = float(s_sub(b, 391, 3)) / 10.0 if s_sub(b, 391, 3).isdigit() else 0.0
            con.execute(
                """INSERT OR REPLACE INTO race_results
                (race_id, horse_id, finish_pos, odds, popularity, time_diff,
                 corner3_pos, corner4_pos, last_3f, weight_diff)
                VALUES (?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?)""",
                (rid, f"{bamei} ({ketto})", fin, od, pop, c3 if c3 > 0 else c2, c4, l3, wd))
    tdates = [r[0] for r in con.execute("""
        SELECT DISTINCT r.date FROM races r
        JOIN race_results res ON r.race_id = res.race_id
        WHERE r.race_id NOT LIKE 'HIST_%' AND res.finish_pos > 0
        ORDER BY r.date DESC LIMIT 3""").fetchall()]
    if not tdates: con.close(); return
    dlist = ", ".join([f"'{d}'" for d in tdates])
    df = con.execute(f"""
        WITH m3 AS (
            SELECT race_id, MIN(CASE WHEN last_3f > 0 THEN last_3f ELSE 99.9 END) AS b3
            FROM race_results GROUP BY race_id),
        ps AS (
            SELECT horse_id, AVG(CASE WHEN corner3_pos > 0 THEN corner3_pos END) AS ap,
                   COUNT(*) AS rc FROM race_results GROUP BY horse_id)
        SELECT r.race_id, r.date, r.course, COALESCE(r.distance, 0) AS distance, CAST(RIGHT(r.race_id, 2) AS INT) AS rnum,
               res.horse_id, res.finish_pos, res.popularity, res.odds,
               res.corner3_pos, res.corner4_pos, res.last_3f, res.weight_diff,
               ROUND(res.last_3f - m.b3, 2) AS d3f,
               ROUND(COALESCE(ps.ap, res.corner3_pos), 1) AS ap, COALESCE(ps.rc, 1) AS rc
        FROM race_results res JOIN races r ON res.race_id = r.race_id
        JOIN m3 m ON res.race_id = m.race_id
        LEFT JOIN ps ON res.horse_id = ps.horse_id
        WHERE r.date IN ({dlist}) AND res.finish_pos >= 1
        ORDER BY r.date ASC, r.race_id ASC""").df()
    gems = []
    for _, r in df.iterrows():
        pop, od, fin = int(r["popularity"]), float(r["odds"]), int(r["finish_pos"])
        wd, c3, c4 = int(r["weight_diff"]), int(r["corner3_pos"]), int(r["corner4_pos"])
        ap, rc, d3f, hid = float(r["ap"]), int(r["rc"]), float(r["d3f"]), str(r["horse_id"])
        if fin <= 3:
            con.execute("DELETE FROM horse_rebound_memory WHERE horse_id = ?", [hid])
            continue
        if fin < 6: continue
        if 1 <= pop <= 3 and 0 < od <= 6.9:
            if rc >= 2 and ap >= 8.5 and 0 < c3 <= 4:
                ft, ul, dg, sc = "POS_SHOCK", "差し戻し・距離延長で巻き返し", 0, 1.65
                rs = f"①位置取りショック({pop}人気/{od:.1f}倍→{fin}着, 通過{c3}→{c4})"
            elif c4 >= 8 and r["last_3f"] > 0 and d3f <= 0.4:
                ft, ul, dg, sc = "TRAFFIC_LOSS", "外枠・直線長いコースで脚余し解放", 0, 1.55
                rs = f"②物理的ロス・脚余し({pop}人気/{od:.1f}倍→{fin}着, 上がり差+{d3f}s)"
            elif wd <= -10:
                ft, ul, dg, sc = "WEIGHT_DROP", "次走馬体重+4kg以上回復で買い", 0, 1.45
                rs = f"③大幅馬体減({pop}人気/{od:.1f}倍→{fin}着, {wd:+d}kg)"
            elif int(r.get("distance", 0) or 0) >= 2500:
                ft, ul, dg, sc = "LONG_EXCUSE", "適正距離（中距離）戻りで巻き返し", 0, 1.30
                rs = f"④長距離適性外救済({pop}人気/{od:.1f}倍→{fin}着, {int(r['distance'])}m)"
            else:
                ft, ul, dg, sc = "TRUE_LOSS", "有利位置・適正体重で完敗（次走も危険）", 1, 0.50
                rs = f"⚠️④危険な実力負け({pop}人気/{od:.1f}倍→{fin}着, 言い訳なし)"
            con.execute("INSERT OR REPLACE INTO horse_rebound_memory VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        [hid, str(r["race_id"]), str(r["date"])[:10], str(r["course"]),
                         int(r["rnum"]), pop, od, fin, wd, ft, ul, dg])
            gems.append({"date": str(r["date"])[:10], "course": r["course"],
                         "race_num": int(r["rnum"]), "horse_id": hid,
                         "finish_pos": fin, "popularity": pop,
                         "corner_flow": f"{c3}→{c4}", "last_3f": float(r["last_3f"]),
                         "weight_diff": wd, "reason": f"{rs}｜解放条件:{ul}", "ev_score": sc})
        elif 4 <= pop <= 9 and 7.0 <= od <= 39.9:
            tags, eb = [], 0.0
            if rc >= 2 and ap >= 9.0 and 0 < c3 <= 4:
                tags.append("差し馬先行ショック"); eb += 0.70
            if rc >= 2 and 0 < ap <= 4.5 and c3 >= 8:
                tags.append("逃げ先行控えガス抜き"); eb += 0.65
            if c4 >= 9 and r["last_3f"] > 0 and d3f <= 0.3:
                tags.append(f"後方脚余し(上がり差+{d3f}s)"); eb += 0.55
            if tags:
                gems.append({"date": str(r["date"])[:10], "course": r["course"],
                             "race_num": int(r["rnum"]), "horse_id": hid,
                             "finish_pos": fin, "popularity": pop,
                             "corner_flow": f"{c3}→{c4}", "last_3f": float(r["last_3f"]),
                             "weight_diff": wd, "reason": " / ".join(tags), "ev_score": round(eb, 2)})
    con.execute("DROP TABLE IF EXISTS next_race_targets")
    if gems:
        gdf = pd.DataFrame(gems).sort_values(["ev_score", "popularity"], ascending=[False, True])
        con.execute("CREATE TABLE next_race_targets AS SELECT * FROM gdf")
        print(f"厳選抽出: {len(gdf)}頭")
        cols = ["date", "course", "race_num", "horse_id", "finish_pos", "popularity", "weight_diff", "reason"]
        print(gdf.head(15)[cols].to_string(index=False))
    con.close()

if __name__ == "__main__": main()
