from __future__ import annotations

import argparse
import re
import duckdb
import numpy as np
import pandas as pd

DEFAULT_DB = r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb"
RULE_VERSION = "C_HYBRID_MIX_v1"
INIT_BANKROLL = 300_000

# (stage, stake_per_pt, promote_at, demote_below)
STAGES = [
    (0, 100, None, None),      # シャドウ（仮想300円/R = 100円×3点）
    (1, 100, None, 220_000),   # 初期実戦
    (2, 200, 450_000, 380_000),
    (3, 300, 650_000, 550_000),
    (4, 500, 1_000_000, 850_000),
]

DDL_SHADOW = """
CREATE TABLE IF NOT EXISTS shadow_axis_o3_20_mix3 (
    run_date            DATE,
    race_id             VARCHAR PRIMARY KEY,
    rule_version        VARCHAR DEFAULT 'C_HYBRID_MIX_v1',
    stage               INTEGER DEFAULT 0,
    odds_snapshot_at    TIMESTAMP,
    axis_hid10          VARCHAR,
    axis_num            INTEGER,
    axis_odds_live      DOUBLE,
    axis_p_fair         DOUBLE,
    axis_delta_score    DOUBLE,
    axis_ev_norm        DOUBLE,
    partner1_num        INTEGER,
    partner2_num        INTEGER,
    partner3_num        INTEGER,
    q_odds_live_min     DOUBLE,
    stake_per_pt        INTEGER DEFAULT 100,
    total_stake         INTEGER DEFAULT 300,
    axis_odds_final     DOUBLE,
    axis_finish_pos     INTEGER,
    partner_hits        VARCHAR,
    is_hit              INTEGER,
    quinella_pay_100    INTEGER,
    return_yen          INTEGER,
    pnl_yen             INTEGER,
    bankroll_after      INTEGER,
    settled_at          TIMESTAMP
);
"""

DDL_STATE = """
CREATE TABLE IF NOT EXISTS shadow_axis_o3_20_mix3_state (
    rule_version        VARCHAR PRIMARY KEY,
    current_stage       INTEGER,
    bankroll            INTEGER,
    peak_bankroll       INTEGER,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

def parse_yen(s: object) -> int:
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return 0
    m = re.search(r"([\d,]+)", str(s))
    return int(m.group(1).replace(",", "")) if m else 0

def stage_stake_per_pt(stage: int) -> int:
    for st, spp, _, _ in STAGES:
        if st == stage:
            return spp
    return 100

def evaluate_stage_transition(
    current_stage: int,
    bankroll: int,
    peak_bankroll: int,
    recent_100_roi: float | None,
    recent_100_n: int,
) -> tuple[int, str]:
    dd_pct = ((peak_bankroll - bankroll) / peak_bankroll * 100.0) if peak_bankroll > 0 else 0.0

    if current_stage >= 1 and recent_100_n >= 100 and recent_100_roi is not None and recent_100_roi < 75.0:
        return 0, f"CB発動: 直近100R ROI={recent_100_roi:.1f}% (<75%) -> Stage 0(シャドウ)へ退避"
    if current_stage >= 1 and dd_pct > 25.0:
        return 0, f"CB発動: ピーク比DD={dd_pct:.1f}% (>25%) -> Stage 0(シャドウ)へ退避"

    if current_stage == 0:
        if recent_100_n >= 100 and recent_100_roi is not None and recent_100_roi >= 100.0:
            return 1, f"昇格候補: シャドウ直近100R ROI={recent_100_roi:.1f}% (>=100%) -> Stage 1"
        if recent_100_roi is not None:
            return 0, f"維持: Stage 0 (直近{recent_100_n}R ROI={recent_100_roi:.1f}%)"
        return 0, f"維持: Stage 0 (確定{recent_100_n}R)"

    demote_map = {st: dem for st, _, _, dem in STAGES}
    dem_line = demote_map.get(current_stage)
    if dem_line is not None and bankroll < dem_line:
        next_st = current_stage - 1
        return next_st, f"降格: 残高 {bankroll:,}円 < {dem_line:,}円 -> Stage {next_st}"

    for st, _, prom, _ in STAGES:
        if st == current_stage + 1 and prom is not None and bankroll >= prom:
            return st, f"昇格: 残高 {bankroll:,}円 >= {prom:,}円 -> Stage {st}"

    return current_stage, f"維持: Stage {current_stage} (残高 {bankroll:,}円)"

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--init-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    con = duckdb.connect(args.db, read_only=False)
    con.execute(DDL_SHADOW)
    con.execute(DDL_STATE)

    state_row = con.execute(
        "SELECT current_stage, bankroll, peak_bankroll FROM shadow_axis_o3_20_mix3_state WHERE rule_version = ?",
        [RULE_VERSION],
    ).fetchone()
    if state_row is None:
        con.execute(
            "INSERT INTO shadow_axis_o3_20_mix3_state (rule_version, current_stage, bankroll, peak_bankroll) VALUES (?, 0, ?, ?)",
            [RULE_VERSION, INIT_BANKROLL, INIT_BANKROLL],
        )
        cur_stage, bankroll, peak_bankroll = 0, INIT_BANKROLL, INIT_BANKROLL
    else:
        cur_stage, bankroll, peak_bankroll = int(state_row[0]), int(state_row[1]), int(state_row[2])

    print(f"[INIT] table=shadow_axis_o3_20_mix3 ready | stage={cur_stage} | bankroll={bankroll:,}円 | peak={peak_bankroll:,}円")
    if args.init_only:
        con.close()
        return

    unsettled = con.execute("""
        SELECT
            s.race_id,
            s.run_date,
            s.axis_num,
            s.partner1_num,
            s.partner2_num,
            s.partner3_num,
            s.stake_per_pt,
            s.total_stake,
            p.quinella_pay
        FROM shadow_axis_o3_20_mix3 s
        INNER JOIN race_payouts p
            ON CAST(s.race_id AS VARCHAR) = CAST(p.race_id AS VARCHAR)
        WHERE s.is_hit IS NULL
          AND s.rule_version = ?
        ORDER BY s.run_date ASC, s.race_id ASC
    """, [RULE_VERSION]).df()

    if unsettled.empty:
        print("[SETTLE] 未精算の確定対象レコードはありません。")
    else:
        rids = unsettled["race_id"].astype(str).tolist()
        placeholders = ",".join(["?"] * len(rids))
        res_df = con.execute(f"""
            SELECT
                CAST(race_id AS VARCHAR) AS race_id,
                TRY_CAST(horse_num AS INT) AS horse_num,
                TRY_CAST(finish_rank AS INT) AS finish_pos,
                CAST(NULL AS DOUBLE) AS odds
            FROM rt_race_results
            WHERE CAST(race_id AS VARCHAR) IN ({placeholders})
        """, rids).df()

        settled_cnt = 0
        for _, row in unsettled.iterrows():
            rid = str(row["race_id"])
            axis_num = int(row["axis_num"])
            partners = [int(row["partner1_num"]), int(row["partner2_num"]), int(row["partner3_num"])]
            spp = int(row["stake_per_pt"])
            total_stake = int(row["total_stake"])
            q_pay_100 = parse_yen(row["quinella_pay"])

            r_sub = res_df[res_df["race_id"] == rid]
            if r_sub.empty:
                continue

            pos_map = {int(r["horse_num"]): r["finish_pos"] for _, r in r_sub.iterrows() if pd.notna(r["horse_num"])}
            odds_map = {int(r["horse_num"]): float(r["odds"]) for _, r in r_sub.iterrows() if pd.notna(r["horse_num"]) and pd.notna(r["odds"])}

            axis_pos = pos_map.get(axis_num)
            axis_odds_final = odds_map.get(axis_num)

            if axis_pos is None or pd.isna(axis_pos):
                is_hit = -1
                partner_hits_str = None
                ret_yen = total_stake
                pnl_yen = 0
            else:
                hit_partners = [p for p in partners if pos_map.get(p) in (1, 2)]
                top2_nums = {axis_num} | set(partners)
                top2_actual = {int(r["horse_num"]) for _, r in r_sub.iterrows() if r["finish_pos"] in (1, 2) and pd.notna(r["horse_num"])}
                is_hit = 1 if (len(top2_actual) >= 2 and top2_actual.issubset(top2_nums) and q_pay_100 > 0) else 0
                partner_hits_str = ",".join(str(x) for x in hit_partners) if hit_partners else None
                ret_yen = int(round(spp * (q_pay_100 / 100.0))) if is_hit == 1 else 0
                pnl_yen = ret_yen - total_stake

            bankroll += pnl_yen
            peak_bankroll = max(peak_bankroll, bankroll)
            settled_cnt += 1

            print(
                f"  [{rid}] axis={axis_num} (pos={axis_pos}) | is_hit={is_hit} | "
                f"pay100={q_pay_100} | pnl={pnl_yen:+d} | bank={bankroll:,}"
            )

            if not args.dry_run:
                con.execute("""
                    UPDATE shadow_axis_o3_20_mix3
                    SET axis_odds_final = ?,
                        axis_finish_pos = ?,
                        partner_hits = ?,
                        is_hit = ?,
                        quinella_pay_100 = ?,
                        return_yen = ?,
                        pnl_yen = ?,
                        bankroll_after = ?,
                        settled_at = CURRENT_TIMESTAMP
                    WHERE race_id = ?
                """, [
                    axis_odds_final,
                    int(axis_pos) if axis_pos is not None and not pd.isna(axis_pos) else None,
                    partner_hits_str,
                    is_hit,
                    q_pay_100,
                    ret_yen,
                    pnl_yen,
                    bankroll,
                    rid,
                ])

        print(f"[SETTLE] 精算件数={settled_cnt} | 更新後残高={bankroll:,}円 | ピーク={peak_bankroll:,}円")

    recent = con.execute("""
        SELECT total_stake, return_yen, pnl_yen, is_hit
        FROM shadow_axis_o3_20_mix3
        WHERE rule_version = ?
          AND is_hit IN (0, 1)
        ORDER BY run_date DESC, race_id DESC
        LIMIT 100
    """, [RULE_VERSION]).df()

    n_rec = len(recent)
    rec_cost = int(recent["total_stake"].sum()) if n_rec > 0 else 0
    rec_ret = int(recent["return_yen"].sum()) if n_rec > 0 else 0
    rec_roi = (rec_ret / rec_cost * 100.0) if rec_cost > 0 else None

    next_stage, reason = evaluate_stage_transition(cur_stage, bankroll, peak_bankroll, rec_roi, n_rec)
    print(f"[STAGE] {reason} (次回1点単価={stage_stake_per_pt(next_stage)}円 / 3点計{stage_stake_per_pt(next_stage)*3}円)")

    if not args.dry_run:
        con.execute("""
            UPDATE shadow_axis_o3_20_mix3_state
            SET current_stage = ?,
                bankroll = ?,
                peak_bankroll = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE rule_version = ?
        """, [next_stage, bankroll, peak_bankroll, RULE_VERSION])

    con.close()

if __name__ == "__main__":
    main()


def load_results_with_hfr_fallback(con: duckdb.DuckDBPyConnection, race_ids: list[str]) -> pd.DataFrame:
    """rt_race_results / race_results を優先し、欠損分を horse_full_results で補完する。"""
    if not race_ids:
        return pd.DataFrame(columns=["race_id", "hid10", "finish_pos"])
    tables = {str(r[0]) for r in con.execute("SHOW TABLES").fetchall()}
    ph = ",".join(["?"] * len(race_ids))
    frames = []
    for tbl, hid_col in [("rt_race_results", "horse_id"), ("race_results", "horse_id"), ("horse_full_results", "horse_id_10")]:
        if tbl not in tables:
            continue
        cols = {str(r[1]).lower() for r in con.execute(f"PRAGMA table_info('{tbl}')").fetchall()}
        hcol = hid_col if hid_col in cols else ("horse_id_10" if "horse_id_10" in cols else "horse_id")
        df = con.execute(f"""
            SELECT CAST(race_id AS VARCHAR) AS race_id,
                   REGEXP_EXTRACT(CAST({hcol} AS VARCHAR), '(\\d{{10}})', 1) AS hid10,
                   TRY_CAST(finish_pos AS INT) AS finish_pos
            FROM {tbl}
            WHERE CAST(race_id AS VARCHAR) IN ({ph})
              AND TRY_CAST(finish_pos AS INT) BETWEEN 1 AND 18
        """, race_ids).df()
        if not df.empty:
            frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["race_id", "hid10", "finish_pos"])
    return pd.concat(frames, ignore_index=True).drop_duplicates(subset=["race_id", "hid10"], keep="first")
