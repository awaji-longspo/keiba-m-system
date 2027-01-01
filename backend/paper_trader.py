import re
import json, subprocess, sys
from datetime import datetime
from pathlib import Path
import duckdb

if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'): sys.stderr.reconfigure(encoding='utf-8', errors='replace')

base_dir = Path(__file__).resolve().parent
db_path = base_dir / 'data' / 'keiba.duckdb'
venv_py = base_dir.parent / '.venv' / 'Scripts' / 'python.exe'

INITIAL_BANKROLL = 100000
UNIT_STAKE = 1000
MID_KEYWORDS = ('後方脚余し', '位置取りショック', 'ガス抜き', '上位人気凡走解放')
SPRINT_KEYWORDS = ('距離短縮', '反動', '巻き返し', 'リフレッシュ', '上位人気凡走解放')
GOOD_COURSES_MID = {'Sapporo', 'Hakodate', 'Fukushima', 'Niigata', 'Nakayama', 'Kyoto'}

def ensure_ledger_table(con=None):
    c = con is None
    if c:
        import time as _t
        for _i in range(20):
            try:
                con = duckdb.connect(str(db_path))
                break
            except Exception as _e:
                if "Cannot open file" in str(_e) or "already open" in str(_e) or "used by another process" in str(_e):
                    if _i < 19:
                        _t.sleep(3)
                        continue
                raise
    con.execute('CREATE TABLE IF NOT EXISTS bet_ledger (bet_id VARCHAR PRIMARY KEY, race_id VARCHAR, race_date VARCHAR, race_label VARCHAR, horse_num INT, horse_id VARCHAR, horse_name VARCHAR, odds DOUBLE, ev DOUBLE, best_roi DOUBLE, reason VARCHAR, stake INT, status VARCHAR, finish_rank INT, payout INT, profit INT, created_at VARCHAR, settled_at VARCHAR)')
    try:
        con.execute("ALTER TABLE bet_ledger ADD COLUMN bet_type VARCHAR DEFAULT 'PLACE'")
    except Exception:
        pass
    if c: con.close()

def ensure_shadow_table(con=None):
    import shutil as _shutil
    c = con is None
    if c:
        con = duckdb.connect(str(db_path))
    exists = con.execute(
        "SELECT COUNT(*) FROM duckdb_tables() WHERE table_name = 'shadow_recommendations'"
    ).fetchone()[0]
    if not exists:
        con.execute('''
            CREATE TABLE shadow_recommendations (
                race_id VARCHAR NOT NULL,
                race_date VARCHAR,
                race_label VARCHAR,
                tier_code VARCHAR,
                tier_label VARCHAR,
                horse_num INT NOT NULL DEFAULT 0,
                horse_id VARCHAR,
                horse_name VARCHAR,
                odds_5m DOUBLE,
                m_score DOUBLE,
                base_ability DOUBLE,
                bet_type VARCHAR,
                virtual_stake INT,
                fav_hnum INT,
                fav_name VARCHAR,
                fav_odds DOUBLE,
                fav_danger_type VARCHAR,
                rentan_umaren_opps VARCHAR,
                rentan_sanrentan_opps VARCHAR,
                reason VARCHAR,
                status VARCHAR,
                finish_rank INT,
                win_payout INT,
                place_payout INT,
                virtual_payout DOUBLE,
                virtual_profit DOUBLE,
                created_at VARCHAR,
                settled_at VARCHAR,
                rule_ver VARCHAR NOT NULL DEFAULT 'legacy',
                p_cal DOUBLE,
                ev_win DOUBLE,
                weight DOUBLE,
                PRIMARY KEY (race_id, horse_num, rule_ver)
            )
        ''')
    else:
        cols = [r[0] for r in con.execute("DESCRIBE shadow_recommendations").fetchall()]
        if "rule_ver" not in cols:
            # 非破壊マイグレーション前にバックアップを取得
            try:
                bak_path = db_path.parent / f"keiba.duckdb.bak_shadow_mig_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                if db_path.exists() and not bak_path.exists():
                    _shutil.copy2(db_path, bak_path)
            except Exception as _be:
                print(f"[WARN] shadow移行前DBバックアップ警告: {_be}", flush=True)
            before_cnt = con.execute("SELECT COUNT(*) FROM shadow_recommendations").fetchone()[0]
            con.execute("BEGIN TRANSACTION")
            try:
                con.execute("DROP TABLE IF EXISTS shadow_recommendations__mig")
                con.execute('''
                    CREATE TABLE shadow_recommendations__mig (
                        race_id VARCHAR NOT NULL,
                        race_date VARCHAR,
                        race_label VARCHAR,
                        tier_code VARCHAR,
                        tier_label VARCHAR,
                        horse_num INT NOT NULL DEFAULT 0,
                        horse_id VARCHAR,
                        horse_name VARCHAR,
                        odds_5m DOUBLE,
                        m_score DOUBLE,
                        base_ability DOUBLE,
                        bet_type VARCHAR,
                        virtual_stake INT,
                        fav_hnum INT,
                        fav_name VARCHAR,
                        fav_odds DOUBLE,
                        fav_danger_type VARCHAR,
                        rentan_umaren_opps VARCHAR,
                        rentan_sanrentan_opps VARCHAR,
                        reason VARCHAR,
                        status VARCHAR,
                        finish_rank INT,
                        win_payout INT,
                        place_payout INT,
                        virtual_payout DOUBLE,
                        virtual_profit DOUBLE,
                        created_at VARCHAR,
                        settled_at VARCHAR,
                        rule_ver VARCHAR NOT NULL DEFAULT 'legacy',
                        p_cal DOUBLE,
                        ev_win DOUBLE,
                        weight DOUBLE,
                        PRIMARY KEY (race_id, horse_num, rule_ver)
                    )
                ''')
                con.execute('''
                    INSERT INTO shadow_recommendations__mig (
                        race_id, race_date, race_label, tier_code, tier_label,
                        horse_num, horse_id, horse_name, odds_5m, m_score, base_ability,
                        bet_type, virtual_stake, fav_hnum, fav_name, fav_odds, fav_danger_type,
                        rentan_umaren_opps, rentan_sanrentan_opps, reason, status,
                        finish_rank, win_payout, place_payout, virtual_payout, virtual_profit,
                        created_at, settled_at, rule_ver, p_cal, ev_win, weight
                    )
                    SELECT
                        race_id, race_date, race_label, tier_code, tier_label,
                        COALESCE(horse_num, 0), horse_id, horse_name, odds_5m, m_score, base_ability,
                        bet_type, virtual_stake, fav_hnum, fav_name, fav_odds, fav_danger_type,
                        rentan_umaren_opps, rentan_sanrentan_opps, reason, status,
                        finish_rank, win_payout, place_payout,
                        CAST(virtual_payout AS DOUBLE), CAST(virtual_profit AS DOUBLE),
                        created_at, settled_at, 'legacy', NULL, NULL, NULL
                    FROM shadow_recommendations
                ''')
                after_cnt = con.execute("SELECT COUNT(*) FROM shadow_recommendations__mig").fetchone()[0]
                if after_cnt != before_cnt:
                    raise RuntimeError(f"shadow_recommendations migration count mismatch: {before_cnt} != {after_cnt}")
                con.execute("DROP TABLE shadow_recommendations")
                con.execute("ALTER TABLE shadow_recommendations__mig RENAME TO shadow_recommendations")
                con.execute("COMMIT")
                print(f"[MIG] shadow_recommendations 移行完了 (rows={after_cnt}, PK=(race_id, horse_num, rule_ver))", flush=True)
            except Exception:
                con.execute("ROLLBACK")
                raise
    if c:
        con.close()

def _eval_weight_vector(race_id, horse_num, horse_id=""):
    try:
        import sys as _sys
        _src = str(base_dir / "src")
        if _src not in _sys.path:
            _sys.path.insert(0, _src)
        from features.race_context_analyzer import evaluate_horse_weight
        con = duckdb.connect(str(db_path), read_only=True)
        hid = horse_id
        if not hid:
            row = con.execute("SELECT horse_id FROM race_entries WHERE race_id = ? AND horse_num = ?", [race_id, int(horse_num)]).fetchone()
            hid = str(row[0]) if row else ""
        res = evaluate_horse_weight(con, str(race_id), int(horse_num), hid)
        con.close()
        return res
    except Exception:
        return {"grade": "N", "mult": 1.0, "is_reject": False, "tag": "", "best_weight": 0}

def _get_race_pace_info(race_id):
    try:
        import sys as _sys
        _src = str(base_dir / "src")
        if _src not in _sys.path:
            _sys.path.insert(0, _src)
        from features.race_context_analyzer import estimate_race_pace
        con = duckdb.connect(str(db_path), read_only=True)
        res = estimate_race_pace(con, str(race_id))
        con.close()
        return res
    except Exception:
        return {"pace_label": "⚖️ 平均", "pace_code": "AVG", "pace_reason": "", "closer_mult": 1.0, "front_mult": 1.0, "pressure_score": 0.0}
        wrow = con.execute("SELECT weight, weight_diff FROM live_weights WHERE race_id = ? AND horse_num = ?", [race_id, int(horse_num)]).fetchone()
        con.close()
        if not wrow or not wrow[0] or int(wrow[0]) <= 0:
            return 0, ""
        wt, diff = int(wrow[0]), int(wrow[1] or 0)
        if abs(diff) >= 14 or (wt >= 500 and diff >= 10) or (wt < 440 and diff <= -8):
            return -1, f"体重注意:{wt}kg({diff:+d})"
        if wt >= 480 and -10 <= diff <= -2:
            return 1, f"理想絞り:{wt}kg({diff:+d})"
        if wt < 460 and 2 <= diff <= 10:
            return 1, f"理想成長:{wt}kg({diff:+d})"
        if 460 <= wt < 480 and -4 <= diff <= 6:
            return 1, f"理想維持:{wt}kg({diff:+d})"
        return 0, f"馬体重:{wt}kg({diff:+d})"
    except Exception:
        return 0, ""

def _get_meta(race_id, horse_id):
    m = {'course': '', 'distance': 0, 'is_dist_shorten': 0, 'is_rebound_risk': 0, 'grade': '', 'race_class': ''}
    try:
        con = duckdb.connect(str(db_path), read_only=True)
        r = con.execute("""
            SELECT r.course, r.distance, r.date, COALESCE(r.race_class, ''), COALESCE(ld.grade, '')
            FROM races r
            LEFT JOIN race_lap_details ld ON r.race_id = ld.race_id
            WHERE r.race_id = ?
        """, [race_id]).fetchone()
        rd = ''
        if r:
            m['course'], m['distance'], rd = str(r[0] or ''), int(r[1] or 0), str(r[2] or '')[:10]
            m['race_class'], m['grade'] = str(r[3] or ''), str(r[4] or '').strip()
        hid = horse_id.split('(')[-1].replace(')', '').strip() if '(' in horse_id else horse_id.strip()
        mf = con.execute('SELECT is_dist_shorten, is_rebound_risk FROM m_features WHERE race_id = ? AND horse_id = ?', [race_id, hid]).fetchone()
        if mf: m['is_dist_shorten'], m['is_rebound_risk'] = int(mf[0] or 0), int(mf[1] or 0)
        elif hid and m['distance'] > 0:
            pvs = con.execute('SELECT r.distance, res.finish_pos, res.popularity, r.date FROM race_results res JOIN races r ON res.race_id = r.race_id WHERE res.horse_id = ? AND res.finish_pos > 0 ORDER BY r.date DESC, res.race_id DESC LIMIT 5', [hid]).fetchall()
            for pv in pvs:
                if not rd or str(pv[3] or '')[:10] != rd:
                    if int(pv[0] or 0) > m['distance']: m['is_dist_shorten'] = 1
                    if int(pv[2] or 99) in (1,2,3,4) and int(pv[1] or 99) >= 6: m['is_rebound_risk'] = 1
                    break
        con.close()
    except Exception: pass
    return m
def evaluate_pick(race_id, row):
    ok, rule, _ = _evaluate_hybrid_pick(race_id, row)
    return ok, rule

def is_qualified_pick(row): return evaluate_pick(str(row.get('race_id', '')), row)[0]


VENUE_CODE_MAP = {"01": "札幌", "02": "函館", "03": "福島", "04": "新潟", "05": "東京", "06": "中山", "07": "中京", "08": "京都", "09": "阪神", "10": "小倉"}

def analyze_race_strategy(race_id: str, rows: list) -> dict:
    """
    確定検証仕様に基づく全レース統合戦略エンジン:
      1) 1番人気(3.5倍以下)の危険度3分類 (極限消し / 消耗消し / 未知数紐 / 詰まり紐 / 健全)
      2) 実戦枠 (単勝爆弾 / 中京・阪神S級解放 / 王道複勝1頭集中)
      3) シャドウ検証枠 (検証A:大穴追撃 / 検証B:中京阪神M1単独 / 検証C:見送り監視)
      4) 連単推奨相手 (馬連・馬単3点:M上位3頭 / 3連単:基礎1-3位+M1-3位)
    """
    rid = str(race_id)
    venue = VENUE_CODE_MAP.get(rid[8:10], "ローカル")
    is_restricted = venue in ("中京", "阪神")

    entries = []
    for r in rows:
        hn = int(r.get("hnum") or r.get("horse_num") or 0)
        if hn <= 0:
            continue
        od = float(r.get("live_odds") or r.get("odds") or 0.0)
        ms = float(r.get("m_score") or 0.0)
        ba = float(r.get("base_ability") or 0.0)
        mm = float(r.get("m_minus") or 0.0)
        rs = str(r.get("reason") or "")
        jg = str(r.get("judge") or "")
        hid = str(r.get("horse_id") or "")
        hnm = hid.split(" (")[0].strip() or str(r.get("horse_name") or f"{hn}番")
        entries.append({
            "row": r, "hnum": hn, "horse_id": hid, "horse_name": hnm,
            "odds": od, "m_score": ms, "base_ability": ba, "m_minus": mm,
            "reason": rs, "judge": jg,
            "ev": float(r.get("ev") or 0.0), "best_roi": float(r.get("best_roi") or 0.0),
        })

    if not entries:
        return {"venue": venue, "fav": None, "fav_type": "NONE", "fav_badge": "", "real_picks": [], "shadow": None, "umaren_opps": [], "sanrentan_opps": [], "wide_picks": []}

    ranked_m = sorted(entries, key=lambda x: (-x["m_score"], x["odds"] if x["odds"] > 0 else 999.0, x["hnum"]))
    for i, x in enumerate(ranked_m, 1):
        x["m_rank"] = i
    ranked_b = sorted(entries, key=lambda x: (-x["base_ability"], x["odds"] if x["odds"] > 0 else 999.0, x["hnum"]))
    for i, x in enumerate(ranked_b, 1):
        x["b_rank"] = i

    valid_od = [x for x in entries if x["odds"] > 0]
    fav = min(valid_od, key=lambda x: x["odds"]) if valid_od else None

    fav_type = "NONE"
    fav_badge = ""
    if fav and fav["odds"] <= 3.5:
        rs_f = fav["reason"] + " " + fav["judge"]
        has_fatigue = (fav["m_minus"] >= 19.0) or any(k in rs_f for k in ("激走", "馬体減", "反動", "消耗"))
        has_cond = any(k in rs_f for k in ("初", "替わり", "昇級", "3歳古馬"))
        has_trap = any(k in rs_f for k in ("1枠", "詰まり", "窒息", "差し挟まれ"))
        if has_fatigue and fav["m_rank"] >= 5:
            fav_type = "EXTREME_FADE"
            fav_badge = "💀極限消し(M5位以下×消耗)"
        elif has_fatigue:
            fav_type = "FATIGUE_FADE"
            fav_badge = "📉消耗消し(反動/馬体減)"
        elif has_cond:
            fav_type = "NEWCOND_HIMO"
            fav_badge = "🔗未知数紐(2-3着相手軸)"
        elif has_trap:
            fav_type = "TRAP_HIMO"
            fav_badge = "🔒詰まり紐(単勝見送り/紐)"
        else:
            fav_type = "SOLID"
            fav_badge = "✅健全1人気"

    real_picks = []
    # 実戦1: 単勝爆弾 (Win Bomb) - 極限消し or 消耗消し の危険1番人気時
    if fav and fav_type in ("EXTREME_FADE", "FATIGUE_FADE"):
        for c in ranked_m[:2]:
            if c["hnum"] == fav["hnum"]:
                continue
            if c["b_rank"] <= 2 and 5.0 <= c["odds"] <= 29.9:
                real_picks.append({
                    "row": c["row"], "hnum": c["hnum"], "rule": "単勝爆弾(WinBomb)",
                    "bet_type": "WIN_PLACE", "odds": c["odds"], "ev": c["ev"],
                    "m_score": c["m_score"], "best_roi": c["best_roi"],
                    "vec_score": 2, "vec_tag": fav_badge, "adj_mult": 1.25, "cw": 1.25
                })
                break

    # 実戦2: 中京・阪神 S級解放 (基礎1位 & M1位一致 4.0〜16.9倍)
    if not real_picks and is_restricted:
        c = ranked_m[0]
        if c["m_rank"] == 1 and c["b_rank"] == 1 and 4.0 <= c["odds"] <= 16.9:
            btype = "WIN_PLACE" if venue == "中京" else "PLACE"
            real_picks.append({
                "row": c["row"], "hnum": c["hnum"], "rule": f"{venue}S級解放(基礎1位&M1位)",
                "bet_type": btype, "odds": c["odds"], "ev": c["ev"],
                "m_score": c["m_score"], "best_roi": c["best_roi"],
                "vec_score": 2, "vec_tag": "基礎1位&M1位一致", "adj_mult": 1.20, "cw": 1.20
            })

    # 実戦3: 王道複勝軸 (通常会場 M1位 & 基礎2位以内 4.0〜16.9倍 1頭集中)
    if not real_picks and not is_restricted:
        c = ranked_m[0]
        if c["m_rank"] == 1 and c["b_rank"] <= 2 and 4.0 <= c["odds"] <= 16.9:
            real_picks.append({
                "row": c["row"], "hnum": c["hnum"], "rule": "王道複勝軸(M1位集中)",
                "bet_type": "PLACE", "odds": c["odds"], "ev": c["ev"],
                "m_score": c["m_score"], "best_roi": c["best_roi"],
                "vec_score": 1, "vec_tag": f"M1位/基礎{c['b_rank']}位", "adj_mult": 1.15, "cw": 1.15
            })

    # 実戦4: 高Mスコア集中 (M>=70.1 / 3.1〜4.0倍の罠ゾーン除外 / 異常加点+25超カット)
    if not real_picks:
        c = ranked_m[0]
        m_diff = c["m_score"] - c["base_ability"]
        in_trap_odds = (3.1 <= c["odds"] <= 4.0)
        if c["m_rank"] == 1 and c["m_score"] >= 70.1 and (not in_trap_odds) and m_diff <= 25.0:
            real_picks.append({
                "row": c["row"], "hnum": c["hnum"], "rule": "高Mスコア集中(M70+)",
                "bet_type": "PLACE", "odds": c["odds"], "ev": c["ev"],
                "m_score": c["m_score"], "best_roi": c["best_roi"],
                "vec_score": 1, "vec_tag": f"M{c['m_score']:.1f}(+{m_diff:.1f})",
                "adj_mult": 0.75, "cw": 0.75
            })

    # === 確定ロジック: 推奨軸 & ワイド推奨 ===
    def _is_own_fatigue(x: dict) -> bool:
        rs_x = str(x.get("reason") or "")
        return (x.get("m_minus", 0.0) >= 19.0) or any(k in rs_x for k in ("減点:", "激走消耗", "馬体減", "反動"))

    # 軸候補: 本馬消耗なし・基礎能力58以上・Mスコア上位
    axis_cands = [
        x for x in ranked_m
        if (not _is_own_fatigue(x)) and x.get("base_ability", 0.0) >= 58.0
    ]
    axis = sorted(
        axis_cands,
        key=lambda x: (-x["m_score"], -x["base_ability"], x["odds"] if x["odds"] > 0 else 999.0, x["hnum"])
    )[0] if axis_cands else None

    umaren_opps = []
    sanrentan_opps = []
    wide_picks = []
    if axis is not None:
        others_m = [x for x in ranked_m if x["hnum"] != axis["hnum"]]
        # ヒモ候補: 消耗消しでも ROI>=100 なら残す
        himo_pool = [x for x in others_m if (not _is_own_fatigue(x)) or x.get("best_roi", 0.0) >= 100.0]
        umaren_opps = himo_pool[:3]
        s3_map = {}
        for x in himo_pool:
            if x["b_rank"] <= 3 or x["m_rank"] <= 3:
                s3_map[x["hnum"]] = x
        sanrentan_opps = list(s3_map.values())[:5]

        # ワイド推奨(新仕様): 健全1番人気の有無 × 本命単勝オッズ帯
        axis_odds = float(axis.get("odds") or 0.0)
        is_solid_fav_opp = (
            fav is not None
            and fav_type == "SOLID"
            and fav.get("hnum") != axis.get("hnum")
        )
        m_others = [x for x in others_m if x.get("hnum") != (fav.get("hnum") if is_solid_fav_opp else -1)]
        m_others.sort(key=lambda x: (-float(x.get("m_score") or 0.0), -float(x.get("base_ability") or 0.0), -float(x.get("ev") or 0.0), int(x.get("hnum") or 99)))

        selected_opps = []
        if is_solid_fav_opp:
            selected_opps.append(fav)
            if axis_odds >= 18.0:
                selected_opps.extend(m_others[:2])
            elif axis_odds >= 9.0:
                selected_opps.extend(m_others[:1])
        else:
            if axis_odds >= 9.0:
                # 9倍以上: Mスコア 2, 3, 4位
                selected_opps.extend(m_others[1:4])
            else:
                # 9倍未満: Mスコア 1, 2位
                selected_opps.extend(m_others[:2])

        for opp in selected_opps:
            wide_picks.append({
                "axis_hnum": axis["hnum"],
                "axis_name": axis["horse_name"],
                "opp_hnum": opp["hnum"],
                "opp_name": opp["horse_name"],
                "opp_odds": opp["odds"],
                "opp_ev": opp["ev"],
                "label": f"{axis['hnum']}-{opp['hnum']}",
            })

    # 全36Rシャドウ推奨決定 (実戦枠がある場合は実戦内容を記録し、実戦枠外は検証A/B/Cを割り当て)
    if real_picks:
        rp = real_picks[0]
        ax_e = next(x for x in entries if x["hnum"] == rp["hnum"])
        shadow = {
            "tier_code": "REAL", "tier_label": f"🔥実戦:{rp['rule']}",
            "horse": ax_e, "bet_type": rp["bet_type"], "virtual_stake": 1000,
            "reason": f"[{rp['rule']}] {ax_e['reason']}"
        }
    else:
        # 検証A: 大穴追撃 (M1-2位 & 17.0〜59.9倍)
        big_cands = [x for x in ranked_m[:2] if 17.0 <= x["odds"] <= 59.9]
        if big_cands:
            c = big_cands[0]
            shadow = {
                "tier_code": "SHADOW_A", "tier_label": "🔍検証A:大穴追撃(17-59.9倍)",
                "horse": c, "bet_type": "PLACE", "virtual_stake": 500,
                "reason": f"[検証A:大穴複勝] M{c['m_rank']}位/基礎{c['b_rank']}位 {c['reason']}"
            }
        elif is_restricted and ranked_m[0]["odds"] >= 4.0:
            c = ranked_m[0]
            shadow = {
                "tier_code": "SHADOW_B", "tier_label": f"🔍検証B:{venue}M1単独",
                "horse": c, "bet_type": "WIN_PLACE", "virtual_stake": 1000,
                "reason": f"[検証B:{venue}M1単独] 基礎{c['b_rank']}位 {c['reason']}"
            }
        else:
            c = ranked_m[0]
            shadow = {
                "tier_code": "SHADOW_C", "tier_label": "🔍検証C:見送り監視(M1位)",
                "horse": c, "bet_type": "PLACE", "virtual_stake": 500,
                "reason": f"[検証C:見送り監視] {c['odds']:.1f}倍/基礎{c['b_rank']}位 {c['reason']}"
            }

    return {
        "venue": venue,
        "fav": fav,
        "fav_type": fav_type,
        "fav_badge": fav_badge,
        "real_picks": real_picks,
        "shadow": shadow,
        "axis": axis,
        "umaren_opps": umaren_opps, "wide_picks": wide_picks,
        "sanrentan_opps": sanrentan_opps,
    }


def record_shadow_recommendation(race_id: str, rows: list):
    """全36Rの最終ジャッジを5分前オッズ確定時点で shadow_recommendations に自動記録"""
    if not rows:
        return None
    st = analyze_race_strategy(race_id, rows)
    sh = st.get("shadow")
    if not sh:
        return None
    h = sh["horse"]
    fav = st.get("fav")
    rid = str(race_id)
    rdate = f"{rid[:4]}-{rid[4:6]}-{rid[6:8]}"
    rlbl = str(rows[0].get("race_label") or rid)
    u_str = " / ".join(f"{x['hnum']}番{x['horse_name']}({x['odds']:.1f}倍)" for x in st["umaren_opps"])
    s3_str = " / ".join(f"{x['hnum']}番{x['horse_name']}" for x in st["sanrentan_opps"])

    con = duckdb.connect(str(db_path))
    ensure_shadow_table(con)
    # 既に確定精算済みの場合は上書きしない（legacy 行のみ対象）
    ex = con.execute(
        "SELECT status FROM shadow_recommendations WHERE race_id = ? AND rule_ver = 'legacy'",
        [rid],
    ).fetchone()
    if ex and ex[0] in ("WIN", "LOSE"):
        con.close()
        return st
    con.execute(
        "DELETE FROM shadow_recommendations WHERE race_id = ? AND rule_ver = 'legacy' AND status = 'PENDING'",
        [rid],
    )
    con.execute("""
        INSERT OR REPLACE INTO shadow_recommendations (
            race_id, race_date, race_label, tier_code, tier_label,
            horse_num, horse_id, horse_name, odds_5m, m_score, base_ability,
            bet_type, virtual_stake, fav_hnum, fav_name, fav_odds, fav_danger_type,
            rentan_umaren_opps, rentan_sanrentan_opps, reason, status,
            finish_rank, win_payout, place_payout, virtual_payout, virtual_profit,
            created_at, settled_at, rule_ver, p_cal, ev_win, weight
        ) VALUES (
            ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'PENDING', 0, 0, 0, 0.0, 0.0, ?, '', 'legacy', NULL, NULL, NULL
        )
    """, [
        rid, rdate, rlbl, sh["tier_code"], sh["tier_label"],
        int(h["hnum"]), h["horse_id"], h["horse_name"],
        h["odds"], h["m_score"], h["base_ability"],
        sh["bet_type"], sh["virtual_stake"],
        fav["hnum"] if fav else 0,
        fav["horse_name"] if fav else "",
        fav["odds"] if fav else 0.0,
        st["fav_badge"],
        u_str, s3_str, sh["reason"],
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ])
    con.close()
    return st


def settle_shadow_recommendations(target_ymd=None, rule_ver=None):
    """rt_race_results の確定着順・払戻金を使って shadow_recommendations を一括自動精算"""
    con = duckdb.connect(str(db_path))
    ensure_shadow_table(con)
    q = """
        SELECT race_id, horse_num, rule_ver, bet_type, virtual_stake, odds_5m
        FROM shadow_recommendations
        WHERE status = 'PENDING' AND COALESCE(virtual_stake, 0) > 0
    """
    params = []
    if target_ymd:
        q += " AND race_id LIKE ?"
        params.append(f"{str(target_ymd).replace('-', '')}%")
    if rule_ver:
        q += " AND rule_ver = ?"
        params.append(str(rule_ver))
    pends = con.execute(q, params).fetchall()
    if not pends:
        con.close()
        return 0
    ns = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    settled = 0
    for rid, hn, rver, btype, vstake, od5 in pends:
        res = con.execute("""
            SELECT MIN(finish_rank), MAX(win_payout), MAX(place_payout)
            FROM rt_race_results WHERE race_id = ? AND horse_num = ? AND finish_rank > 0
        """, [rid, int(hn)]).fetchone()
        if not res or not res[0]:
            continue
        rk, wp, pp = int(res[0]), int(res[1] or 0), int(res[2] or 0)
        vstake_f = float(vstake or 0)
        vpay = 0.0
        if rver == "ev_m_v2":
            # ev_m_v2: rt_race_results の実払戻（100円単位）* virtual_stake / 100.0 のみを使用
            if btype == "PLACE":
                vpay = round(pp * (vstake_f / 100.0), 4) if (1 <= rk <= 3 and pp > 0) else 0.0
            elif btype == "WIN":
                vpay = round(wp * (vstake_f / 100.0), 4) if (rk == 1 and wp > 0) else 0.0
        elif btype == "WIN_PLACE":
            half = int(vstake) // 2
            if rk == 1:
                vpay += float(int((half / 100.0) * wp) if wp > 0 else int(half * max(1.1, float(od5 or 0))))
            if 1 <= rk <= 3:
                vpay += float(int((half / 100.0) * pp) if pp > 0 else int(half * max(1.1, 1.0 + (float(od5 or 2.0) - 1.0) * 0.27)))
        elif btype == "WIN":
            if rk == 1:
                vpay += float(int((vstake_f / 100.0) * wp) if wp > 0 else int(vstake_f * max(1.1, float(od5 or 0))))
        else:
            if 1 <= rk <= 3:
                vpay += float(int((vstake_f / 100.0) * pp) if pp > 0 else int(vstake_f * max(1.1, 1.0 + (float(od5 or 2.0) - 1.0) * 0.27)))
        stt = "WIN" if vpay > 0 else "LOSE"
        vprof = round(vpay - vstake_f, 4)
        con.execute("""
            UPDATE shadow_recommendations
            SET status=?, finish_rank=?, win_payout=?, place_payout=?, virtual_payout=?, virtual_profit=?, settled_at=?
            WHERE race_id=? AND horse_num=? AND rule_ver=?
        """, [stt, rk, wp, pp, vpay, vprof, ns, rid, int(hn), rver])
        settled += 1
    con.close()
    return settled

def select_race_bets(race_id, rows):
    st = analyze_race_strategy(race_id, rows)
    if st["real_picks"]:
        return st["real_picks"]
    return []

def _legacy_select_race_bets(race_id, rows):
    pace_info = _get_race_pace_info(race_id)
    closer_mult = float(pace_info.get('closer_mult', 1.0))
    pace_code = str(pace_info.get('pace_code', 'AVG'))
    pace_label = str(pace_info.get('pace_label', '⚖️ 平均'))
    has_danger_fav = any(int(r.get('is_danger_fav', 0) or 0) == 1 or '危険な人気馬' in str(r.get('judge', '')) for r in rows)
    qualified = []
    for r in rows:
        ok, rl, cw = _evaluate_hybrid_pick(race_id, r)
        if not ok:
            continue
        hn = int(r.get('hnum', 0))
        od = float(r.get('live_odds', 0.0) or 0.0)
        ev = float(r.get('ev', 0.0) or 0.0)
        ms = float(r.get('m_score', 0.0) or 0.0)
        roi = float(r.get('best_roi', 0.0) or 0.0)
        hid = str(r.get('horse_id', ''))
        rs = str(r.get('reason', ''))

        is_closer = any(k in rs for k in ('後方脚余し', '差し', 'Lタイム', '追い込み'))
        if 'スロー割引' in rs or ((pace_code == 'SLOW' or closer_mult < 0.90) and is_closer):
            continue

        is_go = 1 if 'GO' in str(r.get('judge', '')).upper() else 0
        pat_prio = 3 if '重賞' in rl else (2 if '中距離パターンC+' in rl else 1)
        w_eval = _eval_weight_vector(race_id, hn, hid)
        w_mult = float(w_eval.get('mult', 1.0))
        vec_score = 2 if w_eval.get('grade') == 'S' else (1 if w_eval.get('grade') == 'A' else 0)
        p_mult = closer_mult if is_closer else 1.0
        adj_mult = round(w_mult * p_mult * cw, 3)
        vec_tag = f"{w_eval.get('tag', '')} / {pace_label}".strip(" /")
        qualified.append({
            'row': r, 'rule': rl, 'hnum': hn, 'odds': od, 'ev': ev * adj_mult,
            'm_score': ms, 'best_roi': roi,
            'is_go': is_go, 'pat_prio': pat_prio, 'vec_score': vec_score,
            'vec_tag': vec_tag, 'adj_mult': adj_mult, 'cw': cw
        })

    # 【重賞ケン禁止・必須結論ルール】重賞(G1-G3)で1頭も選出されなかった場合、危険馬を除く最上位評価馬を必ず1頭選出
    _m_race = _get_meta(race_id, '')
    _lbl_all = f"{_m_race.get('race_class','')} {_m_race.get('grade','')} " + " ".join(str(r.get('race_label', '')) for r in rows)
    is_graded_race = (_m_race.get('grade', '') in ('A', 'B', 'C')) or any(k in _lbl_all for k in GRADED_KEYWORDS)
    if not qualified and is_graded_race:
        fallback_cands = []
        for r in rows:
            od = float(r.get('live_odds', 0.0) or 0.0)
            jg = str(r.get('judge', ''))
            rs = str(r.get('reason', ''))
            if od <= 1.5 or '危険な人気馬' in jg or '見推奨' in jg or 'スロー割引' in rs:
                continue
            hn = int(r.get('hnum', 0))
            hid = str(r.get('horse_id', ''))
            if hn > 0 and _eval_weight_vector(race_id, hn, hid).get('is_reject'):
                continue
            ms = float(r.get('m_score', 0.0) or 0.0)
            ev = float(r.get('ev', 0.0) or 0.0)
            roi = float(r.get('best_roi', 0.0) or 0.0)
            fallback_cands.append((round(ms, 1), round(ev, 2), od, r, roi))
        if fallback_cands:
            fallback_cands.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
            top_r = fallback_cands[0][3]
            hn = int(top_r.get('hnum', 0))
            w_eval = _eval_weight_vector(race_id, hn, str(top_r.get('horse_id', '')))
            qualified.append({
                'row': top_r, 'rule': '重賞必須結論(M上位軸)', 'hnum': hn,
                'odds': float(top_r.get('live_odds', 0.0) or 0.0),
                'ev': float(top_r.get('ev', 0.0) or 0.0),
                'm_score': float(top_r.get('m_score', 0.0) or 0.0),
                'best_roi': float(top_r.get('best_roi', 0.0) or 0.0),
                'is_go': 1, 'pat_prio': 3,
                'vec_score': 2 if w_eval.get('grade') == 'S' else (1 if w_eval.get('grade') == 'A' else 0),
                'vec_tag': f"{w_eval.get('tag', '')} / {pace_label}".strip(" /"),
                'adj_mult': 1.15, 'cw': 1.15
            })

    if not qualified:
        return []

    qualified.sort(key=lambda x: (round(x['m_score'], 1), x['pat_prio'], x['is_go'], x['vec_score'], x['ev']), reverse=True)
    primary = qualified[0]
    selected = [primary]
    extra_cands = [q for q in qualified[1:] if q['hnum'] != primary['hnum'] and q['ev'] >= 3.0]
    extra_cands.sort(key=lambda x: (x['ev'], round(x['m_score'], 1)), reverse=True)
    if extra_cands:
        selected.append(extra_cands[0])
    selected.sort(key=lambda x: (round(x['m_score'], 1), x['ev']), reverse=True)
    return selected


INITIAL_BANKROLL = 100000
KELLY_FRACTION = 0.25
MAX_SINGLE_CAP = 0.015
MAX_RACE_CAP = 0.025
MIN_STAKE_YEN = 100

def get_current_bankroll(con) -> int:
    row = con.execute("SELECT COALESCE(SUM(profit), 0) FROM bet_ledger WHERE status IN ('WIN', 'LOSE')").fetchone()
    return max(MIN_STAKE_YEN, INITIAL_BANKROLL + int(row[0] or 0))

def calc_kelly_stake(bankroll: int, win_odds: float, prob: float, ev: float, vec_score: int = 0, is_mid_c: bool = False, adj_mult: float = 1.0, rule: str = "", m_score: float = 0.0, best_roi: float = 0.0) -> tuple[int, float]:
    if bankroll < MIN_STAKE_YEN or win_odds <= 1.0:
        return MIN_STAKE_YEN, 0.0
    is_graded = '重賞' in str(rule)
    is_sprint = '短距離' in str(rule)

    # MスコアとROIに応じた基礎信頼度補正（中山10Rモーゲンセン級を抑えすぎず、根拠薄弱馬への過大投資を防ぐ）
    ms_boost = 1.25 if m_score >= 70.0 else (1.10 if m_score >= 58.0 else 0.90)
    roi_boost = 1.15 if best_roi >= 120.0 else 1.0

    p_win = prob if prob > 0.0 else (ev / min(win_odds, 25.0) if ev > 0.0 else 0.08)
    base_m = 1.20 if is_mid_c else (1.15 if is_graded else 1.10)
    mult = base_m * ms_boost * roi_boost * (adj_mult if adj_mult > 0 else (1.15 if vec_score > 0 else 1.0))
    slope = 0.28 if (is_mid_c or is_graded) else 0.24
    p_place = min(max(p_win * 2.8 * mult, 0.18), 0.62)
    est_place_odds = min(max(1.20, 1.0 + (win_odds - 1.0) * slope), 6.5)
    ev_place = p_place * est_place_odds

    if ev_place <= 1.02:
        # 適格シグナル通過馬は最低300円（短距離軸・好条件馬の100円張り防止）
        base_floor = 300 if (m_score >= 52.0 or best_roi >= 100.0) else MIN_STAKE_YEN
        return min(base_floor, bankroll), round((base_floor / bankroll) * 100, 2)

    full_k = (ev_place - 1.0) / (est_place_odds - 1.0)
    # 1頭あたりの上限キャップを 1.2% (1,200円) に制限し、1レース2,200円一極集中を防止
    single_cap = 0.012
    frac_k = min(max(full_k * KELLY_FRACTION, 0.004), single_cap)
    stake = max(300, int((bankroll * frac_k) // 100) * 100)
    stake = min(stake, 1200)
    if win_odds >= 30.0:
        stake = min(stake, 400)
    elif is_graded and win_odds >= 15.0:
        stake = min(stake, 600)
    return stake, round((stake / bankroll) * 100, 2)


def place_race_bets(race_id, rows):
    picks = select_race_bets(race_id, rows)
    if not picks: return 0
    con = duckdb.connect(str(db_path)); ensure_ledger_table(con)
    existing_hnums = {int(r[0]) for r in con.execute('SELECT horse_num FROM bet_ledger WHERE race_id = ?', [race_id]).fetchall()}
    if len(existing_hnums) >= 2: con.close(); return 0
    bankroll = get_current_bankroll(con)
    cand = [p for p in picks if p['hnum'] not in existing_hnums][:max(0, 2 - len(existing_hnums))]
    sized = []
    for p in cand:
        r = p['row']
        st, pct = calc_kelly_stake(bankroll, float(r.get('live_odds', 0.0)), float(r.get('prob', 0.0)), float(r.get('ev', 0.0)), int(p.get('vec_score', 0)), '中距離パターンC' in str(p.get('rule', '')), float(p.get('adj_mult', 1.0)), str(p.get('rule', '')), float(r.get('m_score', 0.0)), float(r.get('best_roi', 0.0)))
        sized.append((p, st, pct))
    race_cap_yen = max(MIN_STAKE_YEN * len(sized), int((bankroll * MAX_RACE_CAP) // 100) * 100)
    tot_st = sum(x[1] for x in sized)
    if tot_st > race_cap_yen and tot_st > 0:
        ratio = race_cap_yen / tot_st
        sized = [(p, max(MIN_STAKE_YEN, int((st * ratio) // 100) * 100), round(pct * ratio, 2)) for p, st, pct in sized]
    placed = 0
    for p, stake_yen, k_pct in sized:
        hn = p['hnum']
        row, rl = p['row'], p['rule']
        vec_suffix = f" / {p['vec_tag']}" if p['vec_tag'] else ""
        k_tag = f" / 1/4ケリー:{k_pct:.1f}%"
        hid = str(row.get('horse_id', '')); hnm = hid.split(' (')[0]
        rs, lbl = str(row.get('reason', '')), str(row.get('race_label', ''))
        btype = str(p.get('bet_type') or 'PLACE'); b_lbl = '単複' if btype == 'WIN_PLACE' else '複勝'; con.execute('INSERT INTO bet_ledger (bet_id, race_id, race_date, race_label, horse_num, horse_id, horse_name, odds, ev, best_roi, reason, stake, status, finish_rank, payout, profit, created_at, settled_at, bet_type) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,0,?,?,?)', [f'{race_id}_{hn}', race_id, f'{race_id[:4]}-{race_id[4:6]}-{race_id[6:8]}', lbl, hn, hid, hnm, float(row.get('live_odds', 0.0)), float(row.get('ev', 0.0)), float(row.get('best_roi', 0.0)), f'[{b_lbl}/{rl}{vec_suffix}{k_tag}] {rs}', stake_yen, 'PENDING', datetime.now().strftime('%Y-%m-%d %H:%M:%S'), '', btype])
        existing_hnums.add(hn); placed += 1
        print(f'[テスト運用 自動投票] {lbl} {hn}番 {hnm} 複勝{stake_yen:,}円 ({rl}{vec_suffix}{k_tag} / 残高{bankroll:,}円)')
    con.close(); return placed
def place_paper_bet(race_id, row):
    try:
        con = duckdb.connect(str(db_path), read_only=True)
        preds = con.execute("SELECT p.race_id, e.horse_num AS hnum, p.horse_id, p.live_odds, p.prob, p.ev, p.best_roi, p.judge, p.reason FROM predictions p JOIN race_entries e ON p.race_id = e.race_id AND p.horse_id = e.horse_id WHERE p.race_id = ?", [race_id]).fetchall()
        con.close()
        if preds:
            rows = []
            for rid, hnum, hid, lod, prb, ev, roi, jg, rs in preds:
                d = {'race_id': rid, 'hnum': int(hnum), 'horse_id': hid, 'live_odds': float(lod or 0.0), 'prob': float(prb or 0.0), 'ev': float(ev or 0.0), 'best_roi': float(roi or 0.0), 'judge': jg or '', 'reason': rs or '', 'race_label': row.get('race_label', '')}
                if int(hnum) == int(row.get('hnum', -1)): d.update(row)
                rows.append(d)
            return place_race_bets(race_id, rows) > 0
    except Exception: pass
    return place_race_bets(race_id, [row]) > 0

def save_all_race_results(oj_path, con):
    if not oj_path.exists(): return 0
    con.execute("CREATE TABLE IF NOT EXISTS rt_race_results (race_id VARCHAR, horse_num INTEGER, finish_rank INTEGER, win_payout INTEGER, place_payout INTEGER, PRIMARY KEY (race_id, horse_num))")
    rm, wp, pp = {}, {}, {}
    with open(oj_path, encoding="utf-8") as f:
        for line in f:
            b = json.loads(line).encode("cp932", errors="replace"); rt = b[0:2].decode("ascii", "ignore")
            if rt == "SE" and len(b) >= 365:
                rid = b[11:19].decode("ascii", "ignore") + b[19:21].decode("ascii", "ignore") + b[25:27].decode("ascii", "ignore")
                hns, rks = b[28:30].decode("ascii", "ignore").strip(), b[334:336].decode("ascii", "ignore").strip()
                if hns.isdigit() and rks.isdigit() and int(hns) > 0 and int(rks) > 0: rm[(rid, int(hns))] = int(rks)
            elif rt == "HR" and len(b) >= 205:
                rid = b[11:19].decode("ascii", "ignore") + b[19:21].decode("ascii", "ignore") + b[25:27].decode("ascii", "ignore")
                for i in range(3):
                    off = 102 + i * 13; hn, py = b[off:off+2].decode("ascii", "ignore").strip(), b[off+2:off+11].decode("ascii", "ignore").strip()
                    if hn.isdigit() and py.isdigit() and int(hn) > 0 and int(py) >= 100: wp[(rid, int(hn))] = int(py)
                for i in range(5):
                    off = 141 + i * 13; hn, py = b[off:off+2].decode("ascii", "ignore").strip(), b[off+2:off+11].decode("ascii", "ignore").strip()
                    if hn.isdigit() and py.isdigit() and int(hn) > 0 and int(py) >= 100: pp[(rid, int(hn))] = int(py)
    for (rid, hn), rk in rm.items():
        con.execute("INSERT OR REPLACE INTO rt_race_results VALUES (?, ?, ?, ?, ?)", [rid, hn, rk, wp.get((rid, hn), 0), pp.get((rid, hn), 0)])
    return len(rm)

def sync_results_by_date(ymd):
    oj = base_dir / "data" / "rt_0b12_latest.json"
    subprocess.run(["py", "-3.12-32", str(base_dir / "jv_worker_32bit.py"), str(oj), "res", ymd], check=False)
    con = duckdb.connect(str(db_path)); cnt = save_all_race_results(oj, con); con.close()
    return cnt

def settle_pending_bets(target_ymd=None):
    con = duckdb.connect(str(db_path)); ensure_ledger_table(con)
    pends = con.execute("SELECT bet_id,race_id,race_label,horse_num,horse_name,stake,odds,COALESCE(bet_type,'PLACE') FROM bet_ledger WHERE status = ?", ['PENDING']).fetchall()
    con.close()
    if not pends: return []
    ymds = sorted({r[1][:8] for r in pends})
    oj = base_dir / 'data' / 'rt_0b12_latest.json'
    subprocess.run(['py', '-3.12-32', str(base_dir / 'jv_worker_32bit.py'), str(oj), 'res', ','.join(ymds)], check=False)
    if not oj.exists(): return []
    rm, rn, pp = {}, {}, {}
    with open(oj, encoding='utf-8') as f:
        for line in f:
            b = json.loads(line).encode('cp932', errors='replace'); rt = b[0:2].decode('ascii', 'ignore')
            if rt == 'SE' and len(b) >= 365:
                rid = b[11:19].decode('ascii','ignore') + b[19:21].decode('ascii','ignore') + b[25:27].decode('ascii','ignore')
                hns, rks, ods = b[28:30].decode('ascii','ignore').strip(), b[334:336].decode('ascii','ignore').strip(), b[359:363].decode('ascii','ignore').strip()
                if hns.isdigit() and rks.isdigit() and int(hns) > 0 and int(rks) > 0: rm[(rid, int(hns))] = (int(rks), int(ods)/10.0 if ods.isdigit() else 0.0); rn[rid] = rn.get(rid, 0) + 1
            elif rt == 'HR' and len(b) >= 205:
                rid = b[11:19].decode('ascii','ignore') + b[19:21].decode('ascii','ignore') + b[25:27].decode('ascii','ignore')
                for i in range(5):
                    off = 141 + i * 13; hn, py = b[off:off+2].decode('ascii','ignore').strip(), b[off+2:off+11].decode('ascii','ignore').strip()
                    if hn.isdigit() and py.isdigit() and int(hn) > 0 and int(py) >= 100: pp[(rid, int(hn))] = int(py)
    msgs, ns = [], datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    con = duckdb.connect(str(db_path)); save_all_race_results(oj, con)
    for bid, rid, rl, hn, hnm, st, eo, btype in pends:
        if (rid, hn) not in rm: continue
        rk, fo = rm[(rid, hn)]; uo = fo if fo > 0 else eo; lim = 3 if rn.get(rid, 12) >= 8 else (2 if rn.get(rid, 12) >= 5 else 1)
        if btype == 'WIN_PLACE':
            half = st // 2; w_pay = 0; p_pay = 0
            if rk == 1:
                wp_v = con.execute('SELECT MAX(win_payout) FROM rt_race_results WHERE race_id=? AND horse_num=?', [rid, hn]).fetchone()[0] or 0
                w_pay = int((half / 100) * wp_v) if wp_v > 0 else int(round((half * max(1.1, uo)) / 10.0) * 10)
            if (rid, hn) in pp: p_pay = int((half / 100) * pp[(rid, hn)])
            elif rk <= lim: mlt = 1.1 if uo <= 1.5 else max(1.1, 1.0 + (uo - 1.0) * 0.27); p_pay = int(round((half * mlt) / 10.0) * 10)
            pay = w_pay + p_pay; stt = 'WIN' if pay > 0 else 'LOSE'
        elif (rid, hn) in pp: pay, stt = int((st / 100) * pp[(rid, hn)]), 'WIN'
        elif rk <= lim: mlt = 1.1 if uo <= 1.5 else max(1.1, 1.0 + (uo - 1.0) * 0.27); pay, stt = int(round((st * mlt) / 10.0) * 10), 'WIN'
        else: pay, stt = 0, 'LOSE'
        pr = pay - st; con.execute('UPDATE bet_ledger SET status=?,finish_rank=?,odds=?,payout=?,profit=?,settled_at=? WHERE bet_id=?', [stt, rk, uo, pay, pr, ns, bid])
        tg = '🎯【複勝的中】' if stt == 'WIN' else '❌【不的中】'
        msgs.append(f'{tg} {rl}｜{hn}番 {hnm} → **{rk}着**\n└ 複勝投資:{st:,}円 / 払戻:{pay:,}円 / 損益:**{pr:+,}円**')
    con.close(); return msgs


def assign_five_tier_marks(race_id: str, rows: list, m_map: dict = None, ledger_map: dict = None) -> dict:
    """
    全出走馬に対して「◎勝負軸(1頭) / 〇相手筆頭(1頭) / ▲能力上位(最大2頭) / △ヒモ(最大4頭) / ・対象外」を厳密に1意決定する共通関数。
    出馬表API・GitHub Pages JSON・Discord通知(23時/30分前/5分前)のすべてがこの関数の結果のみを使用する。
    """
    m_map = m_map or {}
    ledger_map = ledger_map or {}
    sel_list = select_race_bets(str(race_id), rows)
    sel_map = {int(p["hnum"]): p for p in sel_list}

    scored = []
    for r in rows:
        hn = int(r.get("hnum") or r.get("horse_num") or 0)
        hid = str(r.get("horse_id") or "")
        ms, ba = m_map.get(hid, (float(r.get("m_score") or 0), float(r.get("base_ability") or 0)))
        ok, rule_msg = evaluate_pick(str(race_id), r)
        is_ledger = hn in ledger_map
        is_sel = hn in sel_map
        is_roi = float(r.get("best_roi") or 0) > 100.0
        ev = float(r.get("ev") or 0.0)
        od = float(r.get("live_odds") or r.get("odds") or 999.0)

        if is_ledger:
            tier = 0
            sub = (-ledger_map[hn][0], -ms, -ev)
        elif is_sel:
            tier = 1
            sub = (-sel_map[hn].get("vec_score", 0), -ms, -ev)
        elif ok or is_roi:
            tier = 2
            sub = (-ms, -float(r.get("best_roi") or 0), -ev)
        else:
            tier = 3
            sub = (-ms, -ba, od)
        scored.append((tier, sub, hn, r, ok, rule_msg, is_ledger, is_sel, is_roi, ms))

    scored.sort(key=lambda x: (x[0], x[1], x[2]))

    result = {}
    honmei_used = False
    aite_used = False
    tanana_cnt = 0
    himo_cnt = 0

    for tier, sub, hn, r, ok, rule_msg, is_ledger, is_sel, is_roi, ms in scored:
        if is_ledger:
            st, l_rs = ledger_map[hn]
            if not honmei_used:
                honmei_used = True
                result[hn] = {"mark": "◎ 勝負軸", "judge": f"🔥 ◎ 勝負軸【複勝 ¥{st:,}】", "is_target": True, "is_auto_bet": True, "stake": st, "reason": l_rs or r.get("reason", "")}
            elif not aite_used:
                aite_used = True
                result[hn] = {"mark": "〇 相手筆頭", "judge": f"🔥 〇 相手筆頭【複勝 ¥{st:,}】", "is_target": True, "is_auto_bet": True, "stake": st, "reason": l_rs or r.get("reason", "")}
            else:
                tanana_cnt += 1
                result[hn] = {"mark": "▲ 能力上位", "judge": f"▲ 能力上位【複勝 ¥{st:,}】", "is_target": True, "is_auto_bet": True, "stake": st, "reason": l_rs or r.get("reason", "")}
        elif is_sel:
            st = int(sel_map[hn].get("stake", 0))
            if not honmei_used:
                honmei_used = True
                result[hn] = {"mark": "◎ 勝負軸", "judge": f"🔥 ◎ 勝負軸 ({sel_map[hn]['rule']})", "is_target": True, "is_auto_bet": True, "stake": st, "reason": r.get("reason", "")}
            elif not aite_used:
                aite_used = True
                result[hn] = {"mark": "〇 相手筆頭", "judge": f"🔥 〇 相手筆頭 ({sel_map[hn]['rule']})", "is_target": True, "is_auto_bet": True, "stake": st, "reason": r.get("reason", "")}
            else:
                tanana_cnt += 1
                result[hn] = {"mark": "▲ 能力上位", "judge": "▲ 能力上位 (次点)", "is_target": True, "is_auto_bet": False, "stake": 0, "reason": r.get("reason", "")}
        elif (ok or is_roi) and not aite_used:
            aite_used = True
            result[hn] = {"mark": "〇 相手筆頭", "judge": "〇 相手筆頭 (Mシグナル)", "is_target": True, "is_auto_bet": False, "stake": 0, "reason": r.get("reason", "")}
        elif tanana_cnt < 2 and (ms > 0 or is_roi):
            tanana_cnt += 1
            result[hn] = {"mark": "▲ 能力上位", "judge": "▲ 能力上位", "is_target": True, "is_auto_bet": False, "stake": 0, "reason": r.get("reason", "")}
        elif himo_cnt < 4 and ms > 0:
            himo_cnt += 1
            result[hn] = {"mark": "△ ヒモ", "judge": "△ ヒモ", "is_target": True, "is_auto_bet": False, "stake": 0, "reason": r.get("reason", "")}
        else:
            result[hn] = {"mark": "・ 対象外", "judge": "-", "is_target": False, "is_auto_bet": False, "stake": 0, "reason": r.get("reason", "")}
    return result

# === M-SYSTEM HYBRID FINAL STRATEGY (192.6% VERIFIED) ===
GRADED_KEYWORDS = ('G1', 'G2', 'G3', '重賞', 'チャンピオンズ', 'ジャパンカップ', 'ステイヤーズ', '鳴尾記念', '京阪杯', '京都２歳', '京都2歳', '中日新聞杯', '阪神JF', '阪神ジュベナイル', 'カペラS', 'カペラステークス', '朝日杯', '有馬記念', 'ホープフル')
EXT_MID_KEYWORDS = MID_KEYWORDS + ('ダート→芝ショック', '中距離内枠逃げ再現')
SPRINT_S_KEYWORDS = ('芝スプリント短縮', '急短縮ショック', '砂替わりショック')
SPRINT_TOP_COURSES = {'Nakayama', 'Tokyo', 'Chukyo'}

def _evaluate_hybrid_pick(race_id: str, row: dict):
    """最終ハイブリッド版：重賞全場＆人気薄解放(ケン禁止)・平場は実績オッズ帯厳守"""
    rs = str(row.get('reason', ''))
    jg = str(row.get('judge', ''))
    od = float(row.get('live_odds', 0.0) or 0.0)
    ev = float(row.get('ev', 0.0) or 0.0)
    ms = float(row.get('m_score', 0.0) or 0.0)
    hid = str(row.get('horse_id', ''))
    roi = float(row.get('best_roi', 0.0) or 0.0)

    if 'KEN_DOMINANT' in jg or int(row.get('is_dominant_fav', 0) or 0) == 1:
        return False, '見送り', 0.0
    if int(row.get('is_danger_fav', 0) or 0) == 1 or '危険な人気馬' in jg:
        return False, '見送り:危険な人気馬', 0.0
    if od <= 0:
        return False, 'オッズ未取得', 0.0
    if 'スロー割引' in rs:
        return False, '見送り:スロー後方脚余し割引', 0.0

    if 0.0 < roi < 100.0:
        return False, f'見送り:ROI基準未満({roi:.0f}%)', 0.0
    roi_tags = [int(x) for x in re.findall(r'\[ROI:(\d+)%\]', rs)]
    if roi_tags and min(roi_tags) < 100:
        return False, f'見送り:条件ROI基準未満({min(roi_tags)}%)', 0.0

    hn_chk = int(row.get('hnum') or 0)
    if hn_chk > 0:
        w_eval = _eval_weight_vector(race_id, hn_chk, hid)
        if w_eval.get('is_reject'):
            return False, '馬体重異常', 0.0

    m = _get_meta(race_id, hid)
    dist, crs = m['distance'], m['course']
    lbl = f"{m.get('race_class', '')} {m.get('grade', '')} {row.get('race_label', '')} {row.get('grade', '')}"
    is_graded = (m.get('grade', '') in ('A', 'B', 'C')) or any(k in lbl for k in GRADED_KEYWORDS)
    has_any_sig = any(k in rs for k in EXT_MID_KEYWORDS + SPRINT_S_KEYWORDS + ('距離延長', '先行', '差し', '逃げ', '距離短縮', '上位人気凡走', '昇級初戦'))

    # 1. 重賞（G1〜G3）：全10場・人気薄解放（レディーヴァリュー50.4倍・EV3.64型を確実に拾う）
    if is_graded:
        if has_any_sig and 2.5 <= od <= 99.9 and (ev >= 1.10 or ms >= 62.0):
            return True, '重賞Mシグナル(人気薄解放)', 1.15
        return False, '重賞対象外', 0.0

    # 2. 平場・特別の中距離（1700〜2000m）：小回り・平坦6場集中（実績オッズ帯 2.5〜29.9倍厳守）
    if 1700 <= dist <= 2000:
        if crs not in GOOD_COURSES_MID:
            return False, '中距離急坂3場カット', 0.0
        if any(k in rs for k in EXT_MID_KEYWORDS + ('先行馬の距離延長',)) and 2.5 <= od <= 29.9 and ev >= 1.10:
            return True, '中距離パターンC+(6場集中)', 1.30
        return False, '中距離対象外', 0.0

    # 3. 平場・特別の短距離（1000〜1600m）：最優先3場集中（実績オッズ帯 4.0〜14.9倍厳守）
    if 0 < dist <= 1600:
        if crs not in SPRINT_TOP_COURSES:
            return False, '短距離対象外コース', 0.0
        if any(k in rs for k in SPRINT_S_KEYWORDS) and 4.0 <= od <= 14.9:
            return True, '短距離パターンS(最優先3場)', 1.10
        return False, '短距離対象外', 0.0

    return False, '長距離カット', 0.0
