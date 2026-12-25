import json
import subprocess
import duckdb

# 1. JV-Linkから本日の速報成績(0B12)を取得
subprocess.run(["py", "-3.14", "fetch_jv_data.py", "0B12", "20261128"], check=False)

con = duckdb.connect("data/keiba.duckdb", read_only=True)

preds = con.execute("""
    SELECT p.race_id, r.course, r.race_class, p.horse_id, p.ev, p.best_roi, p.judge, p.reason, e.horse_num
    FROM predictions p
    LEFT JOIN races r ON p.race_id = r.race_id
    LEFT JOIN race_entries e ON p.race_id = e.race_id AND p.horse_id = e.horse_id
    WHERE p.race_id LIKE '20261128%'
    ORDER BY p.ev DESC
""").fetchall()

# 2. SEレコード（確定成績）およびDBのlive_oddsから着順・オッズを取得
res_map = {}
with open("data/jv_dump.jsonl", encoding="utf-8") as f:
    for line in f:
        s = json.loads(line)
        if s.startswith("SE") and s[11:19] == "20261128":
            rid = s[11:19] + s[19:21] + s[25:27]
            hnum = int(s[28:30]) if s[28:30].isdigit() else 0
            rank = int(s[334:336]) if len(s) >= 336 and s[334:336].isdigit() else 0
            odds = int(s[359:363]) / 10.0 if len(s) >= 363 and s[359:363].isdigit() else 0.0
            if hnum > 0 and rank > 0:
                res_map[(rid, hnum)] = (rank, odds)

out = [f"=== 本日(2026-11-28) Mの法則推奨馬 振り返り ({len(preds)}頭) ==="]
tot_bet = len(preds) * 100
win_ret = 0
win_cnt = 0
plc_cnt = 0

for rid, crs, rcls, hid, ev, roi, jdg, rsn, hnum in preds:
    rk, od = res_map.get((rid, hnum or 0), (0, 0.0))
    if rk == 1:
        win_cnt += 1
        win_ret += int(od * 100)
    if 1 <= rk <= 3:
        plc_cnt += 1
    rk_s = f"{rk}着" if rk > 0 else "未確定"
    out.append(f"{rid[-4:]} {crs} {rcls} | {hnum}番 {hid} | 着順:{rk_s} (単{od:.1f}倍) | EV:{ev:.2f} | 根拠:{rsn}")

rate = (win_ret / tot_bet * 100) if tot_bet else 0.0
out.append(f"--- 集計: {len(preds)}戦 {win_cnt}勝 / 3着内{plc_cnt}回 | 投資:{tot_bet}円 -> 単勝回収:{win_ret}円 (回収率:{rate:.1f}%) ---")

# 3. 明日(2026-11-29)の期待値TOP10候補
tmr = con.execute("""
    SELECT p.race_id, r.course, r.race_class, r.post_time, p.horse_id, p.ev, p.best_roi, p.reason
    FROM predictions p
    LEFT JOIN races r ON p.race_id = r.race_id
    WHERE p.race_id LIKE '20261129%'
    ORDER BY p.ev DESC
    LIMIT 10
""").fetchall()

out.append("\n=== 明日(2026-11-29) Mの法則 期待値TOP10候補 ===")
for rid, crs, rcls, pt, hid, ev, roi, rsn in tmr:
    out.append(f"{pt} {crs}{int(rid[-2:])}R {rcls} | {hid} | 想定EV:{ev:.2f} (ROI:{roi:.1f}%) | {rsn}")

con.close()
txt = "\n".join(out)
print(txt)