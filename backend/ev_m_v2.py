import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import duckdb

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

DEFAULT_CFG_PATH = BASE_DIR / "config" / "ev_m_v2.json"
DEFAULT_DB_PATH = BASE_DIR / "data" / "keiba.duckdb"
UNIT_BASE_YEN = 100.0

TIER_LABELS = {
    "CORE": "CORE (複勝2.0x)",
    "MIDDLE": "MIDDLE (単勝1.0x)",
    "SNIPER": "SNIPER (単勝0.25x)",
    "SKIP": "SKIP (条件外)",
    "NO_ODDS": "NO_ODDS (5mオッズ欠損)",
}


def clip_prob(p: float, eps: float = 1e-6) -> float:
    return min(1.0 - eps, max(eps, float(p)))


def sigmoid(z: float) -> float:
    if z >= 0.0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def logit(p: float) -> float:
    p = clip_prob(p)
    return math.log(p / (1.0 - p))


def load_config(cfg_path: Path = DEFAULT_CFG_PATH) -> dict:
    with cfg_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def calibrate_platt(prob: float, a: float, b: float) -> float:
    scale = 100.0 if prob > 1.0 else 1.0
    p_norm = clip_prob(prob / scale)
    return clip_prob(sigmoid(a * logit(p_norm) + b))


def classify_ev_m_v2(
    prob: Optional[float],
    m_score: Optional[float],
    odds_5m: Optional[float],
    cfg: dict,
) -> dict:
    if prob is None or prob <= 0:
        return {
            "rule_ver": cfg["rule_ver"],
            "tier": "SKIP",
            "mode": "NONE",
            "weight": 0.0,
            "p_cal": None,
            "ev_win": None,
        }
    if odds_5m is None or odds_5m <= 0:
        return {
            "rule_ver": cfg["rule_ver"],
            "tier": "NO_ODDS",
            "mode": "NONE",
            "weight": 0.0,
            "p_cal": None,
            "ev_win": None,
        }

    m = float(m_score or 0.0)
    odds = float(odds_5m)
    p_cal = calibrate_platt(float(prob), cfg["platt"]["a"], cfg["platt"]["b"])
    ev_win = p_cal * odds

    th = cfg["thresholds"]
    c = th["core"]
    mid = th["middle"]
    snip = th["sniper"]

    if m >= c["m_score_min"] and c["odds_min"] <= odds <= c["odds_max"]:
        return {
            "rule_ver": cfg["rule_ver"],
            "tier": "CORE",
            "mode": c["mode"],
            "weight": c["weight"],
            "p_cal": p_cal,
            "ev_win": ev_win,
        }
    if ev_win >= mid["ev_min"] and m >= mid["m_score_min"] and mid["odds_min"] <= odds <= mid["odds_max"]:
        return {
            "rule_ver": cfg["rule_ver"],
            "tier": "MIDDLE",
            "mode": mid["mode"],
            "weight": mid["weight"],
            "p_cal": p_cal,
            "ev_win": ev_win,
        }
    if ev_win >= snip["ev_min"] and odds > snip["odds_min"]:
        return {
            "rule_ver": cfg["rule_ver"],
            "tier": "SNIPER",
            "mode": snip["mode"],
            "weight": snip["weight"],
            "p_cal": p_cal,
            "ev_win": ev_win,
        }
    return {
        "rule_ver": cfg["rule_ver"],
        "tier": "SKIP",
        "mode": "NONE",
        "weight": 0.0,
        "p_cal": p_cal,
        "ev_win": ev_win,
    }


def _extract_horse_name(horse_id_str: str) -> str:
    s = str(horse_id_str or "").strip()
    if " (" in s:
        return s.split(" (", 1)[0].strip()
    return s


def _fetch_prediction_candidates(con, target_date: Optional[str] = None) -> list:
    where_date = ""
    params = []
    if target_date:
        norm_date = target_date.strip()
        if len(norm_date) == 8 and norm_date.isdigit():
            norm_date = f"{norm_date[:4]}-{norm_date[4:6]}-{norm_date[6:8]}"
        where_date = " AND p.race_date = ?"
        params.append(norm_date)

    sql = f"""
        WITH latest_odds AS (
            SELECT
                race_id, horse_num, win_odds,
                ROW_NUMBER() OVER (
                    PARTITION BY race_id, horse_num
                    ORDER BY CASE WHEN stage = '5m' THEN 0 ELSE 1 END, captured_at DESC
                ) AS rn
            FROM odds_snapshots_5m
            WHERE win_odds IS NOT NULL AND win_odds > 0
        )
        SELECT
            p.race_id,
            p.race_date,
            COALESCE(p.race_label, p.race_id) AS race_label,
            p.hnum,
            COALESCE(p.horse_id, '') AS horse_id,
            p.prob,
            COALESCE(p.m_score, 0.0) AS m_score,
            COALESCE(p.base_ability, 0.0) AS base_ability,
            o.win_odds AS odds_5m
        FROM predictions p
        LEFT JOIN latest_odds o
          ON p.race_id = o.race_id AND p.hnum = o.horse_num AND o.rn = 1
        WHERE p.prob IS NOT NULL AND p.prob > 0
        {where_date}
        ORDER BY p.race_date, p.race_id, p.hnum
    """
    return con.execute(sql, params).fetchall()


def record_ev_m_v2_shadow(
    target_date: Optional[str] = None,
    dry_run: bool = False,
    cfg_path: Path = DEFAULT_CFG_PATH,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict:
    """
    predictions + odds_snapshots_5m から rule_ver='ev_m_v2' のシャドウ並走記録を
    shadow_recommendations へ記録する（SKIP / NO_ODDS も分離保存し、既精算行は上書きしない）。
    """
    from db_lock import duckdb_lock
    from paper_trader import ensure_shadow_table

    cfg = load_config(cfg_path)
    rule_ver = cfg["rule_ver"]
    counts = {"CORE": 0, "MIDDLE": 0, "SNIPER": 0, "SKIP": 0, "NO_ODDS": 0}
    stats = {
        "rule_ver": rule_ver,
        "dry_run": dry_run,
        "evaluated": 0,
        "inserted_or_updated": 0,
        "skipped_settled": 0,
        "counts": counts,
    }

    if dry_run:
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            rows = _fetch_prediction_candidates(con, target_date=target_date)
            cols = [r[0] for r in con.execute("DESCRIBE shadow_recommendations").fetchall()]
            settled_keys = set()
            if "rule_ver" in cols:
                settled_keys = {
                    (str(r[0]), int(r[1]))
                    for r in con.execute(
                        "SELECT race_id, horse_num FROM shadow_recommendations WHERE rule_ver = ? AND status IN ('WIN', 'LOSE')",
                        [rule_ver],
                    ).fetchall()
                }
            for r_id, r_date, r_lbl, hnum, horse_id, prob, m_score, base_ab, odds_5m in rows:
                res = classify_ev_m_v2(prob, m_score, odds_5m, cfg)
                tier = res["tier"]
                counts[tier] = counts.get(tier, 0) + 1
                stats["evaluated"] += 1
                if (str(r_id), int(hnum)) in settled_keys:
                    stats["skipped_settled"] += 1
                else:
                    stats["inserted_or_updated"] += 1
        finally:
            con.close()
        return stats

    with duckdb_lock(owner="ev_m_v2_record"):
        con = duckdb.connect(str(db_path))
        try:
            ensure_shadow_table(con)
            rows = _fetch_prediction_candidates(con, target_date=target_date)
            settled_keys = {
                (str(r[0]), int(r[1]))
                for r in con.execute(
                    "SELECT race_id, horse_num FROM shadow_recommendations WHERE rule_ver = ? AND status IN ('WIN', 'LOSE')",
                    [rule_ver],
                ).fetchall()
            }
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            con.execute("BEGIN TRANSACTION")
            try:
                for r_id, r_date, r_lbl, hnum, horse_id, prob, m_score, base_ab, odds_5m in rows:
                    rid = str(r_id)
                    hn = int(hnum)
                    res = classify_ev_m_v2(prob, m_score, odds_5m, cfg)
                    tier = res["tier"]
                    counts[tier] = counts.get(tier, 0) + 1
                    stats["evaluated"] += 1

                    if (rid, hn) in settled_keys:
                        stats["skipped_settled"] += 1
                        continue

                    weight = float(res["weight"])
                    vstake = int(round(UNIT_BASE_YEN * weight)) if weight > 0 else 0
                    status = "PENDING" if vstake > 0 else tier
                    p_cal = res["p_cal"]
                    ev_win = res["ev_win"]
                    reason = (
                        f"ev_m_v2:{tier} p_cal={p_cal:.4f} ev={ev_win:.3f} m={float(m_score):.1f} od={float(odds_5m):.1f}"
                        if (p_cal is not None and ev_win is not None and odds_5m is not None)
                        else f"ev_m_v2:{tier} m={float(m_score):.1f} od=NONE"
                    )
                    fav_hnum, fav_name, fav_odds, fav_danger_type = _resolve_race_fav_info(
                        con, rid, locals().get("rows")
                    )
                    con.execute(
                        """
                        INSERT OR REPLACE INTO shadow_recommendations (
                            race_id, race_date, race_label, tier_code, tier_label,
                            horse_num, horse_id, horse_name, odds_5m, m_score, base_ability,
                            bet_type, virtual_stake, fav_hnum, fav_name, fav_odds, fav_danger_type,
                            rentan_umaren_opps, rentan_sanrentan_opps, reason, status,
                            finish_rank, win_payout, place_payout, virtual_payout, virtual_profit,
                            created_at, settled_at, rule_ver, p_cal, ev_win, weight
                        ) VALUES (
                            ?,?,?,?,?,
                            ?,?,?,?,                            ?,?,?,?,?,?,
                            '','',?,?,
                            0,0,0,0.0,0.0,
                            ?,'',?,?,?,?
                        )
                        """,
                        [
                            rid,
                            str(r_date or f"{rid[:4]}-{rid[4:6]}-{rid[6:8]}"),
                            str(r_lbl or rid),
                            tier,
                            TIER_LABELS.get(tier, tier),
                            hn,
                            str(horse_id or ""),
                            _extract_horse_name(horse_id),
                            float(odds_5m) if odds_5m is not None else None,
                            float(m_score or 0.0),
                            float(base_ab or 0.0),
                            fav_hnum,
                            fav_name,
                            fav_odds,
                            fav_danger_type,
                            str(res["mode"]),
                            vstake,
                            reason,
                            status,
                            now_str,
                            rule_ver,
                            float(p_cal) if p_cal is not None else None,
                            float(ev_win) if ev_win is not None else None,
                            weight,
                        ],
                    )
                    stats["inserted_or_updated"] += 1
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise
        finally:
            con.close()
    return stats



def _resolve_race_fav_info(con, race_id: str, race_rows=None):
    fav_hnum, fav_name, fav_odds, fav_danger_type = 0, "", 0.0, ""
    try:
        if race_rows:
            valid = []
            for r in race_rows:
                if not isinstance(r, (list, tuple)) or len(r) < 9:
                    continue
                rid_i, _, _, hn_i, hid_i, _, _, _, od_i = r[:9]
                if str(rid_i) == str(race_id) and od_i is not None and float(od_i) > 0:
                    valid.append((int(hn_i or 0), str(hid_i or ""), float(od_i)))
            if valid:
                fav_hnum, fav_hid, fav_odds = min(valid, key=lambda x: x[2])
                fav_name = _extract_horse_name(fav_hid)
                row = con.execute(
                    """
                    SELECT
                        COALESCE(mf.is_rebound_risk, 0),
                        COALESCE(mf.s_type_suffocation_risk, 0.0),
                        COALESCE(pr.m_score, 0.0)
                    FROM (SELECT ? AS race_id, ? AS horse_id) k
                    LEFT JOIN m_features mf
                      ON mf.race_id = k.race_id AND mf.horse_id = k.horse_id
                    LEFT JOIN predictions pr
                      ON pr.race_id = k.race_id AND pr.horse_id = k.horse_id
                    """,
                    [race_id, fav_hid],
                ).fetchone()
                if row:
                    reb_risk, suff_risk, m_sc = int(row[0] or 0), float(row[1] or 0.0), float(row[2] or 0.0)
                    if reb_risk == 1 and m_sc < 50.0:
                        fav_danger_type = "????(????M)"
                    elif reb_risk == 1:
                        fav_danger_type = "????(?????)"
                    elif suff_risk >= 0.65:
                        fav_danger_type = "????(?????/?)"
                    else:
                        fav_danger_type = "??1??"
                else:
                    fav_danger_type = "??1??"
    except Exception:
        pass
    return fav_hnum, fav_name, fav_odds, fav_danger_type



def settle_ev_m_v2_shadow(
    target_date: Optional[str] = None,
    dry_run: bool = False,
    cfg_path: Path = DEFAULT_CFG_PATH,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict:
    """
    rt_race_results の実払戻（100円単位 * virtual_stake / 100.0）を用いて
    shadow_recommendations (rule_ver='ev_m_v2', status='PENDING') を精算する。
    """
    from db_lock import duckdb_lock
    from paper_trader import ensure_shadow_table

    cfg = load_config(cfg_path)
    rule_ver = cfg["rule_ver"]
    ymd_filter = str(target_date).replace("-", "") if target_date else None

    if dry_run:
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            cols = [r[0] for r in con.execute("DESCRIBE shadow_recommendations").fetchall()]
            if "rule_ver" not in cols:
                return {"rule_ver": rule_ver, "dry_run": True, "pending": 0, "would_settle": 0, "stake": 0.0, "ret": 0.0, "pnl": 0.0}
            q = """
                SELECT race_id, horse_num, bet_type, virtual_stake
                FROM shadow_recommendations
                WHERE rule_ver = ? AND status = 'PENDING' AND COALESCE(virtual_stake, 0) > 0
            """
            params = [rule_ver]
            if ymd_filter:
                q += " AND race_id LIKE ?"
                params.append(f"{ymd_filter}%")
            pends = con.execute(q, params).fetchall()
            would_settle = 0
            stake = ret = 0.0
            for rid, hn, btype, vstake in pends:
                res = con.execute(
                    """
                    SELECT MIN(finish_rank), MAX(win_payout), MAX(place_payout)
                    FROM rt_race_results
                    WHERE race_id = ? AND horse_num = ? AND finish_rank > 0
                    """,
                    [rid, int(hn)],
                ).fetchone()
                if not res or not res[0]:
                    continue
                rk, wp, pp = int(res[0]), int(res[1] or 0), int(res[2] or 0)
                vstake_f = float(vstake or 0)
                vpay = 0.0
                if btype == "PLACE":
                    vpay = round(pp * (vstake_f / 100.0), 4) if (1 <= rk <= 3 and pp > 0) else 0.0
                elif btype == "WIN":
                    vpay = round(wp * (vstake_f / 100.0), 4) if (rk == 1 and wp > 0) else 0.0
                would_settle += 1
                stake += vstake_f
                ret += vpay
            return {
                "rule_ver": rule_ver,
                "dry_run": True,
                "pending": len(pends),
                "would_settle": would_settle,
                "stake": round(stake, 2),
                "ret": round(ret, 2),
                "pnl": round(ret - stake, 2),
            }
        finally:
            con.close()

    with duckdb_lock(owner="ev_m_v2_settle"):
        con = duckdb.connect(str(db_path))
        try:
            ensure_shadow_table(con)
            q = """
                SELECT race_id, horse_num, bet_type, virtual_stake
                FROM shadow_recommendations
                WHERE rule_ver = ? AND status = 'PENDING' AND COALESCE(virtual_stake, 0) > 0
            """
            params = [rule_ver]
            if ymd_filter:
                q += " AND race_id LIKE ?"
                params.append(f"{ymd_filter}%")
            pends = con.execute(q, params).fetchall()
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            settled = 0
            stake = ret = 0.0
            con.execute("BEGIN TRANSACTION")
            try:
                for rid, hn, btype, vstake in pends:
                    res = con.execute(
                        """
                        SELECT MIN(finish_rank), MAX(win_payout), MAX(place_payout)
                        FROM rt_race_results
                        WHERE race_id = ? AND horse_num = ? AND finish_rank > 0
                        """,
                        [rid, int(hn)],
                    ).fetchone()
                    if not res or not res[0]:
                        continue
                    rk, wp, pp = int(res[0]), int(res[1] or 0), int(res[2] or 0)
                    vstake_f = float(vstake or 0)
                    vpay = 0.0
                    if btype == "PLACE":
                        vpay = round(pp * (vstake_f / 100.0), 4) if (1 <= rk <= 3 and pp > 0) else 0.0
                    elif btype == "WIN":
                        vpay = round(wp * (vstake_f / 100.0), 4) if (rk == 1 and wp > 0) else 0.0
                    stt = "WIN" if vpay > 0 else "LOSE"
                    vprof = round(vpay - vstake_f, 4)
                    con.execute(
                        """
                        UPDATE shadow_recommendations
                        SET status=?, finish_rank=?, win_payout=?, place_payout=?,
                            virtual_payout=?, virtual_profit=?, settled_at=?
                        WHERE race_id=? AND horse_num=? AND rule_ver=?
                        """,
                        [stt, rk, wp, pp, vpay, vprof, now_str, rid, int(hn), rule_ver],
                    )
                    settled += 1
                    stake += vstake_f
                    ret += vpay
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise
            return {
                "rule_ver": rule_ver,
                "dry_run": False,
                "pending": len(pends),
                "settled": settled,
                "stake": round(stake, 2),
                "ret": round(ret, 2),
                "pnl": round(ret - stake, 2),
            }
        finally:
            con.close()


def _init_tier_bucket(tier: str, cfg: dict) -> dict:
    th = cfg["thresholds"]
    meta = {
        "CORE": (th["core"]["mode"], th["core"]["weight"]),
        "MIDDLE": (th["middle"]["mode"], th["middle"]["weight"]),
        "SNIPER": (th["sniper"]["mode"], th["sniper"]["weight"]),
    }
    mode, weight = meta[tier]
    return {
        "tier": tier,
        "mode": mode,
        "weight": weight,
        "bets": 0,
        "settled": 0,
        "pending": 0,
        "wins": 0,
        "stake": 0.0,
        "ret": 0.0,
    }


def _finalize_bucket(b: dict) -> dict:
    stake = round(float(b["stake"]), 1)
    ret = round(float(b["ret"]), 1)
    pnl = round(ret - stake, 1)
    roi = round((100.0 * ret / stake), 1) if stake > 0 else 0.0
    settled = int(b["settled"])
    wins = int(b["wins"])
    hit_rate = round((100.0 * wins / settled), 1) if settled > 0 else 0.0
    out = dict(b)
    out.update(
        {
            "stake": stake,
            "ret": ret,
            "pnl": pnl,
            "roi": roi,
            "hit_rate": hit_rate,
        }
    )
    return out


def build_ev_m_v2_summary(
    cfg_path: Path = DEFAULT_CFG_PATH,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict:
    """
    shadow_recommendations (rule_ver='ev_m_v2') から公開用 ev_m_v2_summary.json を生成する。
    SKIP と NO_ODDS を明確に分離したカバレッジ指標と3枠(CORE/MIDDLE/SNIPER)ROI/損益を含む。
    """
    cfg = load_config(cfg_path)
    rule_ver = cfg["rule_ver"]

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cols = [r[0] for r in con.execute("DESCRIBE shadow_recommendations").fetchall()]
        rows = []
        if "rule_ver" in cols:
            rows = con.execute(
                """
                SELECT
                    race_date, race_id, horse_num, tier_code, bet_type,
                    COALESCE(virtual_stake, 0),
                    status,
                    COALESCE(virtual_payout, 0.0),
                    COALESCE(virtual_profit, 0.0)
                FROM shadow_recommendations
                WHERE rule_ver = ?
                ORDER BY race_date, race_id, horse_num
                """,
                [rule_ver],
            ).fetchall()
    finally:
        con.close()

    tiers = {k: _init_tier_bucket(k, cfg) for k in ("CORE", "MIDDLE", "SNIPER")}
    overall = {
        "bets": 0,
        "settled": 0,
        "pending": 0,
        "wins": 0,
        "stake": 0.0,
        "ret": 0.0,
    }
    cov = {
        "total_horses": 0,
        "bet_horses": 0,
        "skip_horses": 0,
        "no_odds_horses": 0,
        "settled_races": set(),
        "all_races": set(),
    }
    by_date_raw: dict[str, dict] = {}

    for r_date, r_id, hnum, tier, btype, vstake, status, vpay, _vprof in rows:
        dkey = str(r_date or "")[:10]
        if dkey not in by_date_raw:
            by_date_raw[dkey] = {
                "date": dkey,
                "total_horses": 0,
                "bet_horses": 0,
                "skip_horses": 0,
                "no_odds_horses": 0,
                "settled": 0,
                "pending": 0,
                "wins": 0,
                "stake": 0.0,
                "ret": 0.0,
                "tiers": {"CORE": 0, "MIDDLE": 0, "SNIPER": 0},
            }
        dbk = by_date_raw[dkey]
        cov["total_horses"] += 1
        cov["all_races"].add(str(r_id))
        dbk["total_horses"] += 1

        if tier == "NO_ODDS":
            cov["no_odds_horses"] += 1
            dbk["no_odds_horses"] += 1
            continue
        if tier == "SKIP" or tier not in tiers:
            cov["skip_horses"] += 1
            dbk["skip_horses"] += 1
            continue

        # Bet tier: CORE / MIDDLE / SNIPER
        cov["bet_horses"] += 1
        dbk["bet_horses"] += 1
        dbk["tiers"][tier] += 1

        tb = tiers[tier]
        tb["bets"] += 1
        overall["bets"] += 1

        if status in ("WIN", "LOSE"):
            vstake_f = float(vstake or 0)
            vpay_f = float(vpay or 0.0)
            cov["settled_races"].add(str(r_id))
            tb["settled"] += 1
            overall["settled"] += 1
            dbk["settled"] += 1
            tb["stake"] += vstake_f
            tb["ret"] += vpay_f
            overall["stake"] += vstake_f
            overall["ret"] += vpay_f
            dbk["stake"] += vstake_f
            dbk["ret"] += vpay_f
            if status == "WIN":
                tb["wins"] += 1
                overall["wins"] += 1
                dbk["wins"] += 1
        else:
            tb["pending"] += 1
            overall["pending"] += 1
            dbk["pending"] += 1

    total_h = cov["total_horses"]
    no_odds_h = cov["no_odds_horses"]
    skip_h = cov["skip_horses"]
    bet_h = cov["bet_horses"]
    odds_covered_h = total_h - no_odds_h

    by_date = []
    for dkey in sorted(by_date_raw.keys()):
        dbk = by_date_raw[dkey]
        dtot = dbk["total_horses"]
        d_no = dbk["no_odds_horses"]
        d_sk = dbk["skip_horses"]
        d_st = round(dbk["stake"], 1)
        d_rt = round(dbk["ret"], 1)
        d_pnl = round(d_rt - d_st, 1)
        d_roi = round((100.0 * d_rt / d_st), 1) if d_st > 0 else 0.0
        by_date.append(
            {
                "date": dkey,
                "total_horses": dtot,
                "bet_horses": dbk["bet_horses"],
                "skip_horses": d_sk,
                "no_odds_horses": d_no,
                "no_odds_rate": round(100.0 * d_no / dtot, 1) if dtot > 0 else 0.0,
                "skip_rate": round(100.0 * d_sk / dtot, 1) if dtot > 0 else 0.0,
                "settled": dbk["settled"],
                "pending": dbk["pending"],
                "wins": dbk["wins"],
                "stake": d_st,
                "ret": d_rt,
                "pnl": d_pnl,
                "roi": d_roi,
                "tiers": dbk["tiers"],
            }
        )

    return {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rule_ver": rule_ver,
        "dates": sorted(by_date_raw.keys()),
        "overall": _finalize_bucket(overall),
        "tiers": {k: _finalize_bucket(tiers[k]) for k in ("CORE", "MIDDLE", "SNIPER")},
        "coverage": {
            "total_races": len(cov["all_races"]),
            "settled_races": len(cov["settled_races"]),
            "total_horses": total_h,
            "bet_horses": bet_h,
            "skip_horses": skip_h,
            "no_odds_horses": no_odds_h,
            "odds_covered_horses": odds_covered_h,
            "odds_coverage_rate": round(100.0 * odds_covered_h / total_h, 1) if total_h > 0 else 0.0,
            "bet_rate": round(100.0 * bet_h / total_h, 1) if total_h > 0 else 0.0,
            "skip_rate": round(100.0 * skip_h / total_h, 1) if total_h > 0 else 0.0,
            "no_odds_rate": round(100.0 * no_odds_h / total_h, 1) if total_h > 0 else 0.0,
        },
        "by_date": by_date,
    }


def run_backtest_readonly(cfg_path: Path = DEFAULT_CFG_PATH, db_path: Path = DEFAULT_DB_PATH) -> None:
    cfg = load_config(cfg_path)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            """
            WITH latest_odds AS (
                SELECT
                    race_id, horse_num, win_odds,
                    ROW_NUMBER() OVER (
                        PARTITION BY race_id, horse_num
                        ORDER BY CASE WHEN stage = '5m' THEN 0 ELSE 1 END, captured_at DESC
                    ) AS rn
                FROM odds_snapshots_5m
                WHERE win_odds IS NOT NULL AND win_odds > 0
            )
            SELECT
                p.race_date, p.race_id, p.hnum, p.prob,
                COALESCE(p.m_score, 0.0) AS m_score,
                o.win_odds AS odds_5m,
                COALESCE(rt.win_payout, 0) AS win_p,
                COALESCE(rt.place_payout, 0) AS plc_p
            FROM predictions p
            LEFT JOIN latest_odds o
              ON p.race_id = o.race_id AND p.hnum = o.horse_num AND o.rn = 1
            INNER JOIN rt_race_results rt
              ON p.race_id = rt.race_id AND p.hnum = rt.horse_num
            WHERE p.prob IS NOT NULL AND p.prob > 0
            """
        ).fetchall()
    finally:
        con.close()

    stake = ret = 0.0
    counts = {"CORE": 0, "MIDDLE": 0, "SNIPER": 0, "SKIP": 0, "NO_ODDS": 0}
    for _r_date, _r_id, _hnum, prob, m_score, odds_5m, win_p, plc_p in rows:
        res = classify_ev_m_v2(prob, m_score, odds_5m, cfg)
        t = res["tier"]
        counts[t] = counts.get(t, 0) + 1
        w = res["weight"]
        if w > 0:
            s = UNIT_BASE_YEN * w
            raw_ret = plc_p if res["mode"] == "PLACE" else win_p
            stake += s
            ret += raw_ret * w

    pnl = ret - stake
    roi = (100.0 * ret / stake) if stake > 0 else 0.0
    print("counts:", counts)
    print(f"stake={stake:.1f} ret={ret:.1f} pnl={pnl:+.1f} roi={roi:.1f}%")


def main(argv=None):
    parser = argparse.ArgumentParser(description="ev_m_v2 shadow recorder / settler / summary")
    parser.add_argument(
        "command",
        nargs="?",
        default="backtest",
        choices=["backtest", "record", "settle", "summary"],
    )
    parser.add_argument("--date", default=None, help="対象日 (YYYY-MM-DD または YYYYMMDD)")
    parser.add_argument("--dry-run", action="store_true", help="DBを更新せず件数・試算のみ出力")
    parser.add_argument("--out", type=Path, default=None, help="summary出力先JSONパス")
    args = parser.parse_args(argv)

    if args.command == "backtest":
        run_backtest_readonly()
    elif args.command == "record":
        res = record_ev_m_v2_shadow(target_date=args.date, dry_run=args.dry_run)
        print(json.dumps(res, ensure_ascii=False))
    elif args.command == "settle":
        res = settle_ev_m_v2_shadow(target_date=args.date, dry_run=args.dry_run)
        print(json.dumps(res, ensure_ascii=False))
    elif args.command == "summary":
        summary = build_ev_m_v2_summary()
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[OK] summary written: {args.out}")
        else:
            print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
