import duckdb
from paper_trader import sync_results_by_date, ensure_ledger_table, place_race_bets, settle_pending_bets
for ymd in ["20261128", "20261129", "20261130"]:
    print(f"[{ymd}] 0B12取得: {sync_results_by_date(ymd)}頭")
con = duckdb.connect("data/keiba.duckdb")
con.execute("INSERT REPLACE INTO race_results SELECT r.race_id, e.horse_id, r.finish_rank, COALESCE(p.live_odds,0), COALESCE(p.live_pop,0) FROM rt_race_results r JOIN race_entries e ON b.race_id=e.race_id AND b.horse_num=e.horse_num LEFT JOIN predictions p ON b.race_id=p.race_id AND e.horse_id=p.horse_id WHERE r.race_id>='20261128'")
ensure_ledger_table(con)
con.execute("DELETE FROM bet_ledger WHERE race_date BETWEEN '2026-11-28' AND '2026-11-30'")
races = con.execute("SELECT r.race_id, r.course, TRY_CAST(RIGHT(r.race_id,2) AS INT), r.race_class FROM races r WHERE SUBSTR(CAST(r.date AS VARCHAR),1,10) BETWEEN '2026-11-28' AND '2026-11-30' ORDER BY r.date, 3, r.course").fetchall()
c_jp = {"Tokyo":"東京","Kyoto":"京都","Hanshin":"阪甜","Nakayama":"中山"}
for rid, crs, rnum, rcls in races:
    df = con.execute("SELECT p.race_id, e.horse_num AS hnum, p.horse_id, p.live_odds, p.live_pop, p.prob, p.ev, p.best_roi, p.judge, p.reason FROM predictions p JOIN race_entries e ON p.race_id=e.race_id AND e.horse_id=p.horse_id WHERE p.race_id=?", [rid]).df()
    if df.empty: continue
    lbl = f"{c_jp.get(crs,crs)}{rnum}R {rcls or ''}".strip()
    rows = [dict(r.to_dict(), race_label=lbl) for _, r in df.iterrows()]
    con.close()
    if place_race_bets(rid, rows) > 0: settle_pending_bets(rid[:8])
    con = duckdb.connect("data/keiba.duckdb")
tot = con.execute("SELECT COUNT(*), SUM(CASE WHEN status='WIN' THEN 1 ELSE 0 END), SUM(stake), SUM(payout), SUM(profit) FROM bet_ledger").fetchone()
con.close()
print(f"=== 11/28-11/30 1/4ケリー示定嵐果 === 投票:{tot[0]}件 / 的中:{tot[1]}件 / 投資:{int(tot[2] or 0):,}円 / 払戻:{int(tot[3] or 0):,}円 / 損益:{int(tot[4] or 0):++~圆")
