from pathlib import Path
import duckdb

DB_PATH = Path(r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb")

def detect_cols(con: duckdb.DuckDBPyConnection) -> tuple[str, str, str | None]:
    cols = {r[1] for r in con.execute("PRAGMA table_info('shadow_recommendations')").fetchall()}
    hcol = "horse_num" if "horse_num" in cols else ("hnum" if "hnum" in cols else None)
    tcol = "tier_code" if "tier_code" in cols else ("tier" if "tier" in cols else None)
    scol = "status" if "status" in cols else None
    if not hcol or not tcol:
        raise RuntimeError(f"Missing required cols in shadow_recommendations: {sorted(cols)}")
    return hcol, tcol, scol

def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        hcol, tcol, scol = detect_cols(con)
        print(f"Detected cols: horse={hcol}, tier={tcol}, status={scol}\n")

        no_odds_sql = f"""
        WITH odds_summary AS (
            SELECT
                race_id,
                horse_num,
                COUNT(*) AS snap_cnt,
                MAX(CASE WHEN stage = '5m' THEN 1 ELSE 0 END) AS has_5m_stage,
                STRING_AGG(DISTINCT COALESCE(stage, 'NULL'), ',' ORDER BY COALESCE(stage, 'NULL')) AS stages
            FROM odds_snapshots_5m
            GROUP BY race_id, horse_num
        ),
        no_odds_1227 AS (
            SELECT
                s.race_id,
                COALESCE(p.race_label, s.race_id) AS race_label,
                s.{hcol} AS hnum,
                s.{tcol} AS tier_val,
                COALESCE(s.virtual_stake, 0.0) AS virtual_stake,
                os.snap_cnt,
                COALESCE(os.has_5m_stage, 0) AS has_5m_stage,
                COALESCE(os.stages, 'NONE') AS stages
            FROM shadow_recommendations s
            LEFT JOIN predictions p
              ON s.race_id = p.race_id AND s.{hcol} = p.hnum
            LEFT JOIN odds_summary os
              ON s.race_id = os.race_id AND s.{hcol} = os.horse_num
            WHERE CAST(s.race_date AS VARCHAR) = '2026-12-27'
              AND s.rule_ver = 'ev_m_v2'
              AND (UPPER(COALESCE(s.{tcol}, '')) = 'NO_ODDS' OR os.snap_cnt IS NULL OR os.snap_cnt = 0)
        )
        SELECT
            race_id,
            race_label,
            COUNT(*) AS n_no_odds,
            SUM(CASE WHEN snap_cnt > 0 THEN 1 ELSE 0 END) AS has_other_snap,
            SUM(CASE WHEN snap_cnt IS NULL OR snap_cnt = 0 THEN 1 ELSE 0 END) AS zero_snap,
            MIN(stages) AS stages_sample
        FROM no_odds_1227
        GROUP BY race_id, race_label
        ORDER BY n_no_odds DESC, race_id
        """

        status_filter = f"AND COALESCE(s.{scol}, 'PENDING') = 'PENDING'" if scol else "AND s.virtual_payout IS NULL"
        status_expr = f"COALESCE(s.{scol}, 'PENDING')" if scol else "CASE WHEN s.virtual_payout IS NULL THEN 'PENDING' ELSE 'SETTLED' END"

        pending_sql = f"""
        WITH rt_races AS (
            SELECT DISTINCT race_id FROM rt_race_results
        )
        SELECT
            s.race_id,
            COALESCE(p.race_label, s.race_id) AS race_label,
            s.{hcol} AS hnum,
            s.{tcol} AS tier_val,
            COALESCE(s.virtual_stake, 0.0) AS virtual_stake,
            {status_expr} AS status_val,
            (rr.race_id IS NOT NULL) AS race_in_rt,
            (rt.horse_num IS NOT NULL) AS horse_in_rt,
            rt.finish_rank,
            rt.win_payout,
            rt.place_payout,
            CASE
                WHEN rr.race_id IS NULL THEN 'RT_RACE_MISSING'
                WHEN rt.horse_num IS NULL THEN 'HORSE_MISSING_OR_SCRATCHED'
                WHEN rt.finish_rank IS NULL THEN 'FINISH_RANK_NULL_OR_CANCEL'
                ELSE 'READY_BUT_UNSETTLED'
            END AS reason
        FROM shadow_recommendations s
        LEFT JOIN predictions p
          ON s.race_id = p.race_id AND s.{hcol} = p.hnum
        LEFT JOIN rt_races rr
          ON s.race_id = rr.race_id
        LEFT JOIN rt_race_results rt
          ON s.race_id = rt.race_id AND s.{hcol} = rt.horse_num
        WHERE CAST(s.race_date AS VARCHAR) = '2026-12-26'
          AND s.rule_ver = 'ev_m_v2'
          {status_filter}
        ORDER BY reason, s.race_id, s.{hcol}
        """

        print("=== 1. 2026-12-27 NO_ODDS by Race ===")
        rows_no = con.execute(no_odds_sql).fetchall()
        total_no = sum(r[2] for r in rows_no)
        print(f"races={len(rows_no)} total_no_odds={total_no}")
        print("race_id | race_label | n | other_snap | zero_snap | stages")
        for r in rows_no:
            print(r)

        print("\n=== 2. 2026-12-26 PENDING Cause Summary ===")
        rows_p = con.execute(pending_sql).fetchall()
        print(f"total_pending_1226={len(rows_p)}")
        by_reason = {}
        for r in rows_p:
            reason = r[-1]
            by_reason[reason] = by_reason.get(reason, 0) + 1
        print("by_reason:", by_reason)
        print("race_id | race_label | hnum | tier | stake | race_in_rt | horse_in_rt | rank | reason")
        for r in rows_p:
            print((r[0], r[1], r[2], r[3], r[4], r[6], r[7], r[8], r[11]))
    finally:
        con.close()

if __name__ == "__main__":
    main()