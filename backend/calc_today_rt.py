import time
import win32com.client
import duckdb

jv = win32com.client.Dispatch("JVDTLab.JVLink")
jv.JVInit("UNKNOWN")

res_map = {}   # (race_id, horse_num) -> (rank, final_win_odds)
pay_win = {}   # (race_id, horse_num) -> win_payout_yen

# 速報成績・払戻(0B12)を本日日付でオープン
rc = jv.JVRTOpen("0B12", "20261128")
print("JVRTOpen 0B12 rc =", rc)

if rc >= 0:
    while True:
        ret = jv.JVRead("", 110000, "")
        code = ret[0] if isinstance(ret, tuple) else ret
        if code == 0:
            break
        if code == -1:
            continue
        if code == -3:
            time.sleep(0.2)
            continue
        if code < 0:
            print("JVRead end/err:", code)
            break
        buff = ret[1]
        b = buff.encode("cp932", errors="replace")
        rec_type = b[0:2].decode("ascii", errors="ignore")

        if rec_type == "SE" and len(b) >= 365:
            rid = b[11:19].decode("ascii", errors="ignore") + b[19:21].decode("ascii", errors="ignore") + b[25:27].decode("ascii", errors="ignore")
            hnum_s = b[28:30].decode("ascii", errors="ignore").strip()
            rank_s = b[334:336].decode("ascii", errors="ignore").strip()
            odds_s = b[359:363].decode("ascii", errors="ignore").strip()
            if hnum_s.isdigit() and rank_s.isdigit():
                hnum = int(hnum_s)
                rank = int(rank_s)
                odds = int(odds_s) / 10.0 if odds_s.isdigit() else 0.0
                if hnum > 0 and rank > 0:
                    res_map[(rid, hnum)] = (rank, odds)

        elif rec_type == "HR" and len(b) >= 130:
            rid = b[11:19].decode("ascii", errors="ignore") + b[19:21].decode("ascii", errors="ignore") + b[25:27].decode("ascii", errors="ignore")
            # 単勝払戻（最大3枠分: 102バイト目から13バイトずつ [馬番2桁 + 払戻9桁 + 人気2桁]）
            for i in range(3):
                off = 101 + i * 13
                hn = b[off:off+2].decode("ascii", errors="ignore").strip()
                py = b[off+2:off+11].decode("ascii", errors="ignore").strip()
                if hn.isdigit() and py.isdigit() and int(hn) > 0:
                    pay_win[(rid, int(hn))] = int(py)

jv.JVClose()
print(f"取得確定レコード数: 馬別着順={len(res_map)}頭, 単勝払戻={len(pay_win)}件")

con = duckdb.connect("data/keiba.duckdb", read_only=True)
preds = con.execute("""
    SELECT p.race_id, r.course, r.race_class, p.horse_id, p.ev, p.best_roi, p.judge, p.reason, e.horse_num
    FROM predictions p
    LEFT JOIN races r ON p.race_id = r.race_id
    LEFT JOIN race_entries e ON p.race_id = e.race_id AND p.horse_id = e.horse_id
    WHERE p.race_id LIKE '20261128%'
    ORDER BY p.ev DESC
""").fetchall()
con.close()

out = [f"\n=== 本日(2026-11-28) Mの法則推奨馬 確定結果 ({len(preds)}頭) ==="]
tot_bet = 0
win_cnt = 0
plc_cnt = 0
win_ret = 0

# パターン別集計
pat_stats = {}

for rid, crs, rcls, hid, ev, roi, jdg, rsn, hnum in preds:
    hn = hnum or 0
    rk, od = res_map.get((rid, hn), (0, 0.0))
    payout = pay_win.get((rid, hn), int(od * 100) if rk == 1 else 0)
    if rk > 0:
        tot_bet += 100
    if rk == 1:
        win_cnt += 1
        win_ret += payout
    if 1 <= rk <= 3:
        plc_cnt += 1

    pat_key = rsn.split("(")[0].strip() if rsn else "その他"
    st = pat_stats.setdefault(pat_key, [0, 0, 0, 0])  # [出走数, 1着数, 3着内数, 単勝回収円]
    if rk > 0:
        st[0] += 1
        if rk == 1:
            st[1] += 1
            st[3] += payout
        if 1 <= rk <= 3:
            st[2] += 1

    mark = "🎯1着!" if rk == 1 else ("🥉好走" if 2 <= rk <= 3 else "")
    rk_s = f"{rk}着" if rk > 0 else "未取得"
    out.append(f"{mark} {rid[-4:]} {crs} {rcls} | {hn}番 {hid.split(' (')[0]} | {rk_s} (単{od:.1f}倍) | EV:{ev:.2f} | {rsn}")

rate = (win_ret / tot_bet * 100) if tot_bet else 0.0
out.append(f"\n--- 全体集計: 確定{tot_bet//100}頭中 {win_cnt}勝 / 3着内{plc_cnt}回 | 投資:{tot_bet}円 -> 単勝回収:{win_ret}円 (回収率:{rate:.1f}%) ---")
out.append("\n--- パターン別成績 ---")
for k, (n, w, p, ret_y) in sorted(pat_stats.items(), key=lambda x: -x[1][3]):
    prate = (ret_y / (n * 100) * 100) if n else 0.0
    out.append(f"・{k}: {n}戦 {w}勝 / 3着内{p}回 | 単勝回収率 {prate:.1f}% ({ret_y}円/{n*100}円)")

txt = "\n".join(out)
print(txt)