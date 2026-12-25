import shutil, tempfile, duckdb
from pathlib import Path

tmp = Path(tempfile.gettempdir()) / "bt_surface_tmp.duckdb"
shutil.copy2("data/keiba.duckdb", tmp)
con = duckdb.connect(str(tmp), read_only=True)

rcols = [c[1] for c in con.execute("PRAGMA table_info('races')").fetchall()]
ecols = [c[1] for c in con.execute("PRAGMA table_info('race_entries')").fetchall()]
print("races:", rcols)
print("entries:", ecols)

# 確定着順・オッズ列を自動判定して芝⇔ダート替わりROIを集計
rank_col = next((c for c in ("finish_rank", "rank", "order_of_finish", "result_rank") if c in ecols), None)
odds_col = next((c for c in ("win_odds", "odds", "final_odds") if c in ecols), None)
pop_col = next((c for c in ("popularity", "pop") if c in ecols), None)
wt_col = next((c for c in ("weight", "horse_weight") if c in ecols), None)

if rank_col and odds_col:
    df = con.execute(f"""
        WITH base AS (
            SELECT
                e.horse_id,
                r.race_id,
                r.date,
                r.surface,
                r.distance,
                e.{rank_col} AS rk,
                e.{odds_col} AS odds,
                {f'e.{pop_col}' if pop_col else '0'} AS pop,
                {f'e.{wt_col}' if wt_col else '0'} AS wt,
                LAG(r.surface) OVER (PARTITION BY e.horse_id ORDER BY r.date, r.race_id) AS prev_surface,
                LAG(r.distance) OVER (PARTITION BY e.horse_id ORDER BY r.date, r.race_id) AS prev_dist,
                LAG(e.{rank_col}) OVER (PARTITION BY e.horse_id ORDER BY r.date, r.race_id) AS prev_rk,
                LAG({f'e.{pop_col}' if pop_col else '0'}) OVER (PARTITION BY e.horse_id ORDER BY r.date, r.race_id) AS prev_pop
            FROM race_entries e
            JOIN races r ON e.race_id = r.race_id
            WHERE e.{rank_col} IS NOT NULL AND e.{rank_col} > 0 AND e.{odds_col} > 0
        )
        SELECT * FROM base WHERE prev_surface IS NOT NULL AND surface <> prev_surface
    """).df()

    def stats(sub, label):
        n = len(sub)
        if n == 0:
            return
        wins = (sub["rk"] == 1).sum()
        ret = sub.loc[sub["rk"] == 1, "odds"].sum() * 100
        roi = ret / (n * 100) * 100
        print(f"{label:<36} | 件数:{n:5d} | 勝率:{wins/n*100:5.1f}% | 単勝ROI:{roi:6.1f}%")

    print("\n=== 【芝 → ダート替わりショック】条件別バックテスト ===")
    t2d = df[(df["prev_surface"] == "Turf") & (df["surface"] == "Dirt")]
    stats(t2d, "1. 芝→ダート（全体）")
    stats(t2d[t2d["prev_rk"] >= 6], "2. 芝→ダート × 前走6着以下(ストレス抜)")
    stats(t2d[(t2d["prev_pop"] > 0) & (t2d["prev_pop"] <= 4) & (t2d["prev_rk"] >= 5)], "3. 芝→ダート × 前走4人気以内凡走")
    stats(t2d[t2d["wt"] >= 480], "4. 芝→ダート × 馬体重480kg以上")
    stats(t2d[t2d["distance"] < t2d["prev_dist"]], "5. 芝→ダート × 距離短縮")

    print("\n=== 【ダート → 芝替わりショック】条件別バックテスト ===")
    d2t = df[(df["prev_surface"] == "Dirt") & (df["surface"] == "Turf")]
    stats(d2t, "1. ダート→芝（全体）")
    stats(d2t[d2t["prev_rk"] >= 6], "2. ダート→芝 × 前走6着以下(砂被り解放)")
    stats(d2t[(d2t["prev_pop"] > 0) & (d2t["prev_pop"] <= 4) & (d2t["prev_rk"] >= 5)], "3. ダート→芝 × 前走4人気以内凡走")
    stats(d2t[d2t["wt"] <= 470], "4. ダート→芝 × 軽量馬(470kg以下)")
    stats(d2t[d2t["distance"] > t2d["prev_dist"]], "5. ダート→芝 × 距離延長")

con.close()
tmp.unlink(missing_ok=True)
