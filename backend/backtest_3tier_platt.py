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
    p.race_label,
    p.hnum,
    p.horse_id,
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

def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    raw = con.execute(SQL).fetchall()
    cols = ["race_date", "race_id", "race_label", "hnum", "horse_id", "prob", "m_score", "odds_5m", "has_5m", "y_win", "win_p", "plc_p"]
    rows = [dict(zip(cols, r)) for r in raw]

    scale = 100.0 if max(r["prob"] for r in rows) > 1.0 else 1.0
    probs_raw = [clip_prob(r["prob"] / scale) for r in rows]
    ys = [r["y_win"] for r in rows]

    # Leave-One-Date-Out CV Platt scaling
    dates = sorted(set(r["race_date"] for r in rows))
    p_cal = [0.0] * len(rows)
    for d in dates:
        tr_idx = [i for i, r in enumerate(rows) if r["race_date"] != d]
        te_idx = [i for i, r in enumerate(rows) if r["race_date"] == d]
        a_cv, b_cv = fit_platt([probs_raw[i] for i in tr_idx], [ys[i] for i in tr_idx])
        for i in te_idx:
            p_cal[i] = clip_prob(sigmoid(a_cv * logit(probs_raw[i]) + b_cv))

    # Tier weights (base unit = 100 yen)
    WEIGHTS = {
        "CORE": 2.0,     # Place-focused anchor (m_score >= 70, odds 2.0..15.0)
        "MIDDLE": 1.0,   # Win EV mid-range (ev_win >= 1.05, m_score >= 60, odds 3.0..25.0)
        "SNIPER": 0.25,  # High-odds asymmetric upside (ev_win >= 1.25, odds > 25.0)
    }

    records = []
    for r, pc in zip(rows, p_cal):
        odds = r["odds_5m"]
        m_score = r["m_score"]
        if not r["has_5m"] or odds is None or odds <= 0:
            tier = "NO_ODDS"
            payout_mode = "NONE"
            raw_ret = 0.0
        else:
            ev_win = pc * odds
            if m_score >= 70.0 and 2.0 <= odds <= 15.0:
                tier = "CORE"
                payout_mode = "PLACE"
                raw_ret = r["plc_p"]
            elif ev_win >= 1.05 and m_score >= 60.0 and 3.0 <= odds <= 25.0:
                tier = "MIDDLE"
                payout_mode = "WIN"
                raw_ret = r["win_p"]
            elif ev_win >= 1.25 and odds > 25.0:
                tier = "SNIPER"
                payout_mode = "WIN"
                raw_ret = r["win_p"]
            else:
                tier = "SKIP"
                payout_mode = "NONE"
                raw_ret = 0.0

        w = WEIGHTS.get(tier, 0.0)
        stake = 100.0 * w
        ret = raw_ret * w
        records.append({
            **r,
            "p_cal": pc,
            "ev_win": (pc * odds) if r["has_5m"] else None,
            "tier": tier,
            "payout_mode": payout_mode,
            "stake": stake,
            "ret": ret,
            "pnl": ret - stake,
        })

    print("=== 3-Tier Portfolio Backtest (PLATT_LODO_CV) ===")
    print("tier    | mode  |   n | w1  | stake   | ret     | pnl      | roi")
    for t in ("CORE", "MIDDLE", "SNIPER", "SKIP", "NO_ODDS"):
        sub = [x for x in records if x["tier"] == t]
        n = len(sub)
        w1 = sum(x["y_win"] for x in sub)
        stake = sum(x["stake"] for x in sub)
        ret = sum(x["ret"] for x in sub)
        pnl = ret - stake
        roi = (100.0 * ret / stake) if stake > 0 else 0.0
        mode = sub[0]["payout_mode"] if sub else "-"
        print(f"{t:7s} | {mode:5s} | {n:3d} | {w1:3d} | {stake:7.1f} | {ret:7.1f} | {pnl:+8.1f} | {roi:6.1f}%")

    active = [x for x in records if x["tier"] in WEIGHTS]
    tot_stake = sum(x["stake"] for x in active)
    tot_ret = sum(x["ret"] for x in active)
    tot_pnl = tot_ret - tot_stake
    tot_roi = (100.0 * tot_ret / tot_stake) if tot_stake > 0 else 0.0
    mdd = max_drawdown([x["pnl"] for x in active])
    print(f"\nACTIVE TOTAL: n={len(active)} stake={tot_stake:.1f} ret={tot_ret:.1f} pnl={tot_pnl:+.1f} roi={tot_roi:.1f}% max_dd={mdd:.1f}")

    print("\n=== Daily Active Summary ===")
    print("race_date  |  n | stake   | ret     | pnl      | roi")
    for d in dates:
        sub = [x for x in active if x["race_date"] == d]
        n = len(sub)
        stake = sum(x["stake"] for x in sub)
        ret = sum(x["ret"] for x in sub)
        pnl = ret - stake
        roi = (100.0 * ret / stake) if stake > 0 else 0.0
        print(f"{d:10s} | {n:2d} | {stake:7.1f} | {ret:7.1f} | {pnl:+8.1f} | {roi:6.1f}%")

    snipers = [x for x in active if x["tier"] == "SNIPER" and x["y_win"] == 1]
    if snipers:
        print("\n=== SNIPER Hits ===")
        for x in snipers:
            print(x["race_date"], x["race_label"], x["hnum"], f"odds={x['odds_5m']}", f"ev={x['ev_win']:.2f}", f"win_p={x['win_p']}")

if __name__ == "__main__":
    main()