from __future__ import annotations

import argparse
from datetime import date, datetime
import duckdb
import numpy as np
import pandas as pd

DEFAULT_DB = r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb"
RULE_VERSION = "C_HYBRID_MIX_v1"

STAGES = {
    0: 100,
    1: 100,
    2: 200,
    3: 300,
    4: 500,
}

def pick_first_col(cols: list[str], candidates: list[str]) -> str | None:
    lower_map = {c.lower(): c for c in cols}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    return None

def list_tables(con: duckdb.DuckDBPyConnection) -> set[str]:
    rows = con.execute("SHOW TABLES").fetchall()
    return {str(r[0]) for r in rows}

def load_live_odds(con: duckdb.DuckDBPyConnection, run_date: str, table_override: str | None = None) -> tuple[pd.DataFrame, str]:
    tables = list_tables(con)
    candidates = [table_override] if table_override else ["odds_snapshots_5m", "live_odds"]
    target_tbl = next((t for t in candidates if t and t in tables), None)
    if target_tbl is None:
        raise RuntimeError(f"オッズテーブルが見つかりません。確認候補={candidates}, 既存={sorted(tables)}")

    cols = [str(r[1]) for r in con.execute(f"PRAGMA table_info('{target_tbl}')").fetchall()]
    rid_col = pick_first_col(cols, ["race_id"])
    num_col = pick_first_col(cols, ["horse_num", "umaban", "horse_no"])
    hid_col = pick_first_col(cols, ["horse_id", "hid10"])
    odds_col = pick_first_col(cols, ["odds", "win_odds", "tan_odds"])
    ts_col = pick_first_col(cols, ["snapshot_at", "captured_at", "updated_at", "fetched_at", "created_at"])

    if not rid_col or not num_col or not odds_col:
        raise RuntimeError(f"{target_tbl} に必須列がありません: cols={cols}")

    hid_expr = f"REGEXP_EXTRACT(CAST({hid_col} AS VARCHAR), '(\\d{{10}})', 1)" if hid_col else "NULL"
    ts_expr = f"CAST({ts_col} AS TIMESTAMP)" if ts_col else "CURRENT_TIMESTAMP"

    d_compact = run_date.replace("-", "")
    if ts_col:
        date_filter = f"WHERE CAST({ts_col} AS DATE) = DATE '{run_date}' OR SUBSTR(CAST({rid_col} AS VARCHAR), 1, 8) = '{d_compact}'"
    else:
        date_filter = f"WHERE SUBSTR(CAST({rid_col} AS VARCHAR), 1, 8) = '{d_compact}'"

    raw = con.execute(f"""
        SELECT
            CAST({rid_col} AS VARCHAR) AS race_id,
            TRY_CAST({num_col} AS INT) AS horse_num,
            {hid_expr} AS hid10,
            TRY_CAST({odds_col} AS DOUBLE) AS odds,
            {ts_expr} AS snapshot_at
        FROM {target_tbl}
        {date_filter}
    """).df()

    if raw.empty:
        return raw, target_tbl

    raw = raw.dropna(subset=["race_id", "horse_num", "odds"])
    raw = raw[raw["odds"] > 0].copy()
    raw = raw.sort_values("snapshot_at", ascending=False).drop_duplicates(subset=["race_id", "horse_num"], keep="first")
    return raw.reset_index(drop=True), target_tbl

def load_prev_features(con: duckdb.DuckDBPyConnection, hid_list: list[str], cutoff_date_compact: str) -> pd.DataFrame:
    if not hid_list:
        return pd.DataFrame(columns=["hid10", "prev_runs", "fin_delta", "c4_delta", "prev_top3"])

    tables = list_tables(con)
    placeholders = ",".join(["?"] * len(hid_list))
    frames = []

    if "race_results" in tables:
        rr_cols = {str(r[1]).lower() for r in con.execute("PRAGMA table_info('race_results')").fetchall()}
        c4_expr = "TRY_CAST(corner4_pos AS DOUBLE)" if "corner4_pos" in rr_cols else ("TRY_CAST(c4 AS DOUBLE)" if "c4" in rr_cols else "NULL")
        hid_expr = "REGEXP_EXTRACT(CAST(horse_id AS VARCHAR), '(\\d{10})', 1)" if "horse_id" in rr_cols else "CAST(horse_id_10 AS VARCHAR)"
        rr_df = con.execute(f"""
            SELECT
                CAST(race_id AS VARCHAR) AS race_id,
                {hid_expr} AS hid10,
                TRY_CAST(finish_pos AS INT) AS finish_pos,
                {c4_expr} AS c4
            FROM race_results
            WHERE {hid_expr} IN ({placeholders})
              AND SUBSTR(CAST(race_id AS VARCHAR), 1, 8) < ?
              AND TRY_CAST(finish_pos AS INT) BETWEEN 1 AND 18
        """, [*hid_list, cutoff_date_compact]).df()
        if not rr_df.empty:
            frames.append(rr_df)

    covered_hids = set(frames[0]["hid10"].dropna().unique()) if frames else set()
    missing_hids = [h for h in hid_list if h not in covered_hids]
    if missing_hids and "horse_full_results" in tables:
        ph2 = ",".join(["?"] * len(missing_hids))
        hfr_df = con.execute(f"""
            SELECT
                CAST(race_id AS VARCHAR) AS race_id,
                REGEXP_EXTRACT(CAST(horse_id_10 AS VARCHAR), '(\\d{10})', 1) AS hid10,
                TRY_CAST(finish_pos AS INT) AS finish_pos,
                TRY_CAST(c4 AS DOUBLE) AS c4
            FROM horse_full_results
            WHERE REGEXP_EXTRACT(CAST(horse_id_10 AS VARCHAR), '(\\d{10})', 1) IN ({ph2})
              AND SUBSTR(CAST(race_id AS VARCHAR), 1, 8) < ?
              AND TRY_CAST(finish_pos AS INT) BETWEEN 1 AND 18
        """, [*missing_hids, cutoff_date_compact]).df()
        if not hfr_df.empty:
            frames.append(hfr_df)

    if not frames:
        return pd.DataFrame(columns=["hid10", "prev_runs", "fin_delta", "c4_delta", "prev_top3"])

    hist = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["race_id", "hid10"], keep="first")
    hist = hist.sort_values(["hid10", "race_id"]).reset_index(drop=True)
    grp = hist.groupby("hid10", sort=False)
    prev1_fin = grp["finish_pos"].shift(1)
    prev2_fin = grp["finish_pos"].shift(2)
    prev1_c4 = grp["c4"].shift(1)
    prev2_c4 = grp["c4"].shift(2)

    out = pd.DataFrame({
        "hid10": hist["hid10"],
        "prev_runs": grp["finish_pos"].cumcount() + 1,
        "fin_delta": (prev2_fin - prev1_fin).fillna(0.0),
        "c4_delta": (prev2_c4 - prev1_c4).fillna(0.0),
        "prev_top3": (prev1_fin <= 3).astype(float),
    })
    return out.groupby("hid10", as_index=False).last()


def zscore_series(s: pd.Series) -> pd.Series:
    std = s.std()
    if std == 0 or np.isnan(std):
        return pd.Series(0.0, index=s.index)
    return ((s - s.mean()) / std).fillna(0.0)

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--table", default=None)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    con = duckdb.connect(args.db, read_only=False)

    st_row = con.execute(
        "SELECT current_stage FROM shadow_axis_o3_20_mix3_state WHERE rule_version = ?",
        [RULE_VERSION],
    ).fetchone()
    cur_stage = int(st_row[0]) if st_row else 0
    stake_per_pt = STAGES.get(cur_stage, 100)
    total_stake = stake_per_pt * 3

    odds_df, src_tbl = load_live_odds(con, args.date, args.table)
    if odds_df.empty:
        print(f"[REGISTER] date={args.date} table={src_tbl}: 対象オッズデータなし")
        con.close()
        return

    hid_list = sorted({str(x) for x in odds_df["hid10"].dropna().tolist() if str(x)})
    feat_df = load_prev_features(con, hid_list, args.date.replace("-", ""))

    merged = odds_df.merge(feat_df, on="hid10", how="left")
    merged = merged[merged["prev_runs"].fillna(0) >= 2].copy()
    if merged.empty:
        print(f"[REGISTER] date={args.date} table={src_tbl}: 前走2走以上の出走馬がマッチせず（hid10件数={len(hid_list)}）")
        con.close()
        return

    picks = []
    for rid, g in merged.groupby("race_id", sort=True):
        if len(g) < 4:
            continue
        g = g.copy()
        inv = 1.0 / g["odds"]
        g["p_fair"] = inv / inv.sum()
        g["delta_score"] = (
            0.5 * zscore_series(g["fin_delta"].fillna(0.0))
            + 0.3 * zscore_series(g["c4_delta"].fillna(0.0))
            + 0.2 * zscore_series(g["prev_top3"].fillna(0.0))
        ).clip(-2.5, 2.5)
        p_cal = np.clip(g["p_fair"].to_numpy(dtype=float) * (1.0 + args.alpha * g["delta_score"].to_numpy(dtype=float)), 1e-5, 1.0)
        g["ev_norm"] = p_cal * g["odds"].to_numpy(dtype=float)

        cand = g[(g["ev_norm"] >= 1.0) & (g["odds"].between(3.0, 20.0))]
        if cand.empty:
            continue
        axis = cand.sort_values("ev_norm", ascending=False).iloc[0]
        pool = g[g["horse_num"] != axis["horse_num"]]
        if len(pool) < 3:
            continue
        p1 = pool.sort_values("p_fair", ascending=False).head(1)
        rem = pool.drop(p1.index).sort_values("delta_score", ascending=False).head(2)
        partners = pd.concat([p1, rem], axis=0)
        if len(partners) < 3:
            continue

        snap_at = axis["snapshot_at"]
        if pd.isna(snap_at):
            snap_at = datetime.now()

        picks.append({
            "run_date": args.date,
            "race_id": str(rid),
            "rule_version": RULE_VERSION,
            "stage": cur_stage,
            "odds_snapshot_at": snap_at,
            "axis_hid10": str(axis["hid10"]) if pd.notna(axis["hid10"]) else None,
            "axis_num": int(axis["horse_num"]),
            "axis_odds_live": float(axis["odds"]),
            "axis_p_fair": float(axis["p_fair"]),
            "axis_delta_score": float(axis["delta_score"]),
            "axis_ev_norm": float(axis["ev_norm"]),
            "partner1_num": int(partners.iloc[0]["horse_num"]),
            "partner2_num": int(partners.iloc[1]["horse_num"]),
            "partner3_num": int(partners.iloc[2]["horse_num"]),
            "q_odds_live_min": None,
            "stake_per_pt": stake_per_pt,
            "total_stake": total_stake,
        })

    print(f"[REGISTER] date={args.date} source={src_tbl} stage={cur_stage} candidates={len(picks)}")
    inserted = 0
    for p in picks:
        print(
            f"  [{p['race_id']}] axis={p['axis_num']} (odds={p['axis_odds_live']:.1f}, ev={p['axis_ev_norm']:.3f}) "
            f"-> partners={p['partner1_num']},{p['partner2_num']},{p['partner3_num']} | stake={p['total_stake']}"
        )
        if args.dry_run:
            continue
        before = con.execute("SELECT COUNT(*) FROM shadow_axis_o3_20_mix3 WHERE race_id = ?", [p["race_id"]]).fetchone()[0]
        con.execute("""
            INSERT INTO shadow_axis_o3_20_mix3 (
                run_date, race_id, rule_version, stage, odds_snapshot_at,
                axis_hid10, axis_num, axis_odds_live, axis_p_fair, axis_delta_score, axis_ev_norm,
                partner1_num, partner2_num, partner3_num, q_odds_live_min,
                stake_per_pt, total_stake
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (race_id) DO NOTHING
        """, [
            p["run_date"], p["race_id"], p["rule_version"], p["stage"], p["odds_snapshot_at"],
            p["axis_hid10"], p["axis_num"], p["axis_odds_live"], p["axis_p_fair"], p["axis_delta_score"], p["axis_ev_norm"],
            p["partner1_num"], p["partner2_num"], p["partner3_num"], p["q_odds_live_min"],
            p["stake_per_pt"], p["total_stake"],
        ])
        after = con.execute("SELECT COUNT(*) FROM shadow_axis_o3_20_mix3 WHERE race_id = ?", [p["race_id"]]).fetchone()[0]
        if after > before:
            inserted += 1

    if not args.dry_run:
        print(f"[REGISTER] 新規INSERT件数={inserted} (既存スキップ={len(picks) - inserted})")

    con.close()

if __name__ == "__main__":
    main()
