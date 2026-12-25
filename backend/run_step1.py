import duckdb, traceback
from paper_trader import sync_results_by_date, ensure_ledger_table, place_race_bets, settle_pending_bets

try:
    for ymd in ["20261128", "20261129", "20261130"]:
        cnt = sync_results_by_date(ymd)
        print(f"[{ymd}] 0B12取得: {cnt}頭")

    con = duckdb.connect("data/keiba.duckdb")
    print("rt_race_results件数:", con.execute("SELECT COUNT(*) FROM rt_race_results WHERE race_id >= '20261128'").fetchone()[0])
    con.execute("""
        INSERT OR IGNORE INTO race_results (race_id, horse_id, finish_rank, win_odds, popularity)
        SELECT r.race_id, e.horse_id, r.finish_rank, COALESCE(p.live_odds, 0.0), COALESCE(p.live_pop, 0)
        FROM rt_race_results r
        JOIN race_entries e ON r.race_id = e.race_id AND r.horse_num = e.horse_num
        LEFT JOIN predictions p ON r.race_id = p.race_id AND e.horse_id = p.horse_id
        WHERE r.race_id >= '20261128'
    """)
    print("race_results補完後:", con.execute("SELECT SUBSTR(race_id,1,8), COUNT(*) FROM race_results WHERE race_id >= '20261128' GROUP BY 1 ORDER BY 1").fetchall())

    ensure_ledger_table(con)
    con.execute("DELETE FROM bet_ledger WHERE race_date BETWEEN '2026-11-28' AND '2026-11-30'")
    races = con.execute("""
        SELECT r.race_id, r.date, r.course, TRY_CAST(RIGHT(r.race_id,2) AS INT), r.race_class
        FROM races r WHERE SUBSTR(CAST(r.date AS VARCHAR),1,10) BETWEEN '2026-11-28' AND '2026-11-30'
        ORDER BY r.date ASC, TRY_CAST(RIGHT(r.race_id,2) AS INT) ASC, r.course ASC
    """).fetchall()
    c_jp = {"Tokyo":"東京","Kyoto":"京都","Hanshin":"阪神","Nakayama":"中山"}
    for rid, dt, crs, rnum, rcls in races:
        df = con.execute("""
            SELECT p.race_id, e.horse_num AS hnum, p.horse_id, p.live_odds, p.live_pop, p.prob, p.ev, p.best_roi, p.judge, p.reason
            FROM predictions p JOIN race_entries e ON p.race_id = e.race_id AND p.horse_id = e.horse_id
            WHERE p.race_id = ?
        """, [rid]).df()
        if df.empty: continue
        lbl = f"{c_jp.get(crs,crs)}{rnum}R {rcls or ''}".strip()
        rows = [dict(r.to_dict(), race_label=lbl) for _, r in df.iterrows()]
        con.close()
        if place_race_bets(rid, rows) > 0:
            settle_pending_bets(rid[:8])
        con = duckdb.connect("data/keiba.duckdb")

    tot = con.execute("SELECT COUNT(*), SUM(CASE WHEN status='WIN' THEN 1 ELSE 0 END), SUM(stake), SUM(payout), SUM(profit) FROM bet_ledger").fetchone()
    con.close()
    print(f"=== 11/28-11/30 1/4ケリー確定結果 === 投票:{tot[0]}件 / 的中:{tot[1]}件 / 投資:{int(tot[2] or 0):,}円 / 払戻:{int(tot[3] or 0):,}円 / 損益:{int(tot[4] or 0):+,}円")
except Exception:
    traceback.print_exc()
