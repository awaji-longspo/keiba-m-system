import math
from pathlib import Path
import duckdb

DB_PATH = Path(r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb")

SQL = """
WITH latest_odds AS (
    SELECT
        race_id,
        horse_num,
        win_odds,
        ROW_NUMBER() OVER (
            PARTITION BY race_id, horse_num
            ORDER BY CASE WHEN stage = '5m' THEN 0 ELSE 1 END, captured_at DESC
        ) AS rn
    FROM odds_snapshots_5m
    WHERE win_odds IS NOT NULL AND win_odds > 0
)
SELECT
    p.race_date,
    p.race_id,
    p.hnum,
    p.prob,
    COALESCE(p.m_score, 0.0) AS m_score,
    o.win_odds AS odds_5m,
    (o.win_odds IS NOT NULL) AS has_5m,
    CASE WHEN rt.finish_rank = 1 THEN 1 ELSE 0 END AS y_win,
    COALESCE(rt.win_payout, 0) AS win_p,
    COALESCE(rt.place_payout, 0) AS plc_p
FROM predictions p
LEFT JOIN latest_odds o
  ON p.race_id = o.race_id AND p.hnum = o.horse_num AND o.rn = 1
INNER JOIN rt_race_results rt
  ON p.race_id = rt.race_id AND p.hnum = rt.horse_num
WHERE p.prob IS NOT NULL
  AND p.prob > 0
ORDER BY p.race_date, p.race_id, p.hnum
"""

def clip_prob(p: float, eps: float = 1e-6) -> float:
    return min(1.0 - eps, max(eps, p))

def sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)

def logit(p: float) -> float:
    p = clip_prob(p)
    return math.log(p / (1.0 - p))

def fit_platt(probs: list[float], ys: list[int], lr: float = 0.05, epochs: int = 800, l2: float = 1e-3) -> tuple[float, float]:
    logits = [logit(p) for p in probs]
    a, b = 1.0, 0.0
    n = len(probs)
    for _ in range(epochs):
        ga = l2 * (a - 1.0)
        gb = l2 * b
        for z, y in zip(logits, ys):
            diff = sigmoid(a * z + b) - y
            ga += diff * z
            gb += diff
        a -= lr * (ga / n)
        b -= lr * (gb / n)
    return a, b

def max_drawdown(pnls: list[float]) -> float:
    peak = 0.0
    cum = 0.0
    mdd = 0.0
    for x in pnls:
        cum += x
        if cum > peak:
            peak = cum
        dd = peak - cum
        if dd > mdd:
            mdd = dd
    return mdd

def run_sim(rows, p_cal, mid_ev, snip_ev, w_core=2.0, w_mid=1.0, w_snip=0.15):
    pnls = []
    tot_stake = 0.0
    tot_ret = 0.0
    counts = {"CORE": 0, "MIDDLE": 0, "SNIPER": 0}
    w_stats = {"CORE": [0.0, 0.0], "MIDDLE": [0.0, 0.0], "SNIPER": [0.0, 0.0]}  # [stake, ret]

    for r, pc in zip(rows, p_cal):
        if not r["has_5m"] or not r["odds_5m"] or r["odds_5m"] <= 0:
            continue
        odds = r["odds_5m"]
        m_score = r["m_score"]
        ev_win = pc * odds

        if m_score >= 70.0 and 2.0 <= odds <= 15.0:
            tier, w, raw_ret = "CORE", w_core, r["plc_p"]
        elif ev_win >= mid_ev and m_score >= 60.0 and 3.0 <= odds <= 25.0:
            tier, w, raw_ret = "MIDDLE", w_mid, r["win_p"]
        elif ev_win >= snip_ev and odds > 25.0:
            tier, w, raw_ret = "SNIPER", w_snip, r["win_p"]
        else:
            continue

        stake = 100.0 * w
        ret = raw_ret * w
        tot_stake += stake
        tot_ret += ret
        pnls.append(ret - stake)
        counts[tier] += 1
        w_stats[tier][0] += stake
        w_stats[tier][1] += ret

    tot_pnl = tot_ret - tot_stake
    tot_roi = (100.0 * tot_ret / tot_stake) if tot_stake > 0 else 0.0
    mdd = max_drawdown(pnls)
    snip_roi = (100.0 * w_stats["SNIPER"][1] / w_stats["SNIPER"][0]) if w_stats["SNIPER"][0] > 0 else 0.0
    mid_roi = (100.0 * w_stats["MIDDLE"][1] / w_stats["MIDDLE"][0]) if w_stats["MIDDLE"][0] > 0 else 0.0
    return {
        "n_mid": counts["MIDDLE"], "mid_roi": mid_roi,
        "n_snip": counts["SNIPER"], "snip_roi": snip_roi,
        "stake": tot_stake, "pnl": tot_pnl, "roi": tot_roi, "mdd": mdd
    }

def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    raw = con.execute(SQL).fetchall()
    cols = ["race_date", "race_id", "hnum", "prob", "m_score", "odds_5m", "has_5m", "y_win", "win_p", "plc_p"]
    rows = [dict(zip(cols, r)) for r in raw]

    scale = 100.0 if max(r["prob"] for r in rows) > 1.0 else 1.0
    probs_raw = [clip_prob(r["prob"] / scale) for r in rows]
    ys = [r["y_win"] for r in rows]

    dates = sorted(set(r["race_date"] for r in rows))
    p_cal = [0.0] * len(rows)
    for d in dates:
        tr_idx = [i for i, r in enumerate(rows) if r["race_date"] != d]
        te_idx = [i for i, r in enumerate(rows) if r["race_date"] == d]
        a_cv, b_cv = fit_platt([probs_raw[i] for i in tr_idx], [ys[i] for i in tr_idx])
        for i in te_idx:
            p_cal[i] = clip_prob(sigmoid(a_cv * logit(probs_raw[i]) + b_cv))

    print("=== Grid Sweep: MIDDLE/SNIPER Thresholds & Weight ===")
    print("mid_ev | snip_ev | w_snip | n_mid | mid_roi | n_snip | snip_roi | stake   | pnl      | roi    | max_dd")
    for mid_ev in (1.05, 1.20):
        for snip_ev in (1.25, 1.60, 1.80, 2.00):
            for w_snip in (0.15, 0.25):
                res = run_sim(rows, p_cal, mid_ev, snip_ev, w_core=2.0, w_mid=1.0, w_snip=w_snip)
                print(
                    f"{mid_ev:6.2f} | {snip_ev:7.2f} | {w_snip:6.2f} | "
                    f"{res['n_mid']:5d} | {res['mid_roi']:6.1f}% | "
                    f"{res['n_snip']:6d} | {res['snip_roi']:7.1f}% | "
                    f"{res['stake']:7.1f} | {res['pnl']:+8.1f} | {res['roi']:5.1f}% | {res['mdd']:6.1f}"
                )

if __name__ == "__main__":
    main()