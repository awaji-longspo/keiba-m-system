import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional
import duckdb
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from api.research_router import router as research_router
from api.karte_router import router as karte_router

app = FastAPI(title="Keiba M-Law API")

@app.middleware("http")
async def _no_cache_middleware(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(research_router)
app.include_router(karte_router)

base_dir = Path(__file__).resolve().parents[2]
db_path = base_dir / "data" / "keiba.duckdb"

COURSE_JP = {
    "Tokyo": "東京", "Kyoto": "京都", "Hanshin": "阪神", "Nakayama": "中山",
    "Chukyo": "中京", "Niigata": "新潟", "Fukushima": "福島", "Kokura": "小倉",
    "Sapporo": "札幌", "Hakodate": "函館",
}

STATE = {"mode": "LIVE_AUTO", "kill_switch": False}


def query_db(fn):
    try:
        con = duckdb.connect(str(db_path), read_only=True)
        res = fn(con)
        con.close()
        return res
    except Exception:
        with tempfile.NamedTemporaryFile(suffix=".duckdb", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            shutil.copy2(db_path, tmp_path)
            con = duckdb.connect(str(tmp_path), read_only=True)
            res = fn(con)
            con.close()
            return res
        finally:
            tmp_path.unlink(missing_ok=True)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/state")
def get_state():
    return STATE


class ModeReq(BaseModel):
    mode: Optional[str] = None


@app.post("/api/mode")
def set_mode(req: ModeReq):
    if req.mode:
        STATE["mode"] = req.mode
    return STATE


@app.post("/api/kill_switch")
def toggle_kill():
    STATE["kill_switch"] = not STATE["kill_switch"]
    return STATE


@app.get("/api/races")
def list_races():
    def _run(con):
        tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        has_pred = "predictions" in tables

        rows = con.execute("""
            SELECT
                r.race_id,
                SUBSTR(CAST(r.date AS VARCHAR), 1, 10) AS date,
                COALESCE(r.post_time, '') AS post_time,
                COALESCE(r.course, '') AS course,
                TRY_CAST(RIGHT(r.race_id, 2) AS INT) AS race_num,
                COALESCE(r.race_class, '') AS race_name,
                COALESCE(r.surface, '') AS surface,
                COALESCE(r.distance, 0) AS distance
            FROM races r
            WHERE CAST(r.date AS DATE) >= CURRENT_DATE - INTERVAL 14 DAY
              AND EXISTS (
                  SELECT 1 FROM race_entries e
                  WHERE e.race_id = r.race_id
              )
            ORDER BY r.date ASC, r.post_time ASC, r.race_id ASC
        """).fetchall()

        pred_counts = {}
        if has_pred:
            for rid, cnt, max_ev in con.execute(
                "SELECT race_id, COUNT(*), MAX(ev) FROM predictions GROUP BY race_id"
            ).fetchall():
                pred_counts[rid] = (cnt, float(max_ev or 0))
        settled_ids = set()
        if "rt_race_results" in tables:
            for (rid,) in con.execute("SELECT DISTINCT race_id FROM rt_race_results").fetchall():
                settled_ids.add(rid)
        return rows, pred_counts, settled_ids

    try:
        rows, pred_counts, settled_ids = query_db(_run)
    except Exception as e:
        print(f"[/api/races error] {e}")
        return []

    result = []
    for rid, dt, pt, course, rnum, rname, surf, dist in rows:
        c_jp = COURSE_JP.get(course, course)
        sf_jp = "芝" if surf == "Turf" else ("ダ" if surf == "Dirt" else surf)
        cnt, max_ev = pred_counts.get(rid, (0, 0.0))
        is_settled = rid in settled_ids
        if is_settled:
            status_str = "確定"
        else:
            status_str = f"分析中 (狙い目{cnt}頭 / 最大EV {max_ev:.2f})" if cnt > 0 else "対象外 (該当なし)"
        result.append({
            "id": rid,
            "race_id": rid,
            "date": dt,
            "time": f"{dt} {pt}".strip(),
            "post_time": pt,
            "course": c_jp,
            "race_num": rnum,
            "name": f"{c_jp}{rnum}R {rname}".strip(),
            "class": f"{sf_jp}{dist}m {rname}".strip(),
            "status": status_str,
            "is_settled": is_settled,
            "active": cnt > 0,
            "target_count": cnt,
            "max_ev": round(max_ev, 2),
        })
    return _apply_full_sync_list(result)


@app.get("/api/races/{race_id}")
def get_race_detail(race_id: str):
    def _run(con):
        tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        has_pred = "predictions" in tables
        has_odds = "live_odds" in tables
        has_wt = "live_weights" in tables

        r_row = con.execute("""
            SELECT
                race_id,
                SUBSTR(CAST(date AS VARCHAR), 1, 10),
                COALESCE(post_time, ''),
                COALESCE(course, ''),
                TRY_CAST(RIGHT(race_id, 2) AS INT),
                COALESCE(race_class, ''),
                COALESCE(surface, ''),
                COALESCE(distance, 0)
            FROM races WHERE race_id = ?
        """, [race_id]).fetchone()

        if not r_row:
            return None, [], {}, {}, {}, {}

        pred_map = {}
        if has_pred:
            for p in con.execute(
                "SELECT horse_id, best_roi, prob, ev, judge, reason FROM predictions WHERE race_id = ?",
                [race_id]
            ).fetchall():
                pred_map[p[0]] = {
                    "best_roi": float(p[1] or 0),
                    "prob": float(p[2] or 0),
                    "ev": float(p[3] or 0),
                    "judge": p[4] or "",
                    "reason": p[5] or "",
                }

        odds_map = {}
        if has_odds:
            for hnum, wodds, pop in con.execute(
                "SELECT horse_num, win_odds, popularity FROM live_odds WHERE race_id = ?",
                [race_id]
            ).fetchall():
                odds_map[int(hnum)] = (float(wodds or 0), int(pop or 0))

        wt_map = {}
        if has_wt:
            for hnum, wt, wdiff in con.execute(
                "SELECT horse_num, weight, weight_diff FROM live_weights WHERE race_id = ?",
                [race_id]
            ).fetchall():
                wt_map[int(hnum)] = (int(wt or 0), int(wdiff or 0))

        res_map = {}
        if "rt_race_results" in tables:
            for hnum, rk, wp, pp in con.execute(
                "SELECT horse_num, finish_rank, win_payout, place_payout FROM rt_race_results WHERE race_id = ?",
                [race_id]
            ).fetchall():
                res_map[int(hnum)] = (int(rk or 0), int(wp or 0), int(pp or 0))

        entries_rows = con.execute("""
            SELECT bracket_num, horse_num, horse_id, COALESCE(weight, 0)
            FROM race_entries
            WHERE race_id = ?
            ORDER BY horse_num ASC
        """, [race_id]).fetchall()

        return r_row, entries_rows, pred_map, odds_map, wt_map, res_map

    r_row, entries_rows, pred_map, odds_map, wt_map, res_map = query_db(_run)
    if not r_row:
        return {"error": "Race not found", "entries": []}

    rid, dt, pt, course, rnum, rname, surf, dist = r_row
    c_jp = COURSE_JP.get(course, course)
    sf_jp = "芝" if surf == "Turf" else ("ダ" if surf == "Dirt" else surf)

    entries = []
    for brk, hnum, hid, base_wt in entries_rows:
        hnum_i = int(hnum or 0)
        wodds, pop = odds_map.get(hnum_i, (0.0, 0))
        wt, wdiff = wt_map.get(hnum_i, (int(base_wt or 0), 0))
        pinfo = pred_map.get(hid, {})
        rk, wp, pp = res_map.get(hnum_i, (0, 0, 0))
        entries.append({
            "finish_rank": rk,
            "win_payout": wp,
            "place_payout": pp,
            "bracket_num": int(brk or 0),
            "horse_num": hnum_i,
            "horse_id": hid,
            "horse_name": hid.split(" (")[0],
            "odds": wodds,
            "popularity": pop,
            "weight": wt,
            "weight_diff": wdiff,
            "best_roi": pinfo.get("best_roi", 0.0),
            "prob": pinfo.get("prob", 0.0),
            "ev": pinfo.get("ev", 0.0),
            "judge": pinfo.get("judge", ""),
            "reason": pinfo.get("reason", ""),
            "is_target": bool(pinfo),
        })

    _detail_obj = {
        "id": rid,
        "race_id": rid,
        "date": dt,
        "time": f"{dt} {pt}".strip(),
        "post_time": pt,
        "course": c_jp,
        "race_num": rnum,
        "name": f"{c_jp}{rnum}R {rname}".strip(),
        "class": f"{sf_jp}{dist}m {rname}".strip(),
        "is_settled": bool(res_map),
        "entries": entries,
    }
    return _apply_full_sync_detail(str(race_id), _detail_obj)


@app.get("/api/portfolio")
def get_portfolio():
    INITIAL = 100000

    def _run(con):
        tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        rows = []
        if "bet_ledger" in tables:
            rows = con.execute("""
                SELECT bet_id, race_id, race_date, race_label, horse_num, horse_name,
                       odds, ev, best_roi, reason, stake, status, finish_rank, payout, profit, created_at
                FROM bet_ledger
                ORDER BY created_at ASC, bet_id ASC
            """).fetchall()

        odds_ts = ""
        if "live_odds" in tables:
            cols = [c[1] for c in con.execute("PRAGMA table_info('live_odds')").fetchall()]
            for col in ("updated_at", "timestamp", "fetched_at", "created_at"):
                if col in cols:
                    val = con.execute(f"SELECT MAX({col}) FROM live_odds").fetchone()[0]
                    if val:
                        odds_ts = str(val)[:19]
                    break
        return rows, odds_ts

    try:
        rows, odds_ts = query_db(_run)
    except Exception as e:
        print(f"[/api/portfolio error] {e}")
        rows, odds_ts = [], ""

    if not odds_ts:
        for p in [base_dir / "data" / "jv_dump.jsonl", db_path]:
            if p.exists():
                odds_ts = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                break

    balance = INITIAL
    total_stake = 0
    total_payout = 0
    win_count = 0
    settled_count = 0

    chart = [{"name": "開始", "balance": INITIAL, "profit": 0}]
    bets = []

    for (bet_id, rid, rdate, rlabel, hnum, hname, odds, ev, roi, reason,
         stake, status, rk, payout, profit, created_at) in rows:
        if status in ("WIN", "LOSE"):
            settled_count += 1
            total_stake += int(stake or 0)
            total_payout += int(payout or 0)
            if status == "WIN":
                win_count += 1
            balance += int(profit or 0)
            short_lbl = rlabel.split(" ")[0] if rlabel else f"{int(rid[-2:])}R"
            chart.append({
                "name": short_lbl,
                "balance": balance,
                "profit": balance - INITIAL,
            })

        bets.append({
            "bet_id": bet_id,
            "race_id": rid,
            "race_date": rdate,
            "race_label": rlabel,
            "horse_num": int(hnum or 0),
            "horse_name": hname,
            "odds": round(float(odds or 0), 1),
            "ev": round(float(ev or 0), 2),
            "best_roi": round(float(roi or 0), 1),
            "reason": reason,
            "stake": int(stake or 0),
            "status": status,
            "finish_rank": int(rk or 0),
            "payout": int(payout or 0),
            "profit": int(profit or 0),
            "created_at": created_at,
        })

    net_profit = balance - INITIAL
    roi_pct = round((total_payout / total_stake * 100), 1) if total_stake > 0 else 0.0
    win_rate = round((win_count / settled_count * 100), 1) if settled_count > 0 else 0.0

    return {
        "initial_balance": INITIAL,
        "current_balance": balance,
        "net_profit": net_profit,
        "total_bets": len(bets),
        "settled_bets": settled_count,
        "pending_bets": len(bets) - settled_count,
        "win_count": win_count,
        "win_rate": win_rate,
        "total_stake": total_stake,
        "total_payout": total_payout,
        "roi_pct": roi_pct,
        "odds_updated_at": odds_ts,
        "chart": chart,
        "bets": list(reversed(bets)),
    }

def _apply_full_sync_detail(race_id: str, ret: dict) -> dict:
    if not isinstance(ret, dict) or "entries" not in ret:
        return ret
    try:
        import sys as _sys, duckdb as _ddb
        from pathlib import Path as _Path
        _bdir = str(_Path(__file__).resolve().parents[2])
        if _bdir not in _sys.path:
            _sys.path.insert(0, _bdir)
        from paper_trader import evaluate_pick, select_race_bets, db_path as _dbp

        entries = ret["entries"]
        rows = [{
            "race_id": str(race_id),
            "hnum": int(e.get("horse_num", 0)),
            "horse_id": f"{e.get('horse_name', '')} ({e.get('horse_id', '')})" if e.get("horse_id") else str(e.get("horse_name", "")),
            "live_odds": float(e.get("odds", 0.0) or 0.0),
            "prob": float(e.get("prob", 0.0) or 0.0),
            "ev": float(e.get("ev", 0.0) or 0.0),
            "best_roi": float(e.get("best_roi", 0.0) or 0.0), "m_minus": float(e.get("m_minus", 0.0) or 0.0),
            "judge": str(e.get("judge", "") or ""),
            "reason": str(e.get("reason", "") or ""),
        } for e in entries]

        from paper_trader import analyze_race_strategy
        st_d = analyze_race_strategy(str(race_id), rows)
        fav_d = st_d.get("fav")
        sh_d = st_d.get("shadow")
        ret["strategy_banner"] = {
            "venue": st_d.get("venue", ""),
            "fav_hnum": fav_d["hnum"] if fav_d else 0,
            "fav_name": fav_d["horse_name"] if fav_d else "",
            "fav_odds": fav_d["odds"] if fav_d else 0.0,
            "fav_type": st_d.get("fav_type", "NONE"),
            "fav_badge": st_d.get("fav_badge", ""),
            "shadow_tier": sh_d["tier_code"] if sh_d else "",
            "shadow_label": sh_d["tier_label"] if sh_d else "",
            "shadow_horse": f"{sh_d['horse']['hnum']}番 {sh_d['horse']['horse_name']} ({sh_d['horse']['odds']:.1f}倍)" if sh_d else "",
            "axis_horse": f"{st_d['axis']['hnum']}番 {st_d['axis']['horse_name']}" if st_d.get("axis") else "",
            "umaren_opps": [f"{x['hnum']}番{x['horse_name']}({x['odds']:.1f}倍)" for x in st_d.get("umaren_opps", [])],
            "sanrentan_opps": [f"{x['hnum']}番{x['horse_name']}" for x in st_d.get("sanrentan_opps", [])],
        }
        if fav_d and st_d.get("fav_type") not in ("NONE", "SOLID"):
            for e in entries:
                if int(e.get("horse_num") or e.get("umaban") or 0) == fav_d["hnum"]:
                    e["fav_danger_badge"] = st_d.get("fav_badge", "")
        sel_list = st_d["real_picks"]
        sel_map = {p["hnum"]: p for p in sel_list}
        l_map = {}
        _con = _ddb.connect(str(_dbp), read_only=True)
        for hn, st, rs in _con.execute("SELECT horse_num, stake, reason FROM bet_ledger WHERE race_id = ?", [str(race_id)]).fetchall():
            l_map[int(hn)] = (int(st), str(rs or ""))
        m_map = {}
        for hid, ms, ba in _con.execute("SELECT horse_id, COALESCE(m_score, 0), COALESCE(base_ability, 0) FROM predictions WHERE race_id = ?", [str(race_id)]).fetchall():
            m_map[str(hid)] = (float(ms or 0), float(ba or 0))
        _con.close()

        # 全出走馬を「1:実投票済み -> 2:自動投票選抜 -> 3:ROI100%超Mシグナル -> 4:総合M値順」で厳密ランク付け
        scored = []
        for e, r in zip(entries, rows):
            hn = int(e.get("horse_num", 0))
            hid = str(e.get("horse_id") or "")
            ms, ba = m_map.get(hid, (0.0, 0.0))
            ok, rule_msg = evaluate_pick(str(race_id), r)
            is_ledger = hn in l_map
            is_sel = hn in sel_map
            is_roi = float(e.get("best_roi", 0) or 0) > 100.0
            if is_ledger:
                tier = 0
                sub = (-l_map[hn][0], -ms, -float(e.get("ev", 0) or 0))
            elif is_sel:
                tier = 1
                sub = (-sel_map[hn].get("vec_score", 0), -ms, -float(e.get("ev", 0) or 0))
            elif ok or is_roi:
                tier = 2
                sub = (-ms, -float(e.get("best_roi", 0) or 0), -float(e.get("ev", 0) or 0))
            else:
                tier = 3
                sub = (-ms, -ba, float(e.get("odds", 999) or 999))
            scored.append((tier, sub, hn, e, ok, rule_msg, is_ledger, is_sel, is_roi))

        scored.sort(key=lambda x: (x[0], x[1], x[2]))

        honmei_used = False
        aite_used = False
        tanana_cnt = 0
        himo_cnt = 0

        from features.race_context_analyzer import estimate_race_pace, evaluate_horse_weight
        _pcon = _ddb.connect(str(_dbp), read_only=True)
        pace_info = estimate_race_pace(_pcon, str(race_id))
        ret["pace_label"] = pace_info.get("pace_label", "⚖️ 平均")
        ret["pace_code"] = pace_info.get("pace_code", "AVG")
        ret["pace_reason"] = pace_info.get("pace_reason", "")
        ret["pressure_score"] = pace_info.get("pressure_score", 0.0)
        ret["formation"] = pace_info.get("formation", {"nige": [], "senko": [], "sashi": [], "oikomi": []})
        ret["position_shocks"] = pace_info.get("position_shocks", [])
        for e in entries:
            hn_i = int(e.get("horse_num", 0))
            hid_s = f"{e.get('horse_name', '')} ({e.get('horse_id', '')})" if e.get("horse_id") and "(" not in str(e.get("horse_id")) else str(e.get("horse_id") or e.get("horse_name") or "")
            we = evaluate_horse_weight(_pcon, str(race_id), hn_i, hid_s)
            e["best_weight"] = we.get("best_weight", 0)
            e["weight_grade"] = we.get("grade", "N")
            e["weight_tag"] = we.get("tag", "")
        _pcon.close()

        for tier, sub, hn, e, ok, rule_msg, is_ledger, is_sel, is_roi in scored:
            if is_ledger:
                st, l_rs = l_map[hn]
                if l_rs:
                    e["reason"] = l_rs
                if not honmei_used:
                    honmei_used = True
                    e["is_target"] = True
                    e["judge"] = f"🔥 ◎ 勝負軸【複勝 ¥{st:,}】"
                elif not aite_used:
                    aite_used = True
                    e["is_target"] = True
                    e["judge"] = f"🔥 〇 相手筆頭【複勝 ¥{st:,}】"
                else:
                    tanana_cnt += 1
                    e["is_target"] = True
                    e["judge"] = f"▲ 能力上位【複勝 ¥{st:,}】"
            elif is_sel:
                if not honmei_used:
                    honmei_used = True
                    e["is_target"] = True
                    e["judge"] = f"🔥 ◎ 勝負軸 ({sel_map[hn]['rule']})"
                elif not aite_used:
                    aite_used = True
                    e["is_target"] = True
                    e["judge"] = f"🔥 〇 相手筆頭 ({sel_map[hn]['rule']})"
                else:
                    tanana_cnt += 1
                    e["is_target"] = True
                    e["judge"] = "▲ 能力上位 (次点)"
            elif (ok or is_roi) and not aite_used:
                aite_used = True
                e["is_target"] = True
                e["judge"] = "〇 相手筆頭 (Mシグナル)"
            elif tanana_cnt < 2 and (ms > 0 or is_roi):
                tanana_cnt += 1
                e["is_target"] = True
                e["judge"] = "▲ 能力上位"
            elif himo_cnt < 4 and ms > 0:
                himo_cnt += 1
                e["is_target"] = True
                e["judge"] = "△ ヒモ"
            else:
                e["is_target"] = False
                e["judge"] = "-"
    except Exception:
        pass
    return ret


def _apply_full_sync_list(races: list) -> list:
    if not isinstance(races, list):
        return races
    try:
        import sys as _sys, duckdb as _ddb
        from pathlib import Path as _Path
        _bdir = str(_Path(__file__).resolve().parents[2])
        if _bdir not in _sys.path:
            _sys.path.insert(0, _bdir)
        from paper_trader import db_path as _dbp
        _con = _ddb.connect(str(_dbp), read_only=True)
        b_rows = _con.execute("SELECT race_id, horse_num, horse_name, stake, status, finish_rank FROM bet_ledger").fetchall()
        _con.close()
        by_race = {}
        for rid, hn, hnm, st, stt, rk in b_rows:
            tag = f"{hn}番{hnm}(¥{st:,})"
            if stt == "WIN": tag += f"🎯{rk}着"
            elif stt == "LOSE": tag += f"×{rk}着"
            by_race.setdefault(str(rid), []).append(tag)
        from features.race_context_analyzer import estimate_all_races_pace_fast
        _pcon2 = _ddb.connect(str(_dbp), read_only=True)
        _all_rids = [str(r.get("race_id") or r.get("id") or "") for r in races if (r.get("race_id") or r.get("id"))]
        _pace_map = estimate_all_races_pace_fast(_pcon2, _all_rids)
        for r in races:
            rid = str(r.get("race_id") or r.get("id") or "")
            if rid in _pace_map:
                r["pace_label"] = _pace_map[rid].get("pace_label", "⚖️ 平均")
                r["pace_reason"] = _pace_map[rid].get("pace_reason", "")
            if rid in by_race:
                r["active"] = True
                r["status"] = f"🔥 投票済: {' / '.join(by_race[rid])}"
        _pcon2.close()
    except Exception:
        pass
    return races

# [PERMANENT_KARTE_MERGE] get_race_detail に最新カルテ・理想馬体重(race_entries×race_results好走時平均)・馬番順デフォルトを統合
import duckdb as _duckdb_ideal
from pathlib import Path as _Path_ideal

def _compute_ideal_weights(horse_ids: list, horse_names: list) -> dict:
    """race_entries.weight と race_results.finish_pos から、1-3着好走時平均(なければ直近3走実測平均)を算出"""
    db_path = _Path_ideal(__file__).resolve().parents[2] / "data" / "keiba.duckdb"
    if not db_path.exists():
        return {}
    res_map = {}
    try:
        con = _duckdb_ideal.connect(str(db_path), read_only=True)
        # 過去レースの実測馬体重を取得（480ダミーと未来日付レースを除外）
        rows = con.execute("""
            SELECT
                re.horse_id,
                CAST(ROUND(re.weight) AS INT) AS wt,
                COALESCE(rr.finish_pos, 99) AS rk,
                re.race_id
            FROM race_entries re
            LEFT JOIN race_results rr
              ON re.race_id = rr.race_id AND re.horse_id = rr.horse_id
            WHERE re.weight IS NOT NULL
              AND re.weight BETWEEN 350 AND 620
              AND CAST(ROUND(re.weight) AS INT) != 480
              AND SUBSTR(re.race_id, 1, 8) < '20261212'
            ORDER BY re.race_id DESC
        """).fetchall()
        con.close()

        by_key = {}
        for raw_hid, wt, rk, _ in rows:
            s_hid = str(raw_hid or "").strip()
            if not s_hid:
                continue
            by_key.setdefault(s_hid, []).append((wt, rk))
            # 'タンタフェリチア (2024101733)' から馬名部分と10桁ID部分でも引けるように登録
            if " (" in s_hid and s_hid.endswith(")"):
                nm_part, id_part = s_hid[:-1].split(" (", 1)
                by_key.setdefault(nm_part.strip(), []).append((wt, rk))
                by_key.setdefault(id_part.strip(), []).append((wt, rk))

        for k, items in by_key.items():
            good = [w for w, r in items if 1 <= r <= 3]
            vals = good if good else [w for w, _ in items[:3]]
            if vals:
                res_map[k] = round(sum(vals) / len(vals))
    except Exception:
        pass
    return res_map

_orig_get_race_detail = get_race_detail
def get_race_detail(race_id: str):
    res = _orig_get_race_detail(race_id)
    if not isinstance(res, dict) or not res.get("entries"):
        return res
    try:
        from api.karte_router import get_race_karte
        k = get_race_karte(race_id)
        h_map = {}
        if isinstance(k, dict) and k.get("horses"):
            h_map = {str(h.get("horse_name", "")).strip(): h for h in k["horses"] if h.get("horse_name")}

        ideal_map = _compute_ideal_weights([], [])

        for ent in res["entries"]:
            hname = str(ent.get("horse_name") or ent.get("name") or "").strip()
            hid = str(ent.get("horse_id") or "").strip()
            if hname in h_map:
                kh = h_map[hname]
                if kh.get("horse_num"):
                    ent["horse_num"] = kh["horse_num"]
                    ent["umaban"] = kh["horse_num"]
                if kh.get("m_score") is not None:
                    ent["m_score"] = kh["m_score"]
                if kh.get("rank"):
                    ent["rank"] = kh["rank"]
                if kh.get("odds"):
                    ent["odds"] = kh["odds"]

            iw = ideal_map.get(hid) or ideal_map.get(hname)
            if iw:
                ent["ideal_weight"] = iw
                ent["ideal_wt"] = iw
                if ent.get("weight") in (None, 0, 480, 480.0):
                    ent["weight"] = iw

        res = _enrich_entries_meta_and_sort(race_id, res)
        # デフォルトは馬番順（horse_num 昇順）に統一
        res["entries"].sort(key=lambda x: (int(x.get("horse_num") or x.get("umaban") or 999), str(x.get("horse_name") or "")))
    except Exception:
        pass
    return res


def _enrich_entries_meta_and_sort(race_id: str, res: dict) -> dict:
    if not isinstance(res, dict) or not res.get("entries"):
        return res
    try:
        import duckdb as _ddb
        _con = _ddb.connect(str(db_path), read_only=True)
        meta_map = {}
        try:
            for hid10, sa, jky, trn in _con.execute(
                "SELECT horse_id_10, COALESCE(sex_age, ''), COALESCE(jockey_name, ''), COALESCE(trainer_name, '') FROM horse_entry_meta WHERE race_id = ?",
                [str(race_id)]
            ).fetchall():
                meta_map[str(hid10)] = (sa, jky, trn)
        except Exception:
            pass
        # フォールバック：horse_full_results から直近性齢を取得
        sa_fallback = {}
        for hid10, sa in _con.execute(
            "SELECT horse_id_10, sex_age FROM horse_full_results WHERE sex_age IS NOT NULL AND sex_age <> '' QUALIFY ROW_NUMBER() OVER (PARTITION BY horse_id_10 ORDER BY race_id DESC) = 1"
        ).fetchall():
            sa_fallback[str(hid10)] = str(sa)
        _con.close()

        for ent in res["entries"]:
            raw_id = str(ent.get("horse_id") or "")
            m = re.search(r"(\d{10})", raw_id)
            hid10 = m.group(1) if m else raw_id.strip()
            sa, jky, trn = meta_map.get(hid10, ("", "", ""))
            if not sa:
                sa = sa_fallback.get(hid10, "")
            ent["sex_age"] = sa
            ent["jockey"] = jky
            ent["trainer"] = trn
    except Exception:
        pass
    return res
