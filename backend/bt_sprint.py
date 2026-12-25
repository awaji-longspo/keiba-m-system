import shutil, tempfile, duckdb
import numpy as np
import pandas as pd
from pathlib import Path

tmp = Path(tempfile.gettempdir()) / "bt_sprint.duckdb"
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
        r.date, r.course, r.surface, r.distance,
        res.race_id, res.horse_id, res.finish_pos,
        res.odds AS win_odds, res.popularity,
        e.bracket_num, e.horse_num,
        fc.n_horses, mf.*
    FROM race_results res
    JOIN races r ON res.race_id = r.race_id
    JOIN race_entries e ON res.race_id = e.race_id AND res.horse_id = e.horse_id
    JOIN field_cnt fc ON res.race_id = fc.race_id
    JOIN m_features mf ON res.race_id = mf.race_id AND res.horse_id = mf.horse_id
    WHERE res.finish_pos > 0 AND res.odds > 0 AND r.distance <= 1600
    ORDER BY r.date ASC, res.race_id ASC
""").df()

con.close()
tmp.unlink(missing_ok=True)

def est_place_mult(row):
    limit = 3 if row["n_horses"] >= 8 else (2 if row["n_horses"] >= 5 else 1)
    if row["finish_pos"] > limit:
        return 0.0
    o = float(row["win_odds"])
    if o <= 1.5:
        return 1.1
    return round(max(1.1, 1.0 + (o - 1.0) * 0.27), 2)

df["plc_mult"] = df.apply(est_place_mult, axis=1)

# 数値系・フラグ系特徴量列をすべてチェックして短距離(~1600m)で複勝ROIが高い条件を探索
num_cols = [c for c in df.select_dtypes(include=[np.number]).columns
            if c not in ("finish_pos", "win_odds", "popularity", "bracket_num", "horse_num", "n_horses", "distance", "plc_mult")]

print(f"=== 短距離〜マイル(1600m以下) 特徴量別 複勝ROIランキング（単勝5.0〜29.9倍） ===")
sub_mid = df[(df["win_odds"] >= 5.0) & (df["win_odds"] <= 29.9)].copy()

results = []
for c in num_cols:
    g = sub_mid[sub_mid[c] > 0].drop_duplicates(subset=["race_id"], keep="first")
    n = len(g)
    if n >= 20:
        roi = g["plc_mult"].sum() / n * 100
        hits = (g["plc_mult"] > 0).sum()
        results.append((c, n, hits/n*100, roi, int((g["plc_mult"].sum() - n)*1000)))

for c, n, hr, roi, prof in sorted(results, key=lambda x: x[3], reverse=True):
    mark = " ★" if roi >= 105.0 else ""
    print(f"{c:<28} | {n:4d}件 | 複勝率 {hr:5.1f}% | 複勝ROI {roi:6.1f}% | {prof:+8,d}円{mark}")

print("\n=== 短距離〜マイル(1600m以下) 芝/ダート × オッズ帯別（全厳選シグナル対象） ===")
kw_cols = [c for c in df.columns if any(k in c.lower() for k in ("ashiamari", "ashi", "shock", "pos", "gas", "stress", "fresh"))]
mask = pd.Series(False, index=df.index)
for c in kw_cols:
    if pd.api.types.is_numeric_dtype(df[c]):
        mask = mask | (df[c] > 0)
    else:
        mask = mask | df[c].astype(str).str.contains("後方脚余し|位置取りショック|ガス抜き", na=False)

s_sub = df[mask].drop_duplicates(subset=["race_id"], keep="first").copy()
s_sub["odds_band"] = pd.cut(s_sub["win_odds"], bins=[0, 4.9, 9.9, 19.9, 39.9, 9999],
                            labels=["~4.9倍", "5.0~9.9倍", "10.0~19.9倍", "20.0~39.9倍", "40.0倍~"])
for (surf, ob), g in s_sub.groupby(["surface", "odds_band"], observed=False):
    n = len(g)
    if n >= 10:
        roi = g["plc_mult"].sum() / n * 100
        hr = (g["plc_mult"] > 0).sum() / n * 100
        mark = " ★" if roi >= 105.0 else ""
        print(f"{surf:<6} × {str(ob):<12} | {n:4d}件 | 複勝率 {hr:5.1f}% | 複勝ROI {roi:6.1f}%{mark}")
