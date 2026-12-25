import pickle
from datetime import datetime
from pathlib import Path
import duckdb, numpy as np, pandas as pd
from sklearn.ensemble import GradientBoostingClassifier

base_dir = Path(__file__).resolve().parent
model_dir, log_dir = base_dir / "models", base_dir / "logs"
model_dir.mkdir(exist_ok=True); log_dir.mkdir(exist_ok=True)

def build_features(con):
    df = con.execute("""
        WITH race_min_3f AS (
            SELECT race_id, MIN(CASE WHEN last_3f > 0 THEN last_3f ELSE 99.9 END) AS best_3f
            FROM race_results GROUP BY race_id
        )
        SELECT r.date, res.race_id, res.horse_id, res.finish_pos, res.odds, res.popularity,
               COALESCE(res.corner3_pos, 0) AS c3, COALESCE(res.corner4_pos, 0) AS c4,
               COALESCE(res.last_3f, 0.0) AS last_3f, COALESCE(res.weight_diff, 0) AS weight_diff,
               CASE WHEN res.last_3f > 0 AND m.best_3f < 90 THEN res.last_3f - m.best_3f ELSE 1.5 END AS diff_3f
        FROM race_results res
        JOIN races r ON res.race_id = r.race_id
        JOIN race_min_3f m ON res.race_id = m.race_id
        WHERE res.finish_pos BETWEEN 1 AND 18 AND res.popularity BETWEEN 1 AND 18 AND res.odds > 0
        ORDER BY r.date ASC, res.race_id ASC
    """).df()
    if df.empty: return df
    g = df.groupby("horse_id", sort=False)
    df["run_cnt"] = g.cumcount()
    df["prev_finish"] = g["finish_pos"].shift(1).fillna(9.0)
    df["prev_pop"] = g["popularity"].shift(1).fillna(9.0)
    df["prev_c3"] = g["c3"].shift(1).fillna(0)
    df["prev_c4"] = g["c4"].shift(1).fillna(0)
    df["prev_diff_3f"] = g["diff_3f"].shift(1).fillna(1.5)
    df["prev_w_diff"] = g["weight_diff"].shift(1).fillna(0)

    c3_valid = df["c3"].where(df["c3"] > 0, np.nan)
    cum_sum = c3_valid.groupby(df["horse_id"]).cumsum() - c3_valid.fillna(0)
    cum_cnt = c3_valid.notna().groupby(df["horse_id"]).cumsum() - c3_valid.notna().astype(int)
    df["hist_avg_c3"] = np.where(cum_cnt > 0, cum_sum / cum_cnt, 8.0)

    # Mの法則 5ファクター
    df["f_front_hold"] = ((cum_cnt >= 1) & (df["hist_avg_c3"] <= 4.5) & (df["prev_c3"] >= 8)).astype(int)
    df["f_closer_shock"] = ((cum_cnt >= 1) & (df["hist_avg_c3"] >= 9.0) & (df["prev_c3"] > 0) & (df["prev_c3"] <= 4)).astype(int)
    df["f_weight_drop"] = ((df["run_cnt"] >= 1) & (df["prev_w_diff"] <= -10) & (df["prev_finish"] >= 5)).astype(int)
    df["f_fav_stress_out"] = ((df["run_cnt"] >= 1) & (df["prev_pop"] <= 5) & (df["prev_finish"] >= 6)).astype(int)
    df["f_late_burst_left"] = ((df["run_cnt"] >= 1) & (df["prev_c4"] >= 9) & (df["prev_diff_3f"] <= 0.4) & (df["prev_finish"] >= 5)).astype(int)

    # ROI実績に基づくMブーストスコア（後方脚余しに重点配分）
    df["m_boost_score"] = (
        df["f_late_burst_left"] * 0.35 +
        df["f_front_hold"] * 0.25 +
        df["f_closer_shock"] * 0.25 +
        df["f_weight_drop"] * 0.20 +
        df["f_fav_stress_out"] * 0.15
    )
    df["pop_drop"] = df["popularity"] - df["prev_pop"]
    df["is_win"] = (df["finish_pos"] == 1).astype(int)
    return df

def eval_strategy(test_df, probs, min_odds=3.5, max_odds=40.0, ev_th=1.05, require_m=False):
    adj_ev = (probs * test_df["odds"].values) + test_df["m_boost_score"].values
    mask = (adj_ev >= ev_th) & (test_df["odds"] >= min_odds) & (test_df["odds"] <= max_odds)
    if require_m:
        mask = mask & (test_df["m_boost_score"] > 0)
    bets = int(mask.sum())
    if bets == 0: return 0, 0.0, 0.0
    wins = int(test_df.loc[mask, "is_win"].sum())
    ret = float((test_df.loc[mask, "is_win"] * test_df.loc[mask, "odds"]).sum())
    return bets, (wins / bets) * 100.0, (ret / bets) * 100.0

def main():
    con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"), read_only=True)
    df = build_features(con); con.close()
    split_idx = int(len(df) * 0.75)
    train_df, test_df = df.iloc[:split_idx].copy(), df.iloc[split_idx:].copy()

    m_v3_feats = [
        "popularity", "prev_finish", "prev_pop", "prev_c3", "prev_c4", "prev_diff_3f", "weight_diff",
        "hist_avg_c3", "pop_drop", "f_front_hold", "f_closer_shock", "f_weight_drop", "f_fav_stress_out", "f_late_burst_left", "m_boost_score"
    ]
    clf_v3 = GradientBoostingClassifier(n_estimators=150, max_depth=3, learning_rate=0.05, random_state=42).fit(train_df[m_v3_feats], train_df["is_win"])
    prob_v3 = clf_v3.predict_proba(test_df[m_v3_feats])[:, 1]

    lines = ["=== Mの法則 AIモデル v3.1 買い目フィルタ最適化検証 ==="]
    for label, min_o, max_o, th, req_m in [
        ("戦略A: オッズ3.5〜40倍 & 補正EV>=1.05", 3.5, 40.0, 1.05, False),
        ("戦略B: オッズ3.5〜40倍 & Mファクター保有 & EV>=1.00", 3.5, 40.0, 1.00, True),
        ("戦略C: 脚余し・Mファクター保有のみ (オッズ3.5〜50倍)", 3.5, 50.0, 0.00, True),
    ]:
        b, h, r = eval_strategy(test_df, prob_v3, min_o, max_o, th, req_m)
        lines.append(f"{label}\n  -> 購入 {b:3d}頭 | 勝率 {h:5.1f}% | 単勝ROI {r:6.1f}%")

    clf_v3.fit(df[m_v3_feats], df["is_win"])
    with open(model_dir / "keiba_m_model_v3.pkl", "wb") as f:
        pickle.dump({"model": clf_v3, "features": m_v3_feats, "version": "v3.1_opt"}, f)
    out = "\n".join(lines)
    print(out)
    (log_dir / f"weekday_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log").write_text(out, encoding="utf-8")

if __name__ == "__main__": main()
