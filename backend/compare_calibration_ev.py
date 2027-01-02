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
    COALESCE(o.win_odds, p.live_odds) AS odds,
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
"""

def clip_prob(p: float, eps: float = 1e-6) -> float:
    return min(1.0 - eps, max(eps, p))

def sigmoid(z: float) -> float:
    if z >= 0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)

def logit(p: float) -> float:
    p = clip_prob(p)
    return math.log(p / (1.0 - p))

def fit_platt(probs: list[float], ys: list[int], lr: float = 0.05, epochs: int = 800, l2: float = 1e-3) -> tuple[float, float]:
    # Fit p_cal = sigmoid(a * logit(p) + b) by minimizing regularized log-loss
    logits = [logit(p) for p in probs]
    a, b = 1.0, 0.0
    n = len(probs)
    for _ in range(epochs):
        ga = l2 * (a - 1.0)
        gb = l2 * b
        for z, y in zip(logits, ys):
            pred = sigmoid(a * z + b)
            diff = pred - y
            ga += diff * z
            gb += diff
        a -= lr * (ga / n)
        b -= lr * (gb / n)
    return a, b

def metrics(probs: list[float], ys: list[int]) -> tuple[float, float]:
    n = len(probs)
    ll = 0.0
    bs = 0.0
    for p, y in zip(probs, ys):
        pc = clip_prob(p)
        ll += -(y * math.log(pc) + (1 - y) * math.log(1 - pc))
        bs += (pc - y) ** 2
    return ll / n, bs / n

def ev_stats(rows, probs, threshold: float = 1.05, only_5m: bool = True):
    picks = []
    for r, p in zip(rows, probs):
        odds = r["odds"]
        if odds is None or odds <= 0:
            continue
        if only_5m and not r["has_5m"]:
            continue
        ev = p * odds
        if ev >= threshold:
            picks.append(r)
    if not picks:
        return 0, 0, 0.0, 0.0
    n = len(picks)
    w1 = sum(r["y_win"] for r in picks)
    win_roi = 100.0 * sum(r["win_p"] for r in picks) / (n * 100.0)
    plc_roi = 100.0 * sum(r["plc_p"] for r in picks) / (n * 100.0)
    return n, w1, win_roi, plc_roi

def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    raw = con.execute(SQL).fetchall()
    cols = ["race_date", "race_id", "hnum", "prob", "m_score", "odds", "has_5m", "y_win", "win_p", "plc_p"]
    rows = [dict(zip(cols, r)) for r in raw]

    # Normalize prob scale if stored in 0..100
    max_p = max(r["prob"] for r in rows)
    scale = 100.0 if max_p > 1.0 else 1.0
    probs_raw = [clip_prob(r["prob"] / scale) for r in rows]
    ys = [r["y_win"] for r in rows]

    # 1. Bin coefficient calibration (previous heuristic)
    probs_bin = []
    for r, p in zip(rows, probs_raw):
        if p < 0.05:
            k = 1.20
        elif p < 0.10:
            k = 0.70
        else:
            k = 1.15
        probs_bin.append(clip_prob(p * k))

    # 2. Platt scaling (in-sample + leave-one-date-out CV)
    a_full, b_full = fit_platt(probs_raw, ys)
    probs_platt_full = [clip_prob(sigmoid(a_full * logit(p) + b_full)) for p in probs_raw]

    dates = sorted(set(r["race_date"] for r in rows))
    probs_platt_cv = [0.0] * len(rows)
    for d in dates:
        tr_idx = [i for i, r in enumerate(rows) if r["race_date"] != d]
        te_idx = [i for i, r in enumerate(rows) if r["race_date"] == d]
        if not tr_idx or not te_idx:
            continue
        a_cv, b_cv = fit_platt([probs_raw[i] for i in tr_idx], [ys[i] for i in tr_idx])
        for i in te_idx:
            probs_platt_cv[i] = clip_prob(sigmoid(a_cv * logit(probs_raw[i]) + b_cv))

    print(f"Rows={len(rows)} | 5m_odds_coverage={sum(r['has_5m'] for r in rows)}/{len(rows)}")
    print(f"Platt full fit: a={a_full:.4f}, b={b_full:.4f}\n")

    variants = [
        ("RAW_PROB", probs_raw),
        ("BIN_K_ADJ", probs_bin),
        ("PLATT_FULL", probs_platt_full),
        ("PLATT_LODO_CV", probs_platt_cv),
    ]

    print("=== Calibration Metrics (lower is better) ===")
    print("method        | log_loss | brier_score | avg_pred% | act_win%")
    act_pct = 100.0 * sum(ys) / len(ys)
    for name, ps in variants:
        ll, bs = metrics(ps, ys)
        print(f"{name:13s} | {ll:8.4f} | {bs:11.4f} | {100.0*sum(ps)/len(ps):8.2f}% | {act_pct:7.2f}%")

    print("\n=== EV ROI Comparison (5m odds only, EV >= 1.05) ===")
    print("method        |  n | w1 | win_roi | plc_roi")
    for name, ps in variants:
        n, w1, w_roi, p_roi = ev_stats(rows, ps, threshold=1.05, only_5m=True)
        print(f"{name:13s} | {n:2d} | {w1:2d} | {w_roi:6.1f}% | {p_roi:6.1f}%")

    print("\n=== EV Threshold Sweep (PLATT_LODO_CV, 5m odds only) ===")
    print("th   |  n | w1 | win_roi | plc_roi")
    for th in (0.95, 1.00, 1.05, 1.10, 1.15, 1.20):
        n, w1, w_roi, p_roi = ev_stats(rows, probs_platt_cv, threshold=th, only_5m=True)
        print(f"{th:4.2f} | {n:2d} | {w1:2d} | {w_roi:6.1f}% | {p_roi:6.1f}%")

if __name__ == "__main__":
    main()