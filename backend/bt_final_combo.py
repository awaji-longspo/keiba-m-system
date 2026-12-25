import shutil, tempfile, duckdb
import numpy as np
import pandas as pd
from pathlib import Path

tmp = Path(tempfile.gettempdir()) / "bt_final_combo.duckdb"
shutil.copy2("data/keiba.duckdb", tmp)
con = duckdb.connect(str(tmp), read_only=True)

df = con.execute("""
    WITH field_cnt AS (
        SELECT race_id, COUNT(*) AS n_horses
        FROM race_results
        WHERE finish_pos > 0
        GROUP BY race_id
    )
    SELECT
        r.date,
        r.course,
        r.surface,
        r.distance,
        res.race_id,
        res.horse_id,
        res.finish_pos,
        res.odds AS win_odds,
        res.popularity,
        fc.n_horses,
        mf.*
    FROM race_results res
    JOIN races r ON res.race_id = r.race_id
    JOIN field_cnt fc ON res.race_id = fc.race_id
    JOIN m_features mf ON res.race_id = mf.race_id AND res.horse_id = mf.horse_id
    WHERE res.finish_pos > 0 AND res.odds > 0
    ORDER BY r.date ASC, res.race_id ASC
""").df()

con.close()
tmp.unlink(missing_ok=True)

kw_cols = [c for c in df.columns if any(k in c.lower() for k in ("ashiamari", "ashi", "shock", "pos", "gas", "stress", "fresh"))]
mask = pd.Series(False, index=df.index)
for c in kw_cols:
    if pd.api.types.is_numeric_dtype(df[c]):
        mask = mask | (df[c] > 0)
    else:
        mask = mask | df[c].astype(str).str.contains("後方脚余し|位置取りショック|ガス抜き", na=False)

sub = df[mask].drop_duplicates(subset=["race_id"], keep="first").copy()

def est_place_mult(row):
    limit = 3 if row["n_horses"] >= 8 else (2 if row["n_horses"] >= 5 else 1)
    if row["finish_pos"] > limit:
        return 0.0
    o = float(row["win_odds"])
    if o <= 1.5:
        return 1.1
    return round(max(1.1, 1.0 + (o - 1.0) * 0.27), 2)

sub["plc_mult"] = sub.apply(est_place_mult, axis=1)

good_courses = {"Sapporo", "Hakodate", "Fukushima", "Niigata", "Nakayama", "Kyoto"}

c_dist = (sub["distance"] >= 1700) & (sub["distance"] <= 2000)
c_odds = (sub["win_odds"] >= 10.0) & (sub["win_odds"] <= 79.9)
c_pop  = (sub["popularity"] <= 8)
c_crs  = sub["course"].isin(good_courses)

patterns = [
    ("A: 中距離 × 10~79.9倍 (全場)", c_dist & c_odds),
    ("B: 中距離 × 10~79.9倍 × 8人気以内", c_dist & c_odds & c_pop),
    ("C: 中距離 × 10~79.9倍 × 得意6場", c_dist & c_odds & c_crs),
    ("D: 中距離 × 10~79.9倍 × 8人気 × 得意6場", c_dist & c_odds & c_pop & c_crs),
]

print(f"\n=== 最終フィルター掛け合わせ比較（複勝100% / 1R 1,000円投資） ===")
print(f"{'フィルター条件':<38} | {'件数':>4} | {'複勝率':>6} | {'複勝ROI':>8} | {'純損益':>10} | {'最大連敗':>6}")
print("-" * 86)

for label, cond in patterns:
    g = sub[cond].copy()
    n = len(g)
    if n == 0:
        continue
    ret = g["plc_mult"] * 1000
    hits = (ret > 0).sum()
    roi = ret.sum() / (n * 1000) * 100
    prof = int(ret.sum() - n * 1000)
    max_lose = cur_lose = 0
    for r_val in ret:
        if r_val == 0:
            cur_lose += 1
            max_lose = max(max_lose, cur_lose)
        else:
            cur_lose = 0
    print(f"{label:<38} | {n:4d} | {hits/n*100:5.1f}% | {roi:7.1f}% | {prof:+9,d}円 | {max_lose:4d}連敗")
