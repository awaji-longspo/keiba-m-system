import duckdb
from pathlib import Path

DB_PATH = Path(r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb")

SQL = """
WITH latest_odds AS (
    SELECT
        race_id,
        horse_num,
        win_odds,
        stage,
        captured_at,
        ROW_NUMBER() OVER (
            PARTITION BY race_id, horse_num
            ORDER BY CASE WHEN stage = '5m' THEN 0 ELSE 1 END, captured_at DESC
        ) AS rn
    FROM odds_snapshots_5m
    WHERE win_odds IS NOT NULL AND win_odds > 0
),
joined AS (
    SELECT
        p.race_date,
        p.race_id,
        p.race_label,
        p.hnum,
        p.horse_id,
        p.prob,
        COALESCE(p.m_score, 0.0) AS m_score,
        o.win_odds AS odds_5m,
        (o.win_odds IS NOT NULL) AS has_odds_5m,
        CASE
            WHEN p.prob < 0.05 THEN 1.20
            WHEN p.prob < 0.10 THEN 0.70
            ELSE 1.15
        END AS k_adj,
        rt.finish_rank,
        COALESCE(rt.win_payout, 0) AS win_p,
        COALESCE(rt.place_payout, 0) AS plc_p
    FROM predictions p
    LEFT JOIN latest_odds o
      ON p.race_id = o.race_id AND p.hnum = o.horse_num AND o.rn = 1
    INNER JOIN rt_race_results rt
      ON p.race_id = rt.race_id AND p.hnum = rt.horse_num
    WHERE p.prob IS NOT NULL
),
scored AS (
    SELECT
        *,
        CASE WHEN has_odds_5m THEN prob * k_adj * odds_5m ELSE NULL END AS ev_win,
        CASE
            WHEN NOT has_odds_5m THEN 'SKIP'
            WHEN (prob * k_adj * odds_5m) >= 1.15
                 AND m_score >= 60
                 AND odds_5m BETWEEN 3.0 AND 25.0 THEN 'GO_WIN'
            WHEN m_score >= 70
                 AND prob >= 0.10
                 AND odds_5m >= 2.0 THEN 'GO_PLACE'
            WHEN m_score >= 65
                 OR (prob * k_adj * odds_5m) BETWEEN 0.95 AND 1.149999 THEN 'SHADOW_C'
            WHEN odds_5m > 25.0
                 OR (prob * k_adj * odds_5m) < 0.95 THEN 'SHADOW_AB'
            ELSE 'SKIP'
        END AS bucket
    FROM joined
)
SELECT
    bucket,
    COUNT(*) AS n,
    COUNT(*) FILTER (WHERE has_odds_5m) AS with_5m,
    SUM(CASE WHEN finish_rank = 1 THEN 1 ELSE 0 END) AS w1,
    SUM(CASE WHEN finish_rank <= 3 THEN 1 ELSE 0 END) AS w3,
    ROUND(100.0 * SUM(CASE WHEN finish_rank = 1 THEN 1 ELSE 0 END) / COUNT(*), 1) AS win_pct,
    ROUND(100.0 * SUM(CASE WHEN finish_rank <= 3 THEN 1 ELSE 0 END) / COUNT(*), 1) AS plc_pct,
    ROUND(100.0 * SUM(win_p) / (COUNT(*) * 100.0), 1) AS win_roi,
    ROUND(100.0 * SUM(plc_p) / (COUNT(*) * 100.0), 1) AS plc_roi,
    ROUND(AVG(odds_5m), 1) AS avg_odds
FROM scored
GROUP BY bucket
ORDER BY CASE bucket
    WHEN 'GO_WIN' THEN 1
    WHEN 'GO_PLACE' THEN 2
    WHEN 'SHADOW_C' THEN 3
    WHEN 'SHADOW_AB' THEN 4
    ELSE 5
END
"""

WEEKLY_SQL = """
WITH latest_odds AS (
    SELECT
        race_id, horse_num, win_odds,
        ROW_NUMBER() OVER (
            PARTITION BY race_id, horse_num
            ORDER BY CASE WHEN stage = '5m' THEN 0 ELSE 1 END, captured_at DESC
        ) AS rn
    FROM odds_snapshots_5m
    WHERE win_odds IS NOT NULL AND win_odds > 0
),
scored AS (
    SELECT
        p.race_date,
        o.win_odds AS odds_5m,
        p.prob,
        COALESCE(p.m_score, 0.0) AS m_score,
        CASE
            WHEN p.prob < 0.05 THEN 1.20
            WHEN p.prob < 0.10 THEN 0.70
            ELSE 1.15
        END AS k_adj,
        COALESCE(rt.win_payout, 0) AS win_p,
        COALESCE(rt.place_payout, 0) AS plc_p
    FROM predictions p
    LEFT JOIN latest_odds o
      ON p.race_id = o.race_id AND p.hnum = o.horse_num AND o.rn = 1
    INNER JOIN rt_race_results rt
      ON p.race_id = rt.race_id AND p.hnum = rt.horse_num
    WHERE p.prob IS NOT NULL
),
bucketed AS (
    SELECT
        race_date,
        CASE
            WHEN odds_5m IS NULL THEN 'SKIP'
            WHEN (prob * k_adj * odds_5m) >= 1.15
                 AND m_score >= 60
                 AND odds_5m BETWEEN 3.0 AND 25.0 THEN 'GO_WIN'
            WHEN m_score >= 70
                 AND prob >= 0.10
                 AND odds_5m >= 2.0 THEN 'GO_PLACE'
            WHEN m_score >= 65
                 OR (prob * k_adj * odds_5m) BETWEEN 0.95 AND 1.149999 THEN 'SHADOW_C'
            ELSE 'SHADOW_AB'
        END AS bucket,
        win_p,
        plc_p
    FROM scored
)
SELECT
    race_date,
    COUNT(*) FILTER (WHERE bucket IN ('GO_WIN', 'GO_PLACE')) AS go_n,
    ROUND(100.0 * SUM(CASE WHEN bucket IN ('GO_WIN', 'GO_PLACE') THEN win_p ELSE 0 END)
          / NULLIF(COUNT(*) FILTER (WHERE bucket IN ('GO_WIN', 'GO_PLACE')) * 100.0, 0), 1) AS go_win_roi,
    ROUND(100.0 * SUM(CASE WHEN bucket IN ('GO_WIN', 'GO_PLACE') THEN plc_p ELSE 0 END)
          / NULLIF(COUNT(*) FILTER (WHERE bucket IN ('GO_WIN', 'GO_PLACE')) * 100.0, 0), 1) AS go_plc_roi,
    COUNT(*) FILTER (WHERE bucket = 'SHADOW_C') AS sc_n,
    ROUND(100.0 * SUM(CASE WHEN bucket = 'SHADOW_C' THEN plc_p ELSE 0 END)
          / NULLIF(COUNT(*) FILTER (WHERE bucket = 'SHADOW_C') * 100.0, 0), 1) AS sc_plc_roi
FROM bucketed
GROUP BY race_date
ORDER BY race_date
"""

def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    print("=== ev_m_v1 Overall Backtest (100 yen / row) ===")
    rows = con.execute(SQL).fetchall()
    print("bucket | n | with_5m | w1 | w3 | win% | plc% | win_roi | plc_roi | avg_odds")
    for r in rows:
        print(r)

    print("\n=== Daily Breakdown (GO vs SHADOW_C) ===")
    drows = con.execute(WEEKLY_SQL).fetchall()
    print("race_date | go_n | go_win_roi | go_plc_roi | sc_n | sc_plc_roi")
    for r in drows:
        print(r)

if __name__ == "__main__":
    main()