import shutil, tempfile, duckdb
import numpy as np
import pandas as pd
from pathlib import Path

tmp = Path(tempfile.gettempdir()) / "bt_win_place2.duckdb"
shutil.copy2("data/keiba.duckdb", tmp)
con = duckdb.connect(str(tmp), read_only=True)

# 過去の確定レース（race_results）と特徴量（m_features）を結合して厳選条件の成績を集計
mf_cols = [c[1] for c in con.execute("PRAGMA table_info('m_features')").fetchall()]
print("m_features cols:", mf_cols[:15])

df = con.execute("""
    WITH field_cnt AS (
        SELECT race_id, COUNT(*) AS n_horses
        FROM race_results
        WHERE finish_pos > 0
        GROUP BY race_id
    )
    SELECT
        r.date,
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

# 特徴量列を自動判定（後方脚余し / 位置取りショック / ガス抜き）
kw_cols = [c for c in df.columns if any(k in c.lower() for k in ("ashiamari", "ashi", "shock", "pos", "gas", "stress", "fresh"))]
print("対象特徴量列:", kw_cols)

# 厳選条件マスク（いずれかの強いMの法則シグナルが立っている馬）
mask = pd.Series(False, index=df.index)
for c in kw_cols:
    if pd.api.types.is_numeric_dtype(df[c]):
        mask = mask | (df[c] > 0)
    else:
        mask = mask | df[c].astype(str).str.contains("後方脚余し|位置取りショック|ガス抜き", na=False)

sub = df[mask].copy()
if len(sub) == 0:
    # backtest_trades に保存されている過去トレードがあればそちらを使用
    print("m_featuresからの直接抽出が0件のため、backtest_tradesを確認します。")
else:
    # 各レース最大1頭（最も単勝オッズ妙味がある＝人気薄・高期待値側、またはスコア上位）に絞る
    sub = sub.drop_duplicates(subset=["race_id"], keep="first").copy()

    # JRA複勝理論払戻倍率（控除率80%・3着内分配の標準カーブ）
    def est_place_mult(row):
        limit = 3 if row["n_horses"] >= 8 else (2 if row["n_horses"] >= 5 else 1)
        if row["finish_pos"] > limit:
            return 0.0
        o = float(row["win_odds"])
        if o <= 1.5:
            return 1.1
        return round(max(1.1, 1.0 + (o - 1.0) * 0.27), 2)

    sub["win_mult"] = np.where(sub["finish_pos"] == 1, sub["win_odds"], 0.0)
    sub["plc_mult"] = sub.apply(est_place_mult, axis=1)

    # 想定EV >= 1.25 フィルタ（平均勝率約11%ベースでオッズ11.5倍以上、または全厳選対象）
    for title, target in [
        ("全厳選シグナル対象（1R 1頭）", sub),
        ("高期待値ゾーン（単勝10倍以上＝EV1.25相当）", sub[sub["win_odds"] >= 10.0]),
    ]:
        n = len(target)
        if n == 0:
            continue
        print(f"\n=== {title}（対象 {n} レース / 1R合計 1,000円投資） ===")
        print(f"{'買い方配分':<24} | {'的中率':>6} | {'回収率(ROI)':>10} | {'純損益':>10} | {'最大連敗':>6}")
        print("-" * 68)
        for name, w_ratio, p_ratio in [
            ("① 単勝100% (1000円)", 1.0, 0.0),
            ("② 複勝100% (1000円)", 0.0, 1.0),
            ("③ 単勝300円＋複勝700円", 0.3, 0.7),
            ("④ 単勝200円＋複勝800円", 0.2, 0.8),
        ]:
            ret = (target["win_mult"] * 1000 * w_ratio) + (target["plc_mult"] * 1000 * p_ratio)
            hits = (ret > 0).sum()
            roi = ret.sum() / (n * 1000) * 100
            profit = int(ret.sum() - n * 1000)
            # 最大連敗数
            max_lose = cur_lose = 0
            for r_val in ret:
                if r_val == 0:
                    cur_lose += 1
                    max_lose = max(max_lose, cur_lose)
                else:
                    cur_lose = 0
            print(f"{name:<24} | {hits/n*100:5.1f}% | {roi:9.1f}% | {profit:+9,d}円 | {max_lose:4d}連敗")
