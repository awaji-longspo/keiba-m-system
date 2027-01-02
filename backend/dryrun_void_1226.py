from pathlib import Path
import duckdb

DB_PATH = Path(r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb")

def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        print("=== 1. rt_race_results check for 202612260612 ===")
        exact_cnt = con.execute(
            "SELECT COUNT(*) FROM rt_race_results WHERE CAST(race_id AS VARCHAR) = '202612260612'"
        ).fetchone()[0]
        like_races = con.execute("""
            SELECT race_id, COUNT(*) AS cnt
            FROM rt_race_results
            WHERE CAST(race_id AS VARCHAR) LIKE '20261226%'
               OR CAST(race_id AS VARCHAR) LIKE '%0612'
            GROUP BY race_id
            ORDER BY race_id
        """).fetchall()
        print(f"exact_match_count={exact_cnt}")
        print("similar_race_ids:", like_races)

        print("\n=== 2. DRY-RUN target rows (2026-12-26, ev_m_v2, PENDING) ===")
        targets = con.execute("""
            WITH rt_races AS (
                SELECT DISTINCT CAST(race_id AS VARCHAR) AS race_id FROM rt_race_results
            )
            SELECT
                s.race_id,
                s.horse_num,
                s.tier_code,
                COALESCE(s.virtual_stake, 0.0) AS virtual_stake,
                s.status,
                (rr.race_id IS NOT NULL) AS race_in_rt,
                (rt.horse_num IS NOT NULL) AS horse_in_rt,
                CASE
                    WHEN rr.race_id IS NULL THEN 'RT_RACE_MISSING'
                    WHEN rt.horse_num IS NULL THEN 'HORSE_MISSING_OR_SCRATCHED'
                    ELSE 'OTHER'
                END AS reason
            FROM shadow_recommendations s
            LEFT JOIN rt_races rr
              ON CAST(s.race_id AS VARCHAR) = rr.race_id
            LEFT JOIN rt_race_results rt
              ON CAST(s.race_id AS VARCHAR) = rt.race_id AND s.horse_num = rt.horse_num
            WHERE CAST(s.race_date AS VARCHAR) = '2026-12-26'
              AND s.rule_ver = 'ev_m_v2'
              AND COALESCE(s.status, 'PENDING') = 'PENDING'
            ORDER BY s.race_id, s.horse_num
        """).fetchall()

        print(f"target_count={len(targets)}")
        total_stake = sum(float(r[3] or 0.0) for r in targets)
        by_reason = {}
        for r in targets:
            by_reason[r[7]] = by_reason.get(r[7], 0) + 1
        print(f"total_virtual_stake={total_stake:.1f} | by_reason={by_reason}")
        print("race_id | horse_num | tier_code | stake | status | race_in_rt | horse_in_rt | reason -> VOID")
        for r in targets:
            print(r[0], r[1], r[2], float(r[3] or 0.0), r[4], r[5], r[6], r[7], "-> VOID")
    finally:
        con.close()

if __name__ == "__main__":
    main()