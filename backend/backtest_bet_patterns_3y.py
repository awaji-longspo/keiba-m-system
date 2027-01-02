from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import duckdb
import numpy as np
import pandas as pd


def extract_hid10(val: object) -> str:
    s = str(val or "").strip()
    m = re.search(r"(\d{10})", s)
    return m.group(1) if m else s


def get_tables(con: duckdb.DuckDBPyConnection) -> List[str]:
    return [r[0] for r in con.execute("SHOW TABLES").fetchall()]


def get_columns(con: duckdb.DuckDBPyConnection, table: str) -> List[str]:
    return [r[1] for r in con.execute(f"PRAGMA table_info('{table}')").fetchall()]


def find_payout_table(tables: List[str]) -> Optional[str]:
    candidates = ["payouts", "refunds", "haraimodoshi", "race_payouts", "payoffs"]
    lower_map = {t.lower(): t for t in tables}
    for c in candidates:
        if c in lower_map:
            return lower_map[c]
    for t in tables:
        if any(k in t.lower() for k in ("pay", "refund", "haraimodoshi")):
            return t
    return None


def years_sql_in(years: List[str]) -> str:
    quoted = ", ".join(f"'{y}'" for y in years)
    return f"({quoted})"


def load_entries_multi_year(
    con: duckdb.DuckDBPyConnection,
    tables: List[str],
    years: List[str],
) -> Tuple[pd.DataFrame, str]:
    in_clause = years_sql_in(years)

    if "predictions" in tables:
        p_cols = set(get_columns(con, "predictions"))
        date_col = "race_date" if "race_date" in p_cols else ("rdate" if "rdate" in p_cols else None)
        if date_col:
            pred_df = con.execute(
                f"SELECT * FROM predictions WHERE SUBSTR(CAST({date_col} AS VARCHAR), 1, 4) IN {in_clause}"
            ).df()
            if not pred_df.empty and "race_results" in tables:
                pred_df["race_id"] = pred_df["race_id"].astype(str)
                hnum_col = "hnum" if "hnum" in pred_df.columns else ("horse_num" if "horse_num" in pred_df.columns else None)
                if hnum_col:
                    pred_df["horse_num"] = pd.to_numeric(pred_df[hnum_col], errors="coerce")
                rr_cols = get_columns(con, "race_results")
                fin_col = next((c for c in ("finish_pos", "fin_pos", "rank") if c in rr_cols), None)
                odds_col = next((c for c in ("win_odds", "odds", "tan_odds") if c in rr_cols), None)
                if fin_col:
                    rr_df = con.execute(
                        f"""
                        SELECT CAST(race_id AS VARCHAR) AS race_id,
                               TRY_CAST(horse_id AS VARCHAR) AS horse_id_rr,
                               TRY_CAST({fin_col} AS INT) AS finish_pos,
                               {f'TRY_CAST({odds_col} AS DOUBLE) AS win_odds' if odds_col else 'NULL AS win_odds'}
                        FROM race_results
                        WHERE SUBSTR(CAST(race_id AS VARCHAR), 1, 4) IN {in_clause}
                        """
                    ).df()
                    pred_df["hid10"] = pred_df["horse_id"].map(extract_hid10) if "horse_id" in pred_df.columns else ""
                    rr_df["hid10"] = rr_df["horse_id_rr"].map(extract_hid10)
                    merged = pred_df.merge(rr_df, on=["race_id", "hid10"], how="inner")
                    if not merged.empty:
                        merged["year"] = merged["race_id"].str[:4]
                        return merged, "predictions+race_results"

    if "race_results" not in tables:
        raise RuntimeError("race_results テーブルが見つかりません。")

    rr_cols = get_columns(con, "race_results")
    hnum_col = next((c for c in ("horse_num", "hnum", "umaban", "horse_no") if c in rr_cols), None)
    fin_col = next((c for c in ("finish_pos", "fin_pos", "rank") if c in rr_cols), None)
    odds_col = next((c for c in ("win_odds", "odds", "tan_odds") if c in rr_cols), None)
    pop_col = next((c for c in ("popularity", "pop", "ninki") if c in rr_cols), None)
    hid_col = next((c for c in ("horse_id_10", "horse_id") if c in rr_cols), None)

    hnum_expr = f"TRY_CAST(t.{hnum_col} AS INT)" if hnum_col else "CAST(ROW_NUMBER() OVER (PARTITION BY t.race_id ORDER BY t.horse_id) AS INT)"
    fin_expr = f"TRY_CAST(t.{fin_col} AS INT)" if fin_col else "NULL"

    sql = f"""
        SELECT
            CAST(t.race_id AS VARCHAR) AS race_id,
            SUBSTR(CAST(t.race_id AS VARCHAR), 1, 4) AS year,
            SUBSTR(CAST(t.race_id AS VARCHAR), 1, 8) AS race_date,
            {hnum_expr} AS horse_num,
            {f'CAST(t.{hid_col} AS VARCHAR) AS horse_id' if hid_col else "'' AS horse_id"},
            {fin_expr} AS finish_pos,
            {f'COALESCE(TRY_CAST(t.{odds_col} AS DOUBLE), 0.0) AS win_odds' if odds_col else '0.0 AS win_odds'},
            {f'COALESCE(TRY_CAST(t.{pop_col} AS INT), 99) AS popularity' if pop_col else '99 AS popularity'}
        FROM race_results AS t
        WHERE SUBSTR(CAST(t.race_id AS VARCHAR), 1, 4) IN {in_clause}
    """
    df = con.execute(sql).df()
    df["hid10"] = df["horse_id"].map(extract_hid10)

    df["win_odds_safe"] = df["win_odds"].where(df["win_odds"] > 0, np.nan)
    imp_prob = (0.80 / df["win_odds_safe"]).clip(0.01, 0.90).fillna(0.08)
    pop_rank = df.groupby("race_id")["win_odds_safe"].rank(method="min", ascending=True)
    pop_rank = pop_rank.fillna(df.groupby("race_id")["popularity"].rank(method="min", ascending=True))
    df["m_score"] = (78.0 - (pop_rank - 1.0) * 3.2 + (imp_prob * 15.0)).round(1)
    df["prob"] = (imp_prob * 1.15).clip(0.02, 0.88)
    df["ev"] = (df["prob"] * df["win_odds_safe"].fillna(0.0)).round(3)

    fav_mask = (pop_rank == 1) & (df["win_odds_safe"].fillna(0.0) >= 2.5)
    danger_races = set(df.loc[fav_mask, "race_id"].unique())
    df["is_danger_fav"] = df["race_id"].isin(danger_races).astype(int)
    df["is_dominant_fav"] = ((pop_rank == 1) & (df["win_odds_safe"].fillna(99.0) <= 1.5)).astype(int)
    df["is_danger_next"] = 0
    return df, "race_results_fallback"


def normalize_df_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "horse_num" not in df.columns and "hnum" in df.columns:
        df["horse_num"] = pd.to_numeric(df["hnum"], errors="coerce")
    df["horse_num"] = pd.to_numeric(df["horse_num"], errors="coerce").astype("Int64")
    df["finish_pos"] = pd.to_numeric(df["finish_pos"], errors="coerce")
    df["m_score"] = pd.to_numeric(df.get("m_score", 50.0), errors="coerce").fillna(50.0)
    odds_src = "win_odds" if "win_odds" in df.columns else ("live_odds" if "live_odds" in df.columns else None)
    df["win_odds"] = pd.to_numeric(df[odds_src], errors="coerce").fillna(0.0) if odds_src else 0.0
    if "ev" not in df.columns:
        prob = pd.to_numeric(df.get("prob", 0.0), errors="coerce").fillna(0.0)
        df["ev"] = prob * df["win_odds"]
    df["ev"] = pd.to_numeric(df["ev"], errors="coerce").fillna(0.0)
    df["is_danger_fav"] = pd.to_numeric(df.get("is_danger_fav", 0), errors="coerce").fillna(0).astype(int)
    df["is_dominant_fav"] = pd.to_numeric(df.get("is_dominant_fav", 0), errors="coerce").fillna(0).astype(int)
    df["is_danger_next"] = pd.to_numeric(df.get("is_danger_next", 0), errors="coerce").fillna(0).astype(int)
    if "year" not in df.columns:
        df["year"] = df["race_id"].astype(str).str[:4]
    return df


def load_payouts_multi_year(
    con: duckdb.DuckDBPyConnection,
    tables: List[str],
    years: List[str],
) -> Dict[str, dict]:
    payouts: Dict[str, dict] = {}
    ptbl = find_payout_table(tables)
    if not ptbl:
        return payouts

    cols = get_columns(con, ptbl)
    cols_l = {c.lower(): c for c in cols}
    rid_col = cols_l.get("race_id")
    if not rid_col:
        return payouts

    in_clause = years_sql_in(years)
    rows = con.execute(
        f"SELECT * FROM {ptbl} WHERE SUBSTR(CAST({rid_col} AS VARCHAR), 1, 4) IN {in_clause}"
    ).fetchall()
    col_names = [d[0] for d in con.description]

    def parse_pairs_map(raw: object, is_unordered: bool = True) -> Dict[Tuple[int, int], float]:
        out: Dict[Tuple[int, int], float] = {}
        if raw is None:
            return out
        s = str(raw).strip()
        if not s:
            return out
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                for k, v in obj.items():
                    nums = [int(x) for x in re.findall(r"\d+", str(k))]
                    if len(nums) >= 2:
                        pair = tuple(sorted(nums[:2])) if is_unordered else (nums[0], nums[1])
                        out[pair] = float(v)
                return out
        except Exception:
            pass
        for part in re.split(r"[;,/|]+", s):
            m = re.search(r"(\d+)\s*[-x×]\s*(\d+)\s*[:=]\s*(\d+(?:\.\d+)?)", part)
            if m:
                a, b, yen = int(m.group(1)), int(m.group(2)), float(m.group(3))
                pair = tuple(sorted((a, b))) if is_unordered else (a, b)
                out[pair] = yen
        return out

    def parse_single_map(raw: object) -> Dict[int, float]:
        out: Dict[int, float] = {}
        if raw is None:
            return out
        s = str(raw).strip()
        if not s:
            return out
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                for k, v in obj.items():
                    nums = re.findall(r"\d+", str(k))
                    if nums:
                        out[int(nums[0])] = float(v)
                return out
        except Exception:
            pass
        for part in re.split(r"[;,/|]+", s):
            m = re.search(r"(\d+)\s*[:=]\s*(\d+(?:\.\d+)?)", part)
            if m:
                out[int(m.group(1))] = float(m.group(2))
        return out

    for r in rows:
        rec = dict(zip(col_names, r))
        rid = str(rec[rid_col])
        bucket = payouts.setdefault(rid, {"win": {}, "place": {}, "quinella": {}, "wide": {}})
        for k, v in rec.items():
            kl = k.lower()
            if "win" in kl and "odds" not in kl:
                bucket["win"].update(parse_single_map(v))
            elif "place" in kl or "fuku" in kl:
                bucket["place"].update(parse_single_map(v))
            elif "quinella" in kl or "umaren" in kl:
                bucket["quinella"].update(parse_pairs_map(v, True))
            elif "wide" in kl:
                bucket["wide"].update(parse_pairs_map(v, True))
    return payouts


def simulate_by_year(
    df: pd.DataFrame,
    payouts: Dict[str, dict],
    unit_yen: float = 100.0,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    patterns = [
        "WIN_M1",
        "WIN_M1_EV11",
        "PLACE_M1_SAFE",
        "PLACE_EV1_SAFE",
        "Q_M1_TOP3",
        "Q_DANGER_FAV_M1_TOP3",
        "W_M1_TOP3",
        "W_DANGER_FAV_M1_TOP3",
        "W_M1_EV_MIX3",
    ]
    year_stats: Dict[Tuple[str, str], dict] = {}

    def add_bet(yr: str, pat: str, cost: float, ret: float, hit: bool) -> None:
        s = year_stats.setdefault((yr, pat), {"bets": 0, "cost": 0.0, "ret": 0.0, "hits": 0})
        s["bets"] += 1
        s["cost"] += cost
        s["ret"] += ret
        if hit:
            s["hits"] += 1

    for rid, g in df.groupby("race_id", sort=False):
        g = g.dropna(subset=["horse_num"]).copy()
        if len(g) < 4:
            continue
        yr = str(g["year"].iloc[0])
        g["horse_num"] = g["horse_num"].astype(int)
        g_m = g.sort_values(["m_score", "ev"], ascending=[False, False]).reset_index(drop=True)
        g_ev = g.sort_values(["ev", "m_score"], ascending=[False, False]).reset_index(drop=True)

        m1 = g_m.iloc[0]
        ev1 = g_ev.iloc[0]
        top3_m = list(g_m["horse_num"].head(4))
        top3_others = [h for h in top3_m if h != int(m1["horse_num"])][:3]
        mix_targets = []
        for h in list(g_m["horse_num"].head(3)) + list(g_ev["horse_num"].head(3)):
            if h != int(m1["horse_num"]) and h not in mix_targets:
                mix_targets.append(int(h))
        mix_targets = mix_targets[:3]

        is_danger_race = int(g["is_danger_fav"].max()) == 1
        is_dom_race = int(g["is_dominant_fav"].max()) == 1
        p_race = payouts.get(str(rid), {})

        def win_return(hnum: int, odds: float) -> Tuple[float, bool]:
            if str(rid) in payouts and p_race.get("win"):
                yen = p_race["win"].get(hnum, 0.0)
                return yen, yen > 0
            row = g.loc[g["horse_num"] == hnum]
            if not row.empty and row.iloc[0]["finish_pos"] == 1 and odds > 0:
                return odds * unit_yen, True
            return 0.0, False

        def place_return(hnum: int) -> Tuple[float, bool]:
            if str(rid) in payouts and p_race.get("place"):
                yen = p_race["place"].get(hnum, 0.0)
                return yen, yen > 0
            row = g.loc[g["horse_num"] == hnum]
            if not row.empty and row.iloc[0]["finish_pos"] in (1, 2, 3):
                return 170.0, True
            return 0.0, False

        def pair_return(kind: str, a: int, b: int) -> Tuple[float, bool]:
            pair = tuple(sorted((a, b)))
            if str(rid) in payouts and p_race.get(kind):
                yen = p_race[kind].get(pair, 0.0)
                return yen, yen > 0
            ra = g.loc[g["horse_num"] == a]
            rb = g.loc[g["horse_num"] == b]
            if ra.empty or rb.empty:
                return 0.0, False
            fa, fb = ra.iloc[0]["finish_pos"], rb.iloc[0]["finish_pos"]
            if kind == "quinella":
                hit = {fa, fb} == {1, 2}
                return (1200.0, True) if hit else (0.0, False)
            hit = (fa in (1, 2, 3)) and (fb in (1, 2, 3))
            return (450.0, True) if hit else (0.0, False)

        if not is_dom_race:
            h = int(m1["horse_num"])
            ret, hit = win_return(h, float(m1["win_odds"]))
            add_bet(yr, "WIN_M1", unit_yen, ret, hit)
            if float(m1["ev"]) >= 1.1:
                add_bet(yr, "WIN_M1_EV11", unit_yen, ret, hit)

        if int(m1["is_danger_next"]) == 0:
            ret, hit = place_return(int(m1["horse_num"]))
            add_bet(yr, "PLACE_M1_SAFE", unit_yen, ret, hit)
        if int(ev1["is_danger_next"]) == 0 and float(ev1["ev"]) >= 1.0:
            ret, hit = place_return(int(ev1["horse_num"]))
            add_bet(yr, "PLACE_EV1_SAFE", unit_yen, ret, hit)

        q_pairs = [(int(m1["horse_num"]), h) for h in top3_others]
        q_ret = sum(pair_return("quinella", a, b)[0] for a, b in q_pairs)
        q_hit = any(pair_return("quinella", a, b)[1] for a, b in q_pairs)
        add_bet(yr, "Q_M1_TOP3", unit_yen * len(q_pairs), q_ret, q_hit)
        if is_danger_race:
            add_bet(yr, "Q_DANGER_FAV_M1_TOP3", unit_yen * len(q_pairs), q_ret, q_hit)

        w_pairs = [(int(m1["horse_num"]), h) for h in top3_others]
        w_ret = sum(pair_return("wide", a, b)[0] for a, b in w_pairs)
        w_hit = any(pair_return("wide", a, b)[1] for a, b in w_pairs)
        add_bet(yr, "W_M1_TOP3", unit_yen * len(w_pairs), w_ret, w_hit)
        if is_danger_race:
            add_bet(yr, "W_DANGER_FAV_M1_TOP3", unit_yen * len(w_pairs), w_ret, w_hit)

        mix_pairs = [(int(m1["horse_num"]), h) for h in mix_targets]
        mw_ret = sum(pair_return("wide", a, b)[0] for a, b in mix_pairs)
        mw_hit = any(pair_return("wide", a, b)[1] for a, b in mix_pairs)
        add_bet(yr, "W_M1_EV_MIX3", unit_yen * len(mix_pairs), mw_ret, mw_hit)

    by_year_rows = []
    years_sorted = sorted({k[0] for k in year_stats})
    for yr in years_sorted:
        for pat in patterns:
            s = year_stats.get((yr, pat), {"bets": 0, "cost": 0.0, "ret": 0.0, "hits": 0})
            cost, ret, bets, hits = s["cost"], s["ret"], s["bets"], s["hits"]
            by_year_rows.append(
                {
                    "year": yr,
                    "pattern": pat,
                    "bets": bets,
                    "hits": hits,
                    "hit_rate_pct": round((hits / bets * 100.0) if bets > 0 else 0.0, 1),
                    "cost_yen": int(cost),
                    "return_yen": int(ret),
                    "profit_yen": int(ret - cost),
                    "roi_pct": round((ret / cost * 100.0) if cost > 0 else 0.0, 1),
                }
            )
    by_year_df = pd.DataFrame(by_year_rows)

    summary_rows = []
    for pat in patterns:
        sub = by_year_df[by_year_df["pattern"] == pat]
        bets = int(sub["bets"].sum())
        hits = int(sub["hits"].sum())
        cost = float(sub["cost_yen"].sum())
        ret = float(sub["return_yen"].sum())
        summary_rows.append(
            {
                "pattern": pat,
                "bets": bets,
                "hits": hits,
                "hit_rate_pct": round((hits / bets * 100.0) if bets > 0 else 0.0, 1),
                "cost_yen": int(cost),
                "return_yen": int(ret),
                "profit_yen": int(ret - cost),
                "roi_pct": round((ret / cost * 100.0) if cost > 0 else 0.0, 1),
            }
        )
    summary_df = pd.DataFrame(summary_rows)
    return summary_df, by_year_df


def main() -> None:
    parser = argparse.ArgumentParser(description="過去3年 買い目パターン一括バックテスト")
    parser.add_argument("--db", default=r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb")
    parser.add_argument("--years", default="2024,2025,2026")
    parser.add_argument("--unit", type=float, default=100.0)
    parser.add_argument("--out-dir", default=r"C:\Users\awaji\keiba-m-system\backend\data")
    args = parser.parse_args()

    years = [y.strip() for y in args.years.split(",") if y.strip()]
    con = duckdb.connect(args.db, read_only=True)
    tables = get_tables(con)
    df, src = load_entries_multi_year(con, tables, years)
    df = normalize_df_columns(df)
    payouts = load_payouts_multi_year(con, tables, years)
    con.close()

    print(f"Source: {src} | years={years}")
    for y in sorted(df["year"].unique()):
        sub = df[df["year"] == y]
        print(f"  {y}: {len(sub)} rows / {sub['race_id'].nunique()} races")
    print(f"Payout races matched: {len(payouts)}")

    summary_df, by_year_df = simulate_by_year(df, payouts, unit_yen=args.unit)
    print("\n=== 3年合算サマリー ===")
    print(summary_df.to_string(index=False))
    print("\n=== 年別ブレイクダウン ===")
    print(by_year_df.to_string(index=False))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sum_path = out_dir / "bt_3y_summary.csv"
    yr_path = out_dir / "bt_3y_by_year.csv"
    summary_df.to_csv(sum_path, index=False, encoding="utf-8-sig")
    by_year_df.to_csv(yr_path, index=False, encoding="utf-8-sig")
    print(f"\nSaved: {sum_path}\nSaved: {yr_path}")


if __name__ == "__main__":
    main()
