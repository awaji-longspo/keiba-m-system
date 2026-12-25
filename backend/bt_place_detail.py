import shutil, tempfile, duckdb
import numpy as np
import pandas as pd
from pathlib import Path

tmp = Path(tempfile.gettempdir()) / "bt_place_detail.duckdb"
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

# 高期待値ゾーン（単勝10倍以上）をベースに詳細分析
hi = sub[sub["win_odds"] >= 10.0].copy()

def show_group(target, col, title, min_n=15):
    print(f"\n=== {title}（基準：単勝10倍以上 / 複勝100%） ===")
    print(f"{'区分':<22} | {'件数':>5} | {'複勝率':>6} | {'複勝ROI':>8} | {'純損益':>10}")
    print("-" * 62)
    for val, g in target.groupby(col, observed=False):
        n = len(g)
        if n < min_n:
            continue
        hits = (g["plc_mult"] > 0).sum()
        ret = g["plc_mult"].sum() * 1000
        roi = ret / (n * 1000) * 100
        prof = int(ret - n * 1000)
        mark = " ★" if roi >= 110.0 else ""
        print(f"{str(val):<22} | {n:5d} | {hits/n*100:5.1f}% | {roi:7.1f}% | {prof:+9,d}円{mark}")

# 1. オッズ帯別（全厳選対象から切り出し）
sub["odds_band"] = pd.cut(sub["win_odds"], bins=[0, 9.9, 19.9, 39.9, 79.9, 9999],
                          labels=["1) ~9.9倍", "2) 10.0~19.9倍", "3) 20.0~39.9倍", "4) 40.0~79.9倍", "5) 80.0倍~"])
show_group(sub, "odds_band", "1. 単勝オッズ帯別（全厳選対象 840R）", min_n=10)

# 2. 人気帯別
hi["pop_band"] = pd.cut(hi["popularity"], bins=[0, 5, 8, 11, 18],
                        labels=["1) ~5人気", "2) 6~8人気", "3) 9~11人気", "4) 12人気~"])
show_group(hi, "pop_band", "2. 人気帯別", min_n=10)

# 3. 芝 / ダート別
show_group(hi, "surface", "3. 芝 / ダート別", min_n=10)

# 4. 距離区分別
hi["dist_band"] = pd.cut(hi["distance"], bins=[0, 1400, 1650, 2050, 4000],
                         labels=["1) 短距離(~1400m)", "2) マイル(1500~1600m)", "3) 中距離(1700~2000m)", "4) 長距離(2100m~)"])
show_group(hi, "dist_band", "4. 距離区分別", min_n=10)

# 5. 競馬場別
show_group(hi, "course", "5. 競馬場別", min_n=15)
