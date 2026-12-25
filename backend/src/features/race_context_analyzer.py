import statistics
import duckdb

def _clean_hid(horse_id: str) -> str:
    s = str(horse_id or "").strip()
    return s.split("(")[-1].replace(")", "").strip() if "(" in s else s

def estimate_race_pace(con: duckdb.DuckDBPyConnection, race_id: str) -> dict:
    """
    出走全頭の過去3走の通過順位・距離ローテ・失速反動・枠順から
    1) 6段階の想定ペース
    2) 位置取りショック想定馬
       - 前走逃げられなかった逃げ馬 (MISSED_NIGE_BIG / MISSED_NIGE: スロー・平均遅め時のみ出現)
       - 先行激化の逃げ馬 (CONGESTED_NIGE: 平均速め・ハイペース時のみ表示)
       - 前に行く / 差しに回る / 逃げ大敗反動 / 前戻り脚余し
    3) ショック判定と完全連動した想定隊列バランス (nige / senko / sashi / oikomi)
    を同時に算出する。
    """
    empty_formation = {"nige": [], "senko": [], "sashi": [], "oikomi": []}
    rc = con.execute("SELECT date, distance, surface FROM races WHERE race_id = ?", [race_id]).fetchone()
    if not rc:
        return {
            "pace_label": "⚖️ 平均", "pace_code": "AVG", "pace_reason": "データ不足",
            "closer_mult": 1.0, "front_mult": 1.0, "pressure_score": 0.0,
            "formation": empty_formation, "position_shocks": []
        }
    r_date, curr_dist, curr_surf = str(rc[0] or "")[:10], int(rc[1] or 0), str(rc[2] or "")

    entries = con.execute("SELECT horse_num, horse_id FROM race_entries WHERE race_id = ? ORDER BY horse_num", [race_id]).fetchall()
    n_horses = len(entries)
    if n_horses == 0:
        return {
            "pace_label": "⚖️ 平均", "pace_code": "AVG", "pace_reason": "出走馬なし",
            "closer_mult": 1.0, "front_mult": 1.0, "pressure_score": 0.0,
            "formation": empty_formation, "position_shocks": []
        }

    total_pressure = 0.0
    ext_front_horses = []
    pure_front_horses = []
    shorten_front_horses = []
    horse_profiles = []

    for hnum, hid in entries:
        h_int = int(hnum or 0)
        h_name = str(hid or "").split(" (")[0].strip()
        waku = 1 if n_horses <= 8 else min(8, max(1, (h_int - 1) * 8 // n_horses + 1))

        past = con.execute("""
            SELECT
                COALESCE(r.distance, 0) AS dist,
                COALESCE(res.c1, 0) AS corner1_pos,
                COALESCE(res.c3, 0) AS corner3_pos,
                COALESCE(res.c4, 0) AS corner4_pos,
                res.finish_pos,
                0.0 AS time_diff,
                CASE WHEN res.last_3f IS NOT NULL AND res.last_3f > 0 THEN
                    (SELECT COUNT(*) + 1 FROM horse_full_results r3 WHERE r3.race_id = res.race_id AND r3.finish_pos > 0 AND r3.last_3f > 0 AND r3.last_3f < res.last_3f)
                ELSE 99 END AS last_3f_rank,
                (SELECT COUNT(*) FROM horse_full_results r2 WHERE r2.race_id = res.race_id AND r2.finish_pos > 0) AS fsize
            FROM horse_full_results res
            LEFT JOIN races r ON res.race_id = r.race_id
            WHERE res.horse_id_10 = ? AND res.finish_pos > 0 AND SUBSTR(res.race_id, 1, 8) < REPLACE(?, '-', '')
            ORDER BY res.race_id DESC
            LIMIT 3
        """, [_clean_hid(hid), r_date]).fetchall()

        if not past:
            horse_profiles.append({
                "horse_num": h_int, "horse_name": h_name, "waku": waku,
                "exp_ratio": 0.55, "is_nige_cand": False, "last_pos": 99,
                "last_c1": 99, "prev2_c1": 99, "prev3_c1": 99,
                "had_past_nige": False, "missed_nige_prev": False,
                "last_ratio": 0.55, "last_dist_diff": 0, "last_tdiff": 0.0,
                "last_fpos": 99, "last_3f_rank": 99, "has_past_front": False, "past_len": 0
            })
            continue

        h_pressure = 0.0
        weighted_ratio_sum = 0.0
        weight_sum = 0.0
        has_past_front = False

        last_p_dist, last_c1, last_c3, last_c4, last_fpos, last_tdiff, last_3f_rk, last_fsize = past[0]
        last_fsize = max(int(last_fsize or 14), 8)
        last_c1_int = int(last_c1 or 99)
        last_pos = int(last_c1 or last_c3 or last_c4 or 99)
        last_ratio = min(1.0, last_pos / last_fsize) if last_pos < 99 else 0.55
        last_dist_diff = curr_dist - int(last_p_dist or curr_dist)

        prev2_c1_int = int(past[1][1] or past[1][2] or 99) if len(past) >= 2 else 99
        prev3_c1_int = int(past[2][1] or past[2][2] or 99) if len(past) >= 3 else 99
        had_past_nige = (prev2_c1_int == 1 or prev3_c1_int == 1)
        missed_nige_prev = (had_past_nige and last_pos >= 3 and last_pos < 99)

        for idx, (p_dist, c1, c3, c4, fpos, tdiff, l3f_rk, fsize) in enumerate(past):
            w = 1.0 if idx == 0 else (0.5 if idx == 1 else 0.25)
            p_dist = int(p_dist or 0)
            fsize = max(int(fsize or 14), 8)
            pos = int(c1 or c3 or c4 or 99)
            pos_ratio = min(1.0, pos / fsize) if pos < 99 else 0.55
            weighted_ratio_sum += pos_ratio * w
            weight_sum += w

            if idx >= 1 and (pos <= 3 or pos_ratio <= 0.25):
                has_past_front = True

            if pos <= 3 or pos_ratio <= 0.25:
                dist_diff = curr_dist - p_dist
                if dist_diff >= 100:
                    base_p = 2.0
                    if idx == 0:
                        ext_front_horses.append(f"{h_int}番")
                elif dist_diff <= -100:
                    base_p = 0.35
                    if idx == 0:
                        shorten_front_horses.append(f"{h_int}番")
                else:
                    base_p = 1.25
                    if idx == 0:
                        pure_front_horses.append(f"{h_int}番")

                if idx == 0 and float(tdiff or 0.0) >= 1.0 and int(fpos or 99) >= 7:
                    base_p *= 0.45

                h_pressure += base_p * w

        total_pressure += (h_pressure / 1.75)

        avg_ratio = (weighted_ratio_sum / weight_sum) if weight_sum > 0 else 0.55
        exp_ratio = avg_ratio
        if last_dist_diff >= 100:
            exp_ratio -= 0.14
        elif last_dist_diff <= -100:
            exp_ratio += 0.14
        if waku <= 2:
            exp_ratio -= 0.05
        elif waku >= 7:
            exp_ratio += 0.05
        if missed_nige_prev:
            exp_ratio -= 0.16
        if float(last_tdiff or 0.0) >= 1.0 and int(last_fpos or 99) >= 7 and last_pos <= 2:
            exp_ratio += 0.18
        exp_ratio = max(0.02, min(0.98, exp_ratio))

        is_nige_cand = (
            last_pos == 1
            or (last_pos <= 2 and last_dist_diff >= 0 and waku <= 5)
            or (missed_nige_prev and last_dist_diff >= -100)
        )

        horse_profiles.append({
            "horse_num": h_int, "horse_name": h_name, "waku": waku,
            "exp_ratio": exp_ratio, "is_nige_cand": is_nige_cand,
            "last_pos": last_pos, "last_c1": last_c1_int,
            "prev2_c1": prev2_c1_int, "prev3_c1": prev3_c1_int,
            "had_past_nige": had_past_nige, "missed_nige_prev": missed_nige_prev,
            "last_ratio": last_ratio, "last_dist_diff": last_dist_diff,
            "last_tdiff": float(last_tdiff or 0.0),
            "last_fpos": int(last_fpos or 99),
            "last_3f_rank": int(last_3f_rk or 99),
            "has_past_front": has_past_front,
            "past_len": len(past)
        })

    # 1. 想定ペース確定
    norm_pressure = total_pressure * (14.0 / max(n_horses, 8))
    parts = []
    if ext_front_horses:
        parts.append(f"延長先行{len(ext_front_horses)}頭({','.join(ext_front_horses[:3])})")
    if pure_front_horses:
        parts.append(f"先行型{len(pure_front_horses)}頭({','.join(pure_front_horses[:3])})")
    if shorten_front_horses:
        parts.append(f"短縮先行{len(shorten_front_horses)}頭")
    detail_str = "・".join(parts) if parts else "明確な先行馬不在"

    if norm_pressure >= 5.2 or (len(ext_front_horses) >= 2 and norm_pressure >= 4.2):
        res = {"pace_label": "🔥 ハイペース", "pace_code": "HIGH", "pace_reason": f"{detail_str}で前傾ラップ・差し決着濃厚", "closer_mult": 1.15, "front_mult": 0.85, "pressure_score": round(norm_pressure, 2)}
    elif norm_pressure >= 3.8:
        res = {"pace_label": "⚡ 平均速め", "pace_code": "FAST_AVG", "pace_reason": f"{detail_str}で淀みなく流れる展開", "closer_mult": 1.07, "front_mult": 0.94, "pressure_score": round(norm_pressure, 2)}
    elif norm_pressure >= 2.5:
        res = {"pace_label": "⚖️ 平均", "pace_code": "AVG", "pace_reason": f"{detail_str}で標準的なペース配分", "closer_mult": 1.00, "front_mult": 1.00, "pressure_score": round(norm_pressure, 2)}
    elif norm_pressure >= 1.5:
        res = {"pace_label": "🐢 平均遅め", "pace_code": "SLOW_AVG", "pace_reason": f"{detail_str}でやや前有利の落ち着く流れ", "closer_mult": 0.92, "front_mult": 1.08, "pressure_score": round(norm_pressure, 2)}
    elif norm_pressure >= 0.7:
        res = {"pace_label": "🐌 スロー", "pace_code": "SLOW", "pace_reason": f"{detail_str}・単騎マイペースで前残り注意", "closer_mult": 0.85, "front_mult": 1.15, "pressure_score": round(norm_pressure, 2)}
    else:
        res = {"pace_label": "🧊 超スロー", "pace_code": "SUPER_SLOW", "pace_reason": f"{detail_str}・超前残り警戒（差し割引）", "closer_mult": 0.80, "front_mult": 1.20, "pressure_score": round(norm_pressure, 2)}

    pace_code = res["pace_code"]
    is_fast_pace = pace_code in ("FAST_AVG", "HIGH")
    is_slow_pace = pace_code in ("SUPER_SLOW", "SLOW", "SLOW_AVG")

    # 仮逃げ候補数（先行激化判定の基準）
    prelim_nige_cnt = sum(1 for hp in horse_profiles if hp["is_nige_cand"] and hp["exp_ratio"] <= 0.24)

    # 2. 位置取りショック想定馬 (position_shocks) を先に確定し、隊列の強制配置マップを作る
    position_shocks = []
    forced_role = {}  # horse_num -> "nige" | "senko" | "sashi" | "oikomi"

    for hp in horse_profiles:
        if hp["past_len"] == 0:
            continue
        hn = hp["horse_num"]
        hnm = hp["horse_name"]
        lpos = hp["last_pos"]
        lrat = hp["last_ratio"]
        ddiff = hp["last_dist_diff"]
        waku = hp["waku"]

        # (A) 前走逃げられなかった逃げ馬（基本加点 ＋ 単騎×スロー追加加点）
        if hp["missed_nige_prev"] and ddiff >= -100:
            past_nige_tag = "2走前逃げ" if hp["prev2_c1"] == 1 else "3走前逃げ"
            forced_role[hn] = "nige"
            is_tanuki_slow = is_slow_pace and prelim_nige_cnt <= 1
            if lpos >= 5:
                delta = 10.5 if is_tanuki_slow else (8.0 if is_slow_pace else 5.5)
                label = "単騎ハナ奪回(大巻返し)" if is_tanuki_slow else "前走逃げられず(逃げれば巻返す)"
                rsn_tail = "×単騎スローで巻き返し必至" if is_tanuki_slow else "からハナ奪回なら巻き返し"
                position_shocks.append({
                    "horse_num": hn, "horse_name": hnm,
                    "type_code": "MISSED_NIGE_BIG",
                    "type_label": label,
                    "score_delta": delta,
                    "reason": f"{past_nige_tag}→前走{lpos}番手{rsn_tail}"
                })
            else:
                delta = 7.0 if is_tanuki_slow else (4.5 if is_slow_pace else 3.0)
                label = "単騎ハナ主張(巻返し)" if is_tanuki_slow else "前走逃げられず(ハナ主張で巻返す)"
                rsn_tail = "×単騎スローで粘り込み濃厚" if is_tanuki_slow else "の反動でハナ主張なら巻き返し"
                position_shocks.append({
                    "horse_num": hn, "horse_name": hnm,
                    "type_code": "MISSED_NIGE",
                    "type_label": label,
                    "score_delta": delta,
                    "reason": f"{past_nige_tag}→前走{lpos}番手控え{rsn_tail}"
                })
            continue

        # (B) 先行激化の逃げ馬（平均速め・ハイペース時のみ表示 → 逃げに配置）
        if is_fast_pace and (lpos == 1 or hp["had_past_nige"]) and (prelim_nige_cnt >= 2 or len(ext_front_horses) >= 2):
            forced_role[hn] = "nige"
            rsn_part = f"同型{max(prelim_nige_cnt, 2)}頭競合" if prelim_nige_cnt >= 2 else f"延長先行{len(ext_front_horses)}頭と競合"
            position_shocks.append({
                "horse_num": hn, "horse_name": hnm,
                "type_code": "CONGESTED_NIGE",
                "type_label": "先行激化の逃げ馬",
                "score_delta": -5.0 if prelim_nige_cnt >= 3 else -3.0,
                "reason": f"{rsn_part}・{res['pace_label'].split()[-1]}想定で消耗リスク"
            })
            continue

        # (C) 逃げ大敗反動（控え心理ショック → 差しに配置）
        if lpos <= 2 and hp["last_tdiff"] >= 1.0 and hp["last_fpos"] >= 7:
            forced_role[hn] = "sashi"
            position_shocks.append({
                "horse_num": hn, "horse_name": hnm,
                "type_code": "FADE_HOLD", "type_label": "差しに回る(逃げ失速反動)",
                "score_delta": 0.0,
                "reason": f"前走{lpos}番手から{hp['last_tdiff']:.1f}秒差大敗→今回控える心理"
            })
            continue

        # (D) 差しに回る（先行馬の距離短縮 or 外枠控え → 差しに配置）
        if (lpos <= 3 or lrat <= 0.25) and (ddiff <= -100 or (waku >= 7 and prelim_nige_cnt >= 2)):
            forced_role[hn] = "sashi"
            rsn_part = f"距離短縮({ddiff}m)" if ddiff <= -100 else f"{waku}枠・先行激化"
            position_shocks.append({
                "horse_num": hn, "horse_name": hnm,
                "type_code": "TO_SASHI", "type_label": "差しに回る",
                "score_delta": 2.0,
                "reason": f"前走{lpos}番手先行→{rsn_part}で中団控え"
            })
            continue

        # (E) 前に行く（後方馬の距離延長 or 内枠＋先行実績/脚余し → 先行に配置）
        if lrat >= 0.55 and (ddiff >= 100 or (waku <= 3 and (hp["has_past_front"] or hp["last_3f_rank"] <= 3))):
            forced_role[hn] = "senko"
            rsn_part = f"距離延長(+{ddiff}m)" if ddiff >= 100 else f"{waku}枠・先行歴/脚余し"
            position_shocks.append({
                "horse_num": hn, "horse_name": hnm,
                "type_code": "TO_FRONT", "type_label": "前に行く",
                "score_delta": 3.5,
                "reason": f"前走後方({lpos}番手)→{rsn_part}で位置前進"
            })
            continue

        # (F) 過去先行→前走後方脚余し（前戻りショック → 先行に配置）
        if hp["has_past_front"] and lrat >= 0.50 and hp["last_3f_rank"] <= 3:
            forced_role[hn] = "senko"
            position_shocks.append({
                "horse_num": hn, "horse_name": hnm,
                "type_code": "REBOUND_FRONT", "type_label": "前に行く(前戻り脚余し)",
                "score_delta": 3.5,
                "reason": f"過去先行歴あり・前走後方3F{hp['last_3f_rank']}位脚余し"
            })

    # 2.5 同一ポジションに基準（出走頭数の1/4四捨五入）以上の位置取りショックが重複した場合は過密とみなし除外
    _n_horses = len(horse_profiles)
    _crowd_limit = max(2, int(_n_horses / 4 + 0.5))
    _role_shock_counts = {}
    for _ps in position_shocks:
        if _ps.get("score_delta", 0) > 0:
            _rl = forced_role.get(_ps["horse_num"], "")
            if _rl:
                _role_shock_counts[_rl] = _role_shock_counts.get(_rl, 0) + 1
    _crowded_roles = {_rl for _rl, _cnt in _role_shock_counts.items() if _cnt >= _crowd_limit}
    if _crowded_roles:
        position_shocks = [
            _ps for _ps in position_shocks
            if not (_ps.get("score_delta", 0) > 0 and forced_role.get(_ps["horse_num"], "") in _crowded_roles)
        ]

    # 3. 想定隊列バランス (formation) 構築：forced_role を最優先で反映し、ショック表記と隊列位置を完全一致させる
    formation = {"nige": [], "senko": [], "sashi": [], "oikomi": []}
    sorted_by_pos = sorted(horse_profiles, key=lambda x: (x["exp_ratio"], x["horse_num"]))
    for hp in sorted_by_pos:
        hn = hp["horse_num"]
        item = {"horse_num": hn, "horse_name": hp["horse_name"]}
        if hn in forced_role:
            formation[forced_role[hn]].append(item)
            continue
        er = hp["exp_ratio"]
        if (hp["is_nige_cand"] and er <= 0.24 and len(formation["nige"]) < 3) or er <= 0.13:
            formation["nige"].append(item)
        elif er <= 0.38:
            formation["senko"].append(item)
        elif er <= 0.68:
            formation["sashi"].append(item)
        else:
            formation["oikomi"].append(item)

    res["formation"] = formation
    res["position_shocks"] = position_shocks
    return res

def evaluate_horse_weight(con: duckdb.DuckDBPyConnection, race_id: str, horse_num: int, horse_id: str) -> dict:
    rc = con.execute("SELECT date FROM races WHERE race_id = ?", [race_id]).fetchone()
    r_date = str(rc[0] or "")[:10] if rc else "9999-12-31"

    curr_w, diff = 0, 0
    lw = con.execute("SELECT weight, weight_diff FROM live_weights WHERE race_id = ? AND horse_num = ?", [race_id, int(horse_num)]).fetchone()
    if lw and lw[0] and int(lw[0]) > 0:
        curr_w, diff = int(lw[0]), int(lw[1] or 0)
    else:
        pr = con.execute("SELECT cur_weight, cur_wdiff FROM predictions WHERE race_id = ? AND hnum = ?", [race_id, int(horse_num)]).fetchone()
        if pr and pr[0] and float(pr[0]) > 0:
            curr_w, diff = int(float(pr[0])), int(pr[1] or 0)

    if curr_w <= 0:
        return {"grade": "N", "mult": 1.0, "is_reject": False, "tag": "", "best_weight": 0}

    mf = con.execute("SELECT interval_days FROM m_features WHERE race_id = ? AND horse_id = ?", [race_id, horse_id]).fetchone()
    interval = int(mf[0]) if (mf and mf[0] is not None) else 21

    past_w_rows = con.execute("""
        SELECT e.weight, res.finish_pos, res.time_diff
        FROM race_entries e
        JOIN races r ON e.race_id = r.race_id
        LEFT JOIN race_results res ON e.race_id = res.race_id AND e.horse_id = res.horse_id
        WHERE e.horse_id = ? AND e.weight > 300 AND SUBSTR(CAST(r.date AS VARCHAR), 1, 10) < ?
        ORDER BY r.date DESC, e.race_id DESC
        LIMIT 12
    """, [_clean_hid(horse_id), r_date]).fetchall()

    good_weights = [int(float(w)) for w, fp, td in past_w_rows if fp is not None and (int(fp) <= 3 or (td is not None and float(td) <= 0.3))]
    all_weights = [int(float(w)) for w, _, _ in past_w_rows[:5]]

    if good_weights:
        best_w = int(round(statistics.median(good_weights)))
    elif all_weights:
        best_w = int(round(statistics.median(all_weights)))
    else:
        best_w = curr_w

    prev_w = curr_w - diff
    prev_gap = prev_w - best_w
    curr_gap = curr_w - best_w

    if interval >= 56 and diff <= -4:
        return {"grade": "D", "mult": 0.0, "is_reject": True, "tag": f"馬体警告:休み明け減({curr_w}kg/{diff:+d}, ベスト{best_w}kg)", "best_weight": best_w}
    if prev_gap <= -4 and diff <= -6:
        return {"grade": "D", "mult": 0.0, "is_reject": True, "tag": f"馬体警告:細化加速({curr_w}kg/{diff:+d}, ベスト{best_w}kg)", "best_weight": best_w}
    if diff <= -12 and curr_gap <= -6:
        return {"grade": "D", "mult": 0.0, "is_reject": True, "tag": f"馬体警告:大幅消耗減({curr_w}kg/{diff:+d}, ベスト{best_w}kg)", "best_weight": best_w}
    if diff >= 16 and curr_gap >= 12:
        return {"grade": "D", "mult": 0.0, "is_reject": True, "tag": f"馬体警告:大幅太め({curr_w}kg/{diff:+d}, ベスト{best_w}kg)", "best_weight": best_w}

    if prev_gap >= 8 and diff <= -4 and abs(curr_gap) <= 4:
        return {"grade": "S", "mult": 1.30, "is_reject": False, "tag": f"理想絞り込み:{curr_w}kg({diff:+d}→ベスト{best_w}kg圏内)", "best_weight": best_w}
    if prev_gap <= -8 and diff >= 4 and abs(curr_gap) <= 4:
        return {"grade": "S", "mult": 1.30, "is_reject": False, "tag": f"馬体回復:{curr_w}kg({diff:+d}→ベスト{best_w}kg圏内)", "best_weight": best_w}

    if interval >= 56 and 4 <= diff <= 14 and curr_gap <= 10:
        return {"grade": "B", "mult": 1.00, "is_reject": False, "tag": f"休養明け好馬体:{curr_w}kg({diff:+d}/ベスト{best_w}kg)", "best_weight": best_w}

    if abs(curr_gap) <= 4 and -8 <= diff <= 10:
        return {"grade": "A", "mult": 1.10, "is_reject": False, "tag": f"ベスト体重維持:{curr_w}kg({diff:+d}/基準{best_w}kg)", "best_weight": best_w}

    return {"grade": "C", "mult": 1.00, "is_reject": False, "tag": f"馬体重:{curr_w}kg({diff:+d}/基準{best_w}kg)", "best_weight": best_w}


_PACE_BATCH_CACHE = {"ts": 0.0, "data": {}}

def estimate_all_races_pace_fast(con: duckdb.DuckDBPyConnection, race_ids: list) -> dict:
    import time
    now = time.time()
    if now - _PACE_BATCH_CACHE["ts"] < 60 and all(rid in _PACE_BATCH_CACHE["data"] for rid in race_ids):
        return _PACE_BATCH_CACHE["data"]

    if not race_ids:
        return {}

    r_rows = con.execute("""
        SELECT race_id, SUBSTR(CAST(date AS VARCHAR), 1, 10) AS dt, COALESCE(distance, 0) AS dist
        FROM races
        WHERE CAST(date AS DATE) >= CURRENT_DATE - INTERVAL 14 DAY
    """).fetchall()
    r_info = {str(r[0]): (str(r[1]), int(r[2] or 0)) for r in r_rows}

    e_rows = con.execute("""
        SELECT e.race_id, e.horse_num, e.horse_id
        FROM race_entries e
        JOIN races r ON e.race_id = r.race_id
        WHERE CAST(r.date AS DATE) >= CURRENT_DATE - INTERVAL 14 DAY
    """).fetchall()

    by_race_entries = {}
    all_hids = set()
    for rid, hnum, hid in e_rows:
        by_race_entries.setdefault(str(rid), []).append((int(hnum or 0), str(hid)))
        all_hids.add(str(hid))

    past_rows = con.execute("""
        SELECT res.horse_id, SUBSTR(CAST(r.date AS VARCHAR), 1, 10) AS dt, r.distance,
               res.corner1_pos, res.corner3_pos, res.corner4_pos, res.finish_pos, res.time_diff
        FROM race_results res
        JOIN races r ON res.race_id = r.race_id
        WHERE res.finish_pos > 0 AND CAST(r.date AS DATE) >= CURRENT_DATE - INTERVAL 400 DAY
        ORDER BY res.horse_id, r.date DESC, res.race_id DESC
    """).fetchall()

    past_by_horse = {}
    for hid, dt, pdist, c1, c3, c4, fpos, tdiff in past_rows:
        h = str(hid)
        if h in all_hids:
            past_by_horse.setdefault(h, []).append((str(dt), int(pdist or 0), c1, c3, c4, int(fpos or 99), float(tdiff or 0.0)))

    out = {}
    for rid in race_ids:
        rid_s = str(rid)
        if rid_s not in r_info:
            continue
        r_date, curr_dist = r_info[rid_s]
        entries = by_race_entries.get(rid_s, [])
        n_horses = len(entries)
        if n_horses == 0:
            out[rid_s] = {"pace_label": "⚖️ 平均", "pace_reason": "出走馬なし"}
            continue

        total_pressure = 0.0
        ext_f, pure_f, short_f = [], [], []
        for hnum, hid in entries:
            plist = [p for p in past_by_horse.get(hid, []) if p[0] < r_date][:3]
            if not plist:
                continue
            hp = 0.0
            for idx, (_, p_dist, c1, c3, c4, fpos, tdiff) in enumerate(plist):
                w = 1.0 if idx == 0 else (0.5 if idx == 1 else 0.25)
                pos = int(c1 or c3 or c4 or 99)
                if pos <= 3:
                    dd = curr_dist - p_dist
                    if dd >= 100:
                        bp = 2.0
                        if idx == 0: ext_f.append(f"{hnum}番")
                    elif dd <= -100:
                        bp = 0.35
                        if idx == 0: short_f.append(f"{hnum}番")
                    else:
                        bp = 1.25
                        if idx == 0: pure_f.append(f"{hnum}番")
                    if idx == 0 and tdiff >= 1.0 and fpos >= 7:
                        bp *= 0.45
                    hp += bp * w
            total_pressure += (hp / 1.75)

        norm_p = total_pressure * (14.0 / max(n_horses, 8))
        parts = []
        if ext_f: parts.append(f"延長先行{len(ext_f)}頭({','.join(ext_f[:3])})")
        if pure_f: parts.append(f"先行型{len(pure_f)}頭({','.join(pure_f[:3])})")
        if short_f: parts.append(f"短縮先行{len(short_f)}頭")
        rsn = "・".join(parts) if parts else "明確な先行馬不在"

        if norm_p >= 5.2 or (len(ext_f) >= 2 and norm_p >= 4.2):
            lbl = "🔥 ハイペース"
        elif norm_p >= 3.8:
            lbl = "⚡ 平均速め"
        elif norm_p >= 2.5:
            lbl = "⚖️ 平均"
        elif norm_p >= 1.5:
            lbl = "🐢 平均遅め"
        elif norm_p >= 0.6:
            lbl = "🐌 スロー"
        else:
            lbl = "🧊 超スロー"
        out[rid_s] = {"pace_label": lbl, "pace_reason": rsn}

    _PACE_BATCH_CACHE["ts"] = now
    _PACE_BATCH_CACHE["data"].update(out)
    return _PACE_BATCH_CACHE["data"]
