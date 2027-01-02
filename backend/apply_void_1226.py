from pathlib import Path
import sys
import duckdb

DB_PATH = Path(r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb")

def main():
    apply = "--apply" in sys.argv
    con = duckdb.connect(str(DB_PATH))
    try:
        con.execute("BEGIN TRANSACTION")
        targets = con.execute("""
            WITH rt_races AS (
                SELECT DISTINCT CAST(race_id AS VARCHAR) AS race_id FROM rt_race_results
            )
            SELECT s.race_id, s.horse_num, s.tier_code, COALESCE(s.virtual_stake, 0.0)
            FROM shadow_recommendations s
            LEFT JOIN rt_races rr
              ON CAST(s.race_id AS VARCHAR) = rr.race_id
            LEFT JOIN rt_race_results rt
              ON CAST(s.race_id AS VARCHAR) = rt.race_id AND s.horse_num = rt.horse_num
            WHERE CAST(s.race_date AS VARCHAR) = '2026-12-26'
              AND s.rule_ver = 'ev_m_v2'
              AND COALESCE(s.status, 'PENDING') = 'PENDING'
              AND (rr.race_id IS NULL OR rt.horse_num IS NULL)
        """).fetchall()

        print(f"mode={'APPLY' if apply else 'DRY_RUN'} targets={len(targets)} stake={sum(float(r[3]) for r in targets):.1f}")

        if apply and targets:
            con.execute("""
                UPDATE shadow_recommendations AS s
                SET status = 'VOID',
                    virtual_payout = 0.0,
                    virtual_profit = 0.0
                WHERE CAST(s.race_date AS VARCHAR) = '2026-12-26'
                  AND s.rule_ver = 'ev_m_v2'
                  AND COALESCE(s.status, 'PENDING') = 'PENDING'
                  AND NOT EXISTS (
                      SELECT 1
                      FROM rt_race_results rt
                      WHERE CAST(rt.race_id AS VARCHAR) = CAST(s.race_id AS VARCHAR)
                        AND rt.horse_num = s.horse_num
                  )
            """)
            con.execute("COMMIT")
        else:
            con.execute("ROLLBACK")

        rem = con.execute("""
            SELECT status, COUNT(*)
            FROM shadow_recommendations
            WHERE CAST(race_date AS VARCHAR) = '2026-12-26'
              AND rule_ver = 'ev_m_v2'
            GROUP BY status
            ORDER BY status
        """).fetchall()
        print("12/26 ev_m_v2 status counts:", rem)
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()

if __name__ == "__main__":
    main()