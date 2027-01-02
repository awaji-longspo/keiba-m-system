import re
import duckdb
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter

router = APIRouter()
DB_PATH = Path(__file__).resolve().parents[2] / "data" / "keiba.duckdb"

def _connect():
    return duckdb.connect(str(DB_PATH), read_only=True)

def _extract_rnum(race_id: str) -> int:
    s = str(race_id)
    return int(s[-2:]) if len(s) >= 2 and s[-2:].isdigit() else 0

def _split_horse_id(raw_hid: str):
    s = str(raw_hid or "")
    m = re.match(r"^(.*?)\s*\((\d+)\)$", s)
    if m:
        return m.group(1).strip(), m.group(2)
    return s, s

def _fmt_sec(sec: float) -> str:
    if not sec or sec <= 0:
        return "-"
    m = int(sec // 60)
    s = sec % 60
    return f"{m}:{s:04.1f}" if m > 0 else f"{s:.1f}"

# === WEIGHTED_LAP_APTITUDE_START ===
_POS_WEIGHTS = {1: 1.0, 2: 0.55, 3: 0.30, 4: 0.10, 5: 0.05}

def _calc_weighted_lap_aptitude(past_rows, fallback_scores: dict, is_low_career: bool) -> tuple[str, dict]:
    pos_w = {1: 1.0, 2: 0.55, 3: 0.30, 4: 0.10, 5: 0.05}
    weighted = {}
    win_cnt = {}
    total_cnt = 0
    for row in (past_rows or []):
        if not row:
            continue
        if len(row) >= 19:
            raw_pos, raw_lap = row[6], row[18]
        elif len(row) >= 2:
            raw_pos, raw_lap = row[0], row[1]
        else:
            continue
        try:
            pos = int(raw_pos or 0)
        except (ValueError, TypeError):
            pos = 0
        lap = str(raw_lap or "").strip()
        if not lap or lap == "不明":
            continue
        total_cnt += 1
        w = pos_w.get(pos, 0.0)
        if w > 0:
            weighted[lap] = round(weighted.get(lap, 0.0) + w, 3)
            if pos == 1:
                win_cnt[lap] = win_cnt.get(lap, 0) + 1
    scores = dict(fallback_scores or {})
    for k, v in weighted.items():
        scores[k] = round(float(scores.get(k, 0.0)) + v, 3)
    if not weighted:
        fallback_label = max(scores.items(), key=lambda x: x[1])[0] if scores else "不明"
        return fallback_label, scores
    best_lap = max(
        weighted.keys(),
        key=lambda k: (weighted[k], win_cnt.get(k, 0), k == "一貫持続")
    )
    label = f"{best_lap}(仮)" if (is_low_career or total_cnt < 5) else best_lap
    if weighted[best_lap] >= 1.8 and win_cnt.get(best_lap, 0) >= 2:
        label = f"{best_lap}◎"
    return label, scores
def _classify_lap_from_metrics(f3: float, f5: float, b5: float, b3: float, avg_3f: float, top3_c4: float, dist: int, surface: str) -> str:
    # ハロンラップ（前後半3F/5F）が実測されている場合は直接比較
    if f3 > 0 and b3 > 0:
        diff = b3 - f3
        if diff >= 0.8:
            return "\u524d\u50be\u6d88\u8017"
        elif diff <= -0.8:
            return "\u5f8c\u50be\u77ac\u767a"
        return "\u4e00\u8cab\u6301\u7d9a"

    # ハロンラップ未格納時のフォールバック判定
    base_3f = 37.5 if "Dirt" in str(surface) else 35.0
    if dist >= 2000:
        base_3f += 0.4
    elif dist <= 1400:
        base_3f -= 0.3
    if avg_3f > 0:
        if avg_3f >= base_3f + 0.7 and top3_c4 >= 4.5:
            return "\u524d\u50be\u6d88\u8017"
        elif avg_3f <= base_3f - 0.6 and top3_c4 <= 5.5:
            return "\u5f8c\u50be\u77ac\u767a"
    return "\u4e00\u8cab\u6301\u7d9a"

@router.get("/api/karte/races")
def list_karte_races():
    con = _connect()
    try:
        rows = con.execute("""
            SELECT r.race_id, SUBSTR(CAST(r.date AS VARCHAR), 1, 10) AS dt,
                   COALESCE(r.post_time, ''), COALESCE(r.course, ''),
                   COALESCE(NULLIF(TRIM(ld.race_name), ''), r.race_class, '') AS rname,
                   COALESCE(r.race_class, '') AS rcls,
                   COALESCE(r.surface, ''), COALESCE(r.distance, 0),
                   COALESCE(ld.grade, '') AS grade
            FROM races r
            LEFT JOIN race_lap_details ld ON r.race_id = ld.race_id
            WHERE CAST(r.date AS DATE) >= CURRENT_DATE - INTERVAL 35 DAY
              AND CAST(SUBSTR(r.race_id, 11, 2) AS INTEGER) BETWEEN 9 AND 12
            ORDER BY r.date DESC, r.race_id DESC
        """).fetchall()
    finally:
        con.close()

    # JRA公式グレード(A=G1, B=G2, C=G3) または 重賞固有名のみ許可（平場・条件戦・OP特別は除外）
    graded_titles = (
        "チャンピオンズカップ", "チャンピオンズＣ", "ステイヤーズ", "鳴尾記念", "チャレンジカップ",
        "中日新聞杯", "阪神ジュベナイルフィリーズ", "カペラステークス", "カペラＳ",
        "朝日杯フューチュリティ", "ターコイズステークス", "ターコイズＳ", "有馬記念", "ホープフルステークス",
        "阪神カップ", "阪神Ｃ", "マイルチャンピオンシップ", "マイルＣＳ", "ジャパンカップ",
        "京阪杯", "京都２歳ステークス", "京都2歳S", "エリザベス女王杯", "天皇賞", "菊花賞", "秋華賞",
        "スプリンターズ", "アルゼンチン共和国杯", "みやこステークス", "武蔵野ステークス", "デイリー杯", "ファンタジー",
        "京王杯", "福島記念", "東京スポーツ杯", "東スポ杯", "中山金杯", "京都金杯", "シンザン記念", "フェアリー", "日経新春杯", "京成杯", "アメリカジョッキー", "プロキオン", "シルクロード", "根岸ステークス", "根岸Ｓ", "東京新聞杯", "きさらぎ賞", "G1", "G2", "G3", "GI", "GII", "GIII", "Ｇ１", "Ｇ２", "Ｇ３"
    )
    non_graded_suffix = ("特別", "賞", "ステークス", "Ｓ", "ハンデ", "Ｈ", "オープン", "OP")

    graded = []
    for r in rows:
        rid, dt, ptime, crs, rname, rcls, surf, dist, grd = r
        disp_name = str(rname or rcls or "")
        is_g123 = str(grd).strip() in ("A", "B", "C")
        if not is_g123:
            # グレード未登録の未来重賞用判定
            if any(t in disp_name for t in ("チャンピオンズ", "ステイヤーズ", "鳴尾記念", "中日新聞杯", "ジュベナイル", "カペラ", "朝日杯", "ターコイズ", "有馬記念", "ホープフル", "阪神カップ", "マイルチャンピオン", "ジャパンカップ", "京阪杯", "京都２歳", "京都2歳", "エリザベス", "天皇賞", "菊花賞", "秋華賞", "スプリンターズ", "アルゼンチン", "みやこ", "武蔵野", "デイリー杯", "ファンタジー", "京王杯", "福島記念", "東京スポーツ杯", "中山金杯", "京都金杯", "シンザン記念", "フェアリー", "日経新春杯", "京成杯", "アメリカジョッキー", "プロキオン", "シルクロード", "根岸ステークス", "根岸Ｓ", "東京新聞杯", "きさらぎ賞", "G1", "G2", "G3", "GI", "GII", "GIII")):
                is_g123 = True
        if not is_g123:
            continue

        graded.append({
            "race_id": str(rid),
            "date": str(dt),
            "post_time": str(ptime or ""),
            "course": str(crs or ""),
            "race_num": _extract_rnum(str(rid)),
            "name": disp_name,
            "class": disp_name,
            "surface": str(surf or ""),
            "distance": int(dist or 0),
        })

    graded.sort(key=lambda x: (0 if x["date"] >= "2026-12-10" else 1, -int(x["race_id"])))
    return graded

def _fix_sex_age_from_id(sex_age: str, race_id: str, horse_id_10: str) -> str:
    sa = str(sex_age or "").strip()
    rid = str(race_id or "").strip()
    h10 = str(horse_id_10 or "").strip()
    if len(rid) >= 4 and len(h10) >= 4 and rid[:4].isdigit() and h10[:4].isdigit():
        age = int(rid[:4]) - int(h10[:4])
        if 2 <= age <= 15:
            sex_prefix = re.sub(r"[0-9]+$", "", sa) or "牡"
            return f"{sex_prefix}{age}"
    return sa or "-"

def _core_race_name(name: str) -> str:
    # _NORM_MAP_APPLIED
    s = str(name or "").strip()
    for a, b in (("\u30b9\u30dd\u30cb\u30c1\u8cde", "\u30b9\u30dd\u30fc\u30c4\u30cb\u30c3\u30dd\u30f3\u8cde"),):
        s = s.replace(a, b)
    for pre in (
        "\u65e5\u520a\u30b9\u30dd\u30fc\u30c4\u8cde",
        "\u30b9\u30dd\u30fc\u30c4\u30cb\u30c3\u30dd\u30f3\u8cde",
        "\u30b5\u30f3\u30b1\u30a4\u30b9\u30dd\u30fc\u30c4\u676f",
        "\u30d5\u30b8\u30c6\u30ec\u30d3\u8cde",
        "\u8fb2\u6797\u6c34\u7523\u7701\u8cde\u5178",
    ):
        if s.startswith(pre):
            s = s[len(pre):]
            break
    return s.replace(" ", "").replace("\u3000", "")
def _build_past_10_history(con, curr_race_id: str, curr_course: str, curr_name: str, curr_surface: str, curr_dist: int):
    core_name = _core_race_name(curr_name)
    # race_lap_details (68,386件・1987〜2026年全重賞格納) を主軸に検索する
    all_hist = con.execute("""
        SELECT ld.race_id,
               SUBSTR(ld.race_id, 1, 4) || '-' || SUBSTR(ld.race_id, 5, 2) || '-' || SUBSTR(ld.race_id, 7, 2) AS dt,
               COALESCE(r.course, CASE SUBSTR(ld.race_id, 9, 2)
                   WHEN '01' THEN 'Sapporo' WHEN '02' THEN 'Hakodate' WHEN '03' THEN 'Fukushima'
                   WHEN '04' THEN 'Niigata' WHEN '05' THEN 'Tokyo' WHEN '06' THEN 'Nakayama'
                   WHEN '07' THEN 'Chukyo' WHEN '08' THEN 'Kyoto' WHEN '09' THEN 'Hanshin'
                   WHEN '10' THEN 'Kokura' ELSE '' END) AS crs,
               COALESCE(NULLIF(TRIM(ld.race_name), ''), r.race_class, '') AS rname,
               COALESCE(r.race_class, '') AS rcls,
               COALESCE(ld.baba, '良'), COALESCE(ld.front_3f, 0.0), COALESCE(ld.front_5f, 0.0),
               COALESCE(ld.back_5f, 0.0), COALESCE(ld.back_3f, 0.0),
               COALESCE(ld.grade, '')
        FROM race_lap_details ld
        LEFT JOIN races r ON ld.race_id = r.race_id
        WHERE ld.race_id < ?
          -- removed month filter for Jan/year-round graded races (Kimpai etc.)
          AND COALESCE(ld.grade, '') IN ('A', 'B', 'C', '')
        ORDER BY ld.race_id DESC
    """, [curr_race_id]).fetchall()

    hist_races = []
    if core_name:
        for row in all_hist:
            c1 = _core_race_name(row[3])
            c2 = _core_race_name(row[4])
            if core_name == c1 or core_name == c2 or (len(core_name) >= 4 and (core_name in c1 or core_name in c2)):
                disp_name = row[3] if row[3] else row[4]
                hist_races.append((row[0], row[1], row[2], disp_name, row[5], row[6], row[7], row[8], row[9]))
                if len(hist_races) >= 10:
                    break

    history_items = []
    lap_counts = {"前傾消耗": 0, "一貫持続": 0, "後傾瞬発": 0}
    pop1_top3 = 0
    front_winners = 0

    for hr in hist_races:
        hr_id, hr_dt, hr_crs, hr_cls, hr_baba, f3, f5, b5, b3 = hr
        runners = con.execute("""
            SELECT f.finish_pos, f.horse_name, f.sex_age, f.jockey, f.odds, f.popularity, f.horse_id_10,
                   f.c1, f.c2, f.c3, f.c4, f.finish_time, COALESCE(f.last_3f, 0.0),
                   COALESCE(p.sire, '未登録'), COALESCE(p.sire_line, '-'),
                   COALESCE(p.bms, '未登録'), COALESCE(p.bms_line, '-')
            FROM horse_full_results f
            LEFT JOIN horse_pedigree p ON f.horse_id_10 = p.horse_id_10
            WHERE f.race_id = ? AND f.finish_pos > 0 AND (f.finish_pos <= 3 OR f.popularity = 1)
            ORDER BY f.finish_pos ASC
        """, [hr_id]).fetchall()

        if not runners:
            continue

        win_time_sec = float(runners[0][11] or 0.0)
        win_c4 = int(runners[0][9] or 9)
        if win_c4 <= 4:
            front_winners += 1

        lap_cat = _classify_lap_from_metrics(float(f3), float(f5), float(b5), float(b3), 0.0, float(win_c4), curr_dist, curr_surface)
        lap_counts[lap_cat] = lap_counts.get(lap_cat, 0) + 1

        top3_list = []
        pop1_obj = None
        for rn in runners:
            pos, hnm, sa, jky, od, pp, h10_id, c1, c2, c3, c4, ft, l3f, sire, sline, bms, bline = rn
            sa = _fix_sex_age_from_id(sa, hr_id, h10_id)
            pass_str = "-".join(str(x) for x in (c1, c2, c3, c4) if int(x or 0) > 0) or "-"
            entry_obj = {
                "finish_pos": int(pos),
                "horse_name": hnm,
                "sex_age": sa or "-",
                "jockey": jky or "-",
                "odds": float(od or 0.0),
                "popularity": int(pp or 0),
                "pass_order": pass_str,
                "last_3f": round(float(l3f or 0.0), 1),
                "sire_info": (f"{sire} ({sline})" if sline and sline != "-" else sire) if sire and sire != "未登録" else "血統未取得",
                "bms_info": (f"{bms} ({bline})" if bline and bline != "-" else bms) if bms and bms != "未登録" else "-",
            }
            if int(pos) <= 3:
                top3_list.append(entry_obj)
            if int(pp or 0) == 1:
                pop1_obj = entry_obj
                if int(pos) <= 3:
                    pop1_top3 += 1

        pay = con.execute("""
            SELECT win_pay, place_pay, quinella_pay, exacta_pay, trio_pay, trifecta_pay
            FROM race_payouts WHERE race_id = ?
        """, [hr_id]).fetchone()

        history_items.append({
            "race_id": hr_id,
            "date": hr_dt,
            "course": hr_crs,
            "race_name": hr_cls,
            "baba": hr_baba,
            "finish_time": _fmt_sec(win_time_sec),
            "front_3f": round(float(f3), 1) if f3 > 0 else None,
            "front_5f": round(float(f5), 1) if f5 > 0 else None,
            "back_5f": round(float(b5), 1) if b5 > 0 else None,
            "back_3f": round(float(b3), 1) if b3 > 0 else None,
            "lap_type": lap_cat,
            "top3": top3_list,
            "pop1": pop1_obj,
            "payouts": {
                "win": pay[0] if pay else "未取得",
                "place": pay[1] if pay else "-",
                "quinella": pay[2] if pay else "-",
                "exacta": pay[3] if pay else "-",
                "trio": pay[4] if pay else "-",
                "trifecta": pay[5] if pay else "-",
            }
        })

    n_hist = len(history_items)
    if n_hist > 0:
        dom_lap = max(lap_counts.items(), key=lambda x: x[1])[0]
        pop1_rate = round((pop1_top3 / n_hist) * 100)
        front_rate = round((front_winners / n_hist) * 100)
        summary_text = (
            f"【{core_name}の過去{n_hist}回集計】ラップ傾向は「{dom_lap}」が主体。"
            f"4角4番手以内の勝ち馬率は{front_rate}%、1番人気の複勝率は{pop1_rate}%。"
            f"{'先行・好位勢の押し切りが優位。' if front_rate >= 60 else '差し・中団勢の台頭も十分ある展開。'}"
        )
    else:
        summary_text = f"【{core_name}】過去開催データ蓄積中（JRA-VAN過去重賞データ取込で自動表示）"

    return {
        "summary": summary_text,
        "count": n_hist,
        "items": history_items,
    }

@router.get("/api/karte/{race_id}")
def get_race_karte(race_id: str):
    con = _connect()
    try:
        r_row = con.execute("""
            SELECT race_id, SUBSTR(CAST(date AS VARCHAR), 1, 10) AS dt,
                   COALESCE(post_time, ''), COALESCE(course, ''),
                   COALESCE(race_class, ''), COALESCE(surface, ''), COALESCE(distance, 0)
            FROM races WHERE race_id = ?
        """, [str(race_id)]).fetchone()
        if not r_row:
            return {"error": "Race not found"}

        r_date = str(r_row[1])
        curr_course = str(r_row[3] or "")
        curr_name = str(r_row[4] or "")
        curr_surface = str(r_row[5] or "")
        curr_dist = int(r_row[6] or 0)

        from features.race_context_analyzer import estimate_race_pace
        from features.weight_context_evaluator import WeightContextEvaluator
        pace_info = estimate_race_pace(con, str(race_id))
        con.close()

        weight_map = {}
        try:
            w_df = WeightContextEvaluator(str(DB_PATH)).evaluate(str(race_id))
            if w_df is not None and not w_df.empty:
                for _, row in w_df.iterrows():
                    weight_map[str(row.get("horse_id", ""))] = row.to_dict()
        except Exception:
            weight_map = {}

        con = _connect()

        # ヘッダー用：過去10回傾向分析構築
        past_10_trend = _build_past_10_history(con, str(race_id), curr_course, curr_name, curr_surface, curr_dist)

        # 同条件ベンチマーク時計
        bench = con.execute("""
            SELECT AVG(f.finish_time), AVG(f.last_3f)
            FROM horse_full_results f
            JOIN races r ON f.race_id = r.race_id
            WHERE r.course = ? AND r.surface = ? AND r.distance = ?
              AND f.finish_pos = 1 AND f.finish_time > 0
        """, [curr_course, curr_surface, curr_dist]).fetchone()
        avg_win_sec = float(bench[0]) if bench and bench[0] else 0.0
        avg_win_3f = float(bench[1]) if bench and bench[1] else 0.0

        entries = con.execute("""
            SELECT e.horse_num, COALESCE(e.bracket_num, 0), e.horse_id,
                   COALESCE(e.jockey_id, ''),
                   COALESCE(lw.weight, e.weight, 0) AS wt,
                   COALESCE(lw.weight_diff, 0) AS wdiff,
                   COALESCE(lo.win_odds, pr.live_odds, 0.0) AS odds,
                   COALESCE(lo.popularity, 99) AS pop,
                   COALESCE(p.score_c, 0.5), COALESCE(p.score_s, 0.5),
                   COALESCE(p.score_l, 0.5), COALESCE(p.score_m, 0.5),
                   COALESCE(mf.crowding_prob, 0.4),
                   COALESCE(mf.s_type_suffocation_risk, 0.3),
                   COALESCE(mf.s_type_liberation_upside, 0.3),
                   COALESCE(mf.is_rebound_risk, 0),
                   COALESCE(mf.unlucky_loss_score, 0.0),
                   COALESCE(mf.career_runs, 0),
                   COALESCE(pr.m_score, 0.0),
                   COALESCE(pr.reason, ''),
                   COALESCE(pr.judge, '')
            FROM race_entries e
            LEFT JOIN live_weights lw ON e.race_id = lw.race_id AND e.horse_num = lw.horse_num
            LEFT JOIN live_odds lo ON e.race_id = lo.race_id AND e.horse_num = lo.horse_num
            LEFT JOIN predictions pr ON e.race_id = pr.race_id AND e.horse_id = pr.horse_id
            LEFT JOIN m_personality_scores p ON e.horse_id = p.horse_id
            LEFT JOIN m_features mf ON e.race_id = mf.race_id AND e.horse_id = mf.horse_id
            WHERE e.race_id = ?
            ORDER BY e.horse_num ASC
        """, [str(race_id)]).fetchall()

        pace_lbl = pace_info.get("pace_label", "")
        if "\u30cf\u30a4" in pace_lbl or "\u524d\u50be" in pace_lbl:
            expected_lap_type = "\u524d\u50be\u6d88\u8017"
            bias_note = "\u524d\u534a\u304c\u6d41\u308c\u3066\u4e0a\u304c\u308a\u304c\u639b\u304b\u308b\u30bf\u30d5\u6226\u3002\u6301\u7d9a\u529b\u3068\u5dee\u3057\u8fbc\u307f\u306e\u53f0\u982d\u306b\u6ce8\u610f\u3002"
        elif "\u30b9\u30ed\u30fc" in pace_lbl or "\u5f8c\u50be" in pace_lbl:
            expected_lap_type = "\u5f8c\u50be\u77ac\u767a"
            bias_note = "\u524d\u534a\u30b9\u30ed\u30fc\u3067\u524d\u6b8b\u308a\u30fb\u76f4\u7dda\u306e\u77ac\u767a\u529b\u52dd\u8ca0\u3002\u30b9\u30e0\u30fc\u30ba\u306b\u904b\u3079\u308b\u597d\u4f4d\u99ac\u304c\u6709\u5229\u3002"
        else:
            expected_lap_type = "\u4e00\u8cab\u6301\u7d9a"
            bias_note = "\u4e2d\u76e4\u304c\u7de9\u307e\u305a\u4e00\u5b9a\u30da\u30fc\u30b9\u3067\u6d41\u308c\u308b\u6301\u7d9a\u529b\u6226\u3002\u57fa\u790e\u30b9\u30d4\u30fc\u30c9\u3068\u6301\u7d9a\u30e9\u30c3\u30d7\u9069\u6027\u304c\u9375\u3002"

        _meta_lookup = {}
        try:
            for _h10, _sa, _jk, _tr in con.execute(
                "SELECT horse_id_10, COALESCE(sex_age,''), COALESCE(jockey_name,''), COALESCE(trainer_name,'') FROM horse_entry_meta WHERE race_id = ?",
                [str(race_id)]
            ).fetchall():
                _meta_lookup[str(_h10)] = (_sa, _jk, _tr)
        except Exception:
            pass
        formation = {"nige": [], "senko": [], "sashi": [], "oikomi": []}
        horses_karte = []
        danger_horses = []

        for e in entries:
            (hnum, bnum, raw_hid, jockey_id, wt, wdiff, odds, pop,
             sc, ss, sl, sm, crowd_p, suff_risk, lib_up, reb_risk, unlucky_sc, c_runs, pred_ms, pred_rs, pred_jg) = e

            hname, clean_id = _split_horse_id(raw_hid)
            wt_ctx = weight_map.get(str(raw_hid), {})

            # 10桁IDで過去全走を取得（horse_full_results優先＋race_results補完）
            past = con.execute("""
                SELECT f.race_id,
                       COALESCE(
                           SUBSTR(CAST(r.date AS VARCHAR), 1, 10),
                           SUBSTR(f.race_id, 1, 4) || '-' || SUBSTR(f.race_id, 5, 2) || '-' || SUBSTR(f.race_id, 7, 2)
                       ) AS dt,
                       COALESCE(
                           NULLIF(r.course, ''),
                           CASE SUBSTR(f.race_id, 9, 2)
                               WHEN '01' THEN 'Sapporo' WHEN '02' THEN 'Hakodate' WHEN '03' THEN 'Fukushima'
                               WHEN '04' THEN 'Niigata' WHEN '05' THEN 'Tokyo' WHEN '06' THEN 'Nakayama'
                               WHEN '07' THEN 'Chukyo' WHEN '08' THEN 'Kyoto' WHEN '09' THEN 'Hanshin'
                               WHEN '10' THEN 'Kokura' ELSE ''
                           END
                       ),
                       COALESCE(NULLIF(ld.race_name, ''), NULLIF(r.race_class, ''), ''),
                       COALESCE(r.surface, ''), COALESCE(r.distance, 0),
                       f.finish_pos, COALESCE(f.finish_time, 0.0),
                       COALESCE(f.c1, 0), COALESCE(f.c2, 0), COALESCE(f.c3, 0), COALESCE(f.c4, 0),
                       COALESCE(f.last_3f, 0.0), COALESCE(f.popularity, 99),
                       CASE
                           WHEN COALESCE(ld.is_2win_plus, 0) = 1 THEN 1
                           WHEN COALESCE(ld.grade, '') IN ('A','B','C','D','L','E') THEN 1
                           WHEN COALESCE(ld.jyoken, '') IN ('999','900','800') THEN 1
                           WHEN COALESCE(r.race_class, '') NOT LIKE '%新馬%'
                            AND COALESCE(r.race_class, '') NOT LIKE '%未勝利%'
                            AND COALESCE(r.race_class, '') NOT LIKE '%1勝%'
                            AND COALESCE(r.race_class, '') NOT LIKE '%500万%'
                            AND NOT regexp_matches(COALESCE(r.race_class, ''), ' [0-9]+R$') THEN 1
                           ELSE 0
                       END AS is_2w_eff,
                       COALESCE(ld.front_3f, 0.0), COALESCE(ld.back_3f, 0.0),
                       COALESCE(ld.baba, '\u826f'),
                       COALESCE(r.lap_type, '') AS r_lap_type
                FROM horse_full_results f
                LEFT JOIN races r ON f.race_id = r.race_id
                LEFT JOIN race_lap_details ld ON f.race_id = ld.race_id
                WHERE f.horse_id_10 = ?
                  AND COALESCE(
                      SUBSTR(CAST(r.date AS VARCHAR), 1, 10),
                      SUBSTR(f.race_id, 1, 4) || '-' || SUBSTR(f.race_id, 5, 2) || '-' || SUBSTR(f.race_id, 7, 2)
                  ) < ?
                  AND f.finish_pos > 0
                  AND CAST(SUBSTR(f.race_id, 11, 2) AS INTEGER) BETWEEN 1 AND 12
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY COALESCE(
                        SUBSTR(CAST(r.date AS VARCHAR), 1, 10),
                        SUBSTR(f.race_id, 1, 4) || '-' || SUBSTR(f.race_id, 5, 2) || '-' || SUBSTR(f.race_id, 7, 2)
                    )
                    ORDER BY CASE WHEN COALESCE(r.race_class, '') NOT LIKE '% 2R' THEN 0 ELSE 1 END, f.race_id ASC
                ) = 1
                ORDER BY dt DESC, f.race_id DESC
                LIMIT 15
            """, [clean_id, r_date]).fetchall()

            actual_runs = max(int(c_runs or 0), len(past))
            is_low_career = actual_runs < 5

            # 厳格版ラップ適性判定:
            # 1) 2勝クラス以上限定（新馬・未勝利・1勝クラスは除外）
            # 2) 4着以下は好走に使わない（1〜3着のみ）
            # 3) 5番人気以下で1〜2着は「ラップがドンピシャで向いた」と強い加点
            # 4) 1〜2番人気で3着以下は「ラップが合っていない可能性」として警告
            good_lap_scores = {}
            mismatch_notes = []
            past_list = []

            for idx_p, p in enumerate(past):
                (p_rid, p_dt, p_crs, p_cls, p_surf, p_dist, p_pos, p_ft,
                 p_c1, p_c2, p_c3, p_c4, p_3f, p_pop, is_2w, pf3, pb3, pbaba, p_rlap) = p

                lap_cat = _classify_lap_from_metrics(
                    float(pf3), 0.0, 0.0, float(pb3), float(p_3f), float(p_c4 or 5), int(p_dist or 0), p_surf
                )

                # 2勝クラス以上のレースのみでラップ適性を評価
                if int(is_2w or 0) == 1:
                    pos_i = int(p_pos or 99)
                    pop_i = int(p_pop or 99)
                    if pos_i <= 3:
                        # 5番人気以下で1〜2着ならラップ適性が高い（重み2.0）、通常1〜3着は重み1.0
                        w = 2.0 if (pop_i >= 5 and pos_i <= 2) else 1.0
                        good_lap_scores[lap_cat] = good_lap_scores.get(lap_cat, 0.0) + w
                    elif pop_i <= 2 and pos_i >= 3:
                        # 1〜2番人気で3着以下 -> そのラップ質が合っていない可能性を示唆
                        mismatch_notes.append(f"{p_cls}({pop_i}\u4eba{pos_i}\u7740):\u300c{lap_cat}\u300d\u4e0d\u9069\u53ef\u80fd\u6027")

                if idx_p < 5:
                    pass_s = "-".join(str(x) for x in (p_c1, p_c2, p_c3, p_c4) if int(x or 0) > 0) or "-"
                    past_list.append({
                        "date": str(p_dt),
                        "course": str(p_crs),
                        "race_name": str(p_cls),
                        "surface": str(p_surf),
                        "distance": int(p_dist or 0),
                        "baba": str(pbaba),
                        "finish_pos": int(p_pos or 0),
                        "pass_order": pass_s,
                        "last_3f": float(p_3f or 0.0),
                        "popularity": int(p_pop or 0),
                        "lap_type": lap_cat,
                        "is_2win_plus": int(is_2w or 0),
                    })

            if not good_lap_scores and past:
                for _lim_pos in (3, 5):
                    for p in past:
                        if int(p[6] or 99) <= _lim_pos:
                            lc_fb = _classify_lap_from_metrics(float(p[15]), 0.0, 0.0, float(p[16]), float(p[12]), float(p[11] or 5), int(p[5] or 0), p[4])
                            good_lap_scores[lc_fb] = good_lap_scores.get(lc_fb, 0.0) + 1.0
                    if good_lap_scores:
                        is_low_career = True
                        break

            _src_rows = past if 'past' in locals() and past else (past_rows if 'past_rows' in locals() else (past_runs if 'past_runs' in locals() else []))
            _past_for_lap = [
                (
                    r.get('finish_pos') if isinstance(r, dict) else (r[1] if isinstance(r, (list, tuple)) and len(r) > 1 else 0),
                    (r.get('r_lap_type') or r.get('lap_type') or r.get('lap_quality')) if isinstance(r, dict) else (r[-1] if isinstance(r, (list, tuple)) and len(r) > 0 else '')
                )
                for r in _src_rows
            ]
            lap_aptitude, good_lap_scores = _calc_weighted_lap_aptitude(_past_for_lap, good_lap_scores, is_low_career)

            if is_low_career and lap_aptitude != "\u4e0d\u660e":
                lap_aptitude = f"{lap_aptitude}(\u4eee)"

            # 脚質・馬群ストレス診断
            style_label, style_key = "\u5dee\u3057", "sashi"
            dist_tag = "\u540c\u8ddd\u96e2"
            rote_tag = "\u9806\u8abf"
            stress_notes = []
            m_score = 52.0

            if past:
                p0 = past[0]
                p0_dist = int(p0[5] or 0)
                dist_change = curr_dist - p0_dist if p0_dist > 0 else 0
                if dist_change <= -100:
                    dist_tag = f"\u77ed\u7e2e({dist_change}m)"
                elif dist_change >= 100:
                    dist_tag = f"\u5ef6\u9577(+{dist_change}m)"

                try:
                    d_curr = datetime.strptime(r_date[:10], "%Y-%m-%d")
                    d_prev = datetime.strptime(str(p0[1])[:10], "%Y-%m-%d")
                    iv = (d_curr - d_prev).days
                    if iv >= 70:
                        rote_tag = f"\u4f11\u307f\u660e\u3051(\u4e2d{iv // 7}\u9031)"
                        m_score -= 5
                    elif iv <= 14:
                        rote_tag = f"\u9023\u95d8\u30fb\u4e2d1\u9031({iv}\u65e5)"
                    else:
                        rote_tag = f"\u4e2d{max(1, iv // 7)}\u9031"
                except Exception:
                    pass

                c_positions = [int(p[8] or p[10] or p[11] or 8) for p in past[:3]]
                avg_c = sum(c_positions) / len(c_positions)
                if avg_c <= 2.3:
                    style_label, style_key = "\u9003\u3052", "nige"
                elif avg_c <= 5.0:
                    style_label, style_key = "\u5148\u884c", "senko"
                elif avg_c <= 9.8:
                    style_label, style_key = "\u5dee\u3057", "sashi"
                else:
                    style_label, style_key = "\u8ffd\u8fbc", "oikomi"

            _bnum = int(bnum or 0)
            _suff = float(suff_risk or 0.0)
            _lib = float(lib_up or 0.0)
            if _bnum == 0:
                if _suff >= 0.35 and style_key in ("sashi", "oikomi"):
                    pack_tag = "\u5185\u67a0\u63c9\u307e\u308c\u6ce8\u610f(\u4eee)"
                elif _lib >= 0.35 and style_key in ("senko", "sashi"):
                    pack_tag = "\u5916\u76ee\u30b9\u30e0\u30fc\u30ba\u6b53\u8fce(\u4eee)"
                else:
                    pack_tag = "\u67a0\u9806\u30d5\u30e9\u30c3\u30c8"
            elif _bnum <= 3 and style_key in ("sashi", "oikomi") and _suff >= 0.35:
                pack_tag = "\u5185\u67a0\u63c9\u307e\u308c\u8b66\u6212"
                m_score -= 8
                stress_notes.append("\u5185\u67a0\u3067\u99ac\u7fa4\u306b\u5305\u307e\u308c\u308b\u30b9\u30c8\u30ec\u30b9\u30ea\u30b9\u30af")
            elif _bnum <= 3 and style_key in ("nige", "senko"):
                pack_tag = "\u5185\u67a0\u5148\u884c\u30ed\u30b9\u5c11"
                m_score += 5
                stress_notes.append("\u5185\u67a0\u306e\u5229\u3092\u6d3b\u304b\u3057\u3066\u30ed\u30b9\u306a\u304f\u904b\u3079\u308b\u67a0\u4e26\u3073")
            elif _bnum >= 6 and style_key in ("senko", "sashi") and _lib >= 0.35:
                pack_tag = "\u5916\u76ee\u30b9\u30e0\u30fc\u30ba\u8ffd\u8d70"
                m_score += 8
                stress_notes.append("\u63c9\u307e\u308c\u305a\u5916\u76ee\u3092\u30b9\u30e0\u30fc\u30ba\u306b\u904b\u3079\u308b\u67a0\u4e26\u3073")
            elif 4 <= _bnum <= 5:
                pack_tag = "\u4e2d\u67a0\u30d0\u30e9\u30f3\u30b9"
            else:
                pack_tag = "\u99ac\u7fa4\u6a19\u6e96"

            clean_apt = lap_aptitude.replace("(\u4eee)", "").replace("\u25ce", "")
            if clean_apt == "\u4e07\u80fd":
                m_score += 10
                stress_notes.append("\u30e9\u30c3\u30d7\u8cea\u3092\u554f\u308f\u306a\u3044\u4e07\u80fd\u578b\u30ad\u30e3\u30e9(2\u52dd\u4ee5\u4e0a\u5b9f\u7e3e)")
            elif clean_apt == expected_lap_type:
                bonus = 14 if "\u25ce" in lap_aptitude else 10
                m_score += bonus
                stress_notes.append(f"\u60f3\u5b9a\u30e9\u30c3\u30d7\u300c{expected_lap_type}\u300d\u30682\u52dd\u4ee5\u4e0a\u597d\u8d70\u8cea\u304c\u5408\u81f4")
            elif clean_apt != "\u4e0d\u660e" and clean_apt != expected_lap_type:
                m_score -= 7
                stress_notes.append(f"\u904e\u53bb\u597d\u8d70\u306f\u300c{clean_apt}\u300d\u5bc4\u308a\u3067\u30e9\u30c3\u30d7\u8cea\u4e56\u96e2")

            for _idx_mn, mn in enumerate(mismatch_notes[:2]):
                if _idx_mn == 0:
                    m_score -= 4
                stress_notes.append(mn)

            # 1) 距離適性・距離適正化ショック（ヤブサメ型：不適距離で凡走後に得意距離へ短縮/延長戻り）
            same_dist_runs = [p for p in past if abs(int(p[5] or 0) - curr_dist) <= 100 and p[4] == curr_surface]
            diff_dist_runs = [p for p in past if abs(int(p[5] or 0) - curr_dist) >= 200 and p[4] == curr_surface]
            same_top3 = sum(1 for p in same_dist_runs if int(p[6] or 99) <= 3)
            if len(same_dist_runs) >= 2:
                same_rate = same_top3 / len(same_dist_runs)
                if same_rate >= 0.5:
                    m_score += 10
                    stress_notes.append(f"\u540c\u8ddd\u96e2\u5de7\u8005({len(same_dist_runs)}\u6226{same_top3}\u597d\u8d70)")
                elif same_rate == 0 and len(same_dist_runs) >= 3:
                    m_score -= 7
                    stress_notes.append(f"\u540c\u8ddd\u96e2\u82e6\u624b({len(same_dist_runs)}\u6226\u597d\u8d700)")

            h10 = str(clean_id or "").strip()
            # 10桁血統登録番号から通算キャリア戦数・3歳馬鮮度を正確に算出（2016-2026重賞バックテスト準拠）
            _race_yr = int(str(race_id)[:4]) if len(str(race_id)) >= 4 and str(race_id)[:4].isdigit() else 2026
            _curr_age = (_race_yr - int(h10[:4])) if (len(h10) == 10 and h10[:4].isdigit()) else 0
            _total_career = actual_runs
            if len(h10) == 10 and h10.isdigit():
                _cnt_row = con.execute(
                    "SELECT COUNT(*) FROM horse_full_results WHERE horse_id_10 = ? AND race_id < ? AND finish_pos > 0 AND CAST(SUBSTR(race_id, 11, 2) AS INTEGER) BETWEEN 1 AND 12",
                    [h10, str(race_id)]
                ).fetchone()
                if _cnt_row and int(_cnt_row[0] or 0) > 0:
                    _total_career = int(_cnt_row[0])
                    actual_runs = _total_career
            if _curr_age == 3 and _total_career > 0:
                _max_age_row = con.execute(
                    "SELECT MAX(? - TRY_CAST(SUBSTR(REGEXP_EXTRACT(horse_id, '\\((\\d{10})\\)', 1), 1, 4) AS INTEGER)) FROM race_entries WHERE race_id = ?",
                    [_race_yr, str(race_id)]
                ).fetchone()
                _is_mixed_old = (_max_age_row and int(_max_age_row[0] or 4) >= 4)
                if _is_mixed_old:
                    if _total_career <= 5:
                        m_score += 12
                        stress_notes.append(f"3歳超フレッシュ(通算{_total_career}戦)・古馬撃破期待値特大")
                    elif _total_career <= 8:
                        m_score += 4
                        stress_notes.append(f"3歳鮮度・斤量アドバンテージ(通算{_total_career}戦)")
                    else:
                        m_score -= 5
                        stress_notes.append(f"3歳キャリア過多(通算{_total_career}戦)・消耗懸念")
                else:
                    if _total_career <= 5:
                        m_score += 5
                        stress_notes.append(f"3歳限定・フレッシュ(通算{_total_career}戦)")
                    elif _total_career >= 9:
                        m_score -= 8
                        stress_notes.append(f"3歳キャリア過多(通算{_total_career}戦)・消耗懸念")

            if past:
                p0_d = int(past[0][5] or 0)
                p0_pos = int(past[0][6] or 99)
                p0_c4 = int(past[0][11] or past[0][10] or 0)
                is_p0_front = (1 <= p0_c4 <= 4)

                # マイル戦(1600m)専用: バックテスト実測値に基づく前走距離×前走4角ステップ評価
                if curr_dist == 1600 and p0_d > 0:
                    if p0_d >= 2000:
                        if is_p0_front:
                            m_score += 14
                            stress_notes.append(f"王道短縮({p0_d}m→{curr_dist}m)×前走先行(4角{p0_c4}番手)")
                        else:
                            m_score += 12
                            stress_notes.append(f"王道短縮({p0_d}m→{curr_dist}m)・距離短縮ショック")
                    elif p0_d == 1800:
                        if is_p0_front:
                            m_score += 10
                            stress_notes.append(f"1800m短縮×前走先行(4角{p0_c4}番手)・好走ローテ")
                        else:
                            m_score += 4
                            stress_notes.append("1800mからの距離短縮")
                    elif p0_d == 1600:
                        if is_p0_front:
                            m_score += 8
                            stress_notes.append(f"マイル同距離×前走先行(4角{p0_c4}番手)")
                    elif p0_d <= 1200:
                        m_score -= 10
                        stress_notes.append(f"マイル2F以上延長({p0_d}m→{curr_dist}m)・スタミナ裏付け不足")
                    elif p0_d <= 1400:
                        m_score -= 8
                        stress_notes.append(f"マイル距離延長({p0_d}m→{curr_dist}m)・追走ストレス警戒")
                elif same_top3 >= 1:
                    # マイル以外の距離: 不適距離凡走後の得意距離戻りショック
                    if abs(p0_d - curr_dist) >= 200 and p0_pos >= 4:
                        dir_lbl = "短縮ショック" if curr_dist < p0_d else "延長ショック"
                        m_score += 12
                        stress_notes.append(f"不適距離({p0_d}m)凡走後の得意距離{dir_lbl}")
                    elif len(past) >= 2 and abs(int(past[1][5] or 0) - curr_dist) >= 200 and int(past[1][6] or 99) >= 5 and p0_pos >= 4:
                        m_score += 9
                        stress_notes.append("距離適正化・ストレス薄れ巻き返し")

            # 2) 想定ペース × 位置取りショック（エンベッカ対策：スロー時の後方脚余し割引 & 双方向ショック）
            pos_shock_forward = False
            pos_shock_hold = False
            if past:
                p0_d = int(past[0][5] or 0)
                if style_key in ("sashi", "oikomi") and (curr_dist - p0_d <= -200 or int(bnum or 0) <= 3):
                    pos_shock_forward = True
                if style_key in ("nige", "senko") and ((curr_dist != 1600 and curr_dist - p0_d >= 200) or (int(bnum or 0) >= 6 and expected_lap_type == "\u524d\u50be\u6d88\u8017")):
                    pos_shock_hold = True

            if int(reb_risk or 0) == 1:
                m_score -= 7
                stress_notes.append("\u524d\u8d70\u6fc0\u8d70\u53cd\u52d5(S\u30b9\u30c8\u30ec\u30b9)\u8b66\u6212")

            if float(unlucky_sc or 0.0) >= 0.5:
                if expected_lap_type == "\u5f8c\u50be\u77ac\u767a" and style_key in ("sashi", "oikomi") and not pos_shock_forward:
                    # エンベッカ型：スロー想定なのに後方脚余し馬をそのまま買うと届かず再発リスク
                    m_score -= 6
                    stress_notes.append("\u30b9\u30ed\u30fc\u60f3\u5b9a\u3067\u5f8c\u65b9\u811a\u4f59\u3057\u518d\u767a\u8b66\u6212(\u5c55\u958b\u4e0d\u5411\u304d)")
                elif expected_lap_type == "\u524d\u50be\u6d88\u8017" and style_key in ("sashi", "oikomi"):
                    m_score += 12
                    stress_notes.append("\u30cf\u30a4\u30da\u30fc\u30b9\u60f3\u5b9a\u00d7\u524d\u8d70\u811a\u4f59\u3057\u306e\u5c55\u958b\u30cf\u30de\u308a\u72d9\u3044")
                else:
                    m_score += 7
                    stress_notes.append("\u524d\u8d70\u4e0d\u5229\u30fb\u5dee\u306a\u3044\u6557\u6226\u304b\u3089\u306e\u5dfb\u304d\u8fd4\u3057\u570f")

            if pos_shock_forward and expected_lap_type == "\u5f8c\u50be\u77ac\u767a":
                m_score += 8
                stress_notes.append("\u524d\u306b\u884c\u304f\u4f4d\u7f6e\u53d6\u308a\u30b7\u30e7\u30c3\u30af(\u77ed\u7e2e/\u5185\u67a0\u30dd\u30b1\u30c3\u30c8\u72d9\u3044)")
            if pos_shock_hold and expected_lap_type == "\u524d\u50be\u6d88\u8017":
                m_score += 9
                stress_notes.append("\u63a7\u3048\u3066\u5dee\u3057\u306b\u56de\u308b\u4f4d\u7f6e\u53d6\u308a\u30b7\u30e7\u30c3\u30af(\u5148\u884c\u6fc0\u5316\u56de\u907f)")

            if int(pop or 99) <= 3 and (mismatch_notes or int(reb_risk or 0) == 1 or (clean_apt not in ("\u4e07\u80fd", "\u4e0d\u660e", expected_lap_type)) or pack_tag == "\u5185\u67a0\u63c9\u307e\u308c\u8b66\u6212"):
                danger_reasons = [n for n in stress_notes if "\u8b66\u6212" in n or "\u4e56\u96e2" in n or "\u4e0d\u9069" in n or "\u30ea\u30b9\u30af" in n]
                danger_horses.append({
                    "horse_num": int(hnum or 0),
                    "horse_name": hname,
                    "popularity": int(pop or 0),
                    "reason": " / ".join(danger_reasons) if danger_reasons else "\u30e9\u30c3\u30d7\u8cea\u30fb\u67a0\u9806\u306e\u30df\u30b9\u30de\u30c3\u30c1\u61f8\u5ff5",
                })

            # 騎手直近30日リズム（参考指標）
            j_stat = con.execute("""
                SELECT COUNT(*), SUM(CASE WHEN f.finish_pos <= 3 THEN 1 ELSE 0 END), AVG(f.c1)
                FROM horse_full_results f
                JOIN races r ON f.race_id = r.race_id
                WHERE f.jockey = ? AND CAST(r.date AS DATE) >= CAST(? AS DATE) - INTERVAL 30 DAY
                  AND CAST(r.date AS DATE) < CAST(? AS DATE) AND f.finish_pos > 0
            """, [str(jockey_id), r_date, r_date]).fetchone()
            j_runs = int(j_stat[0] or 0) if j_stat else 0
            j_top3 = int(j_stat[1] or 0) if j_stat else 0
            j_rate = round((j_top3 / j_runs) * 100, 1) if j_runs > 0 else 0.0
            j_c1 = float(j_stat[2] or 6.0) if j_stat and j_stat[2] else 6.0
            j_tendency = "\u7a4d\u6975\u5148\u884c\u578b" if j_c1 <= 4.5 else ("\u6e9c\u3081\u5dee\u3057\u578b" if j_c1 >= 7.5 else "\u30d0\u30e9\u30f3\u30b9\u578b")

            traits = {"C(\u96c6\u4e2d)": float(sc), "S(\u95d8\u4e89)": float(ss), "L(\u6301\u7d9a)": float(sl), "M(\u5b89\u5b9a)": float(sm)}
            top_trait = max(traits.items(), key=lambda x: x[1])[0]
            m_score += (max(traits.values()) - 0.5) * 18.0
            m_score = max(10.0, min(98.0, round(m_score, 1)))

            # ハイブリッド最終版 (run_phase4 / predictions) の Mスコア・新3大Mルールをカルテに同期
            pred_ms = float(pred_ms or 0.0)
            pred_rs = str(pred_rs or "")
            pred_jg = str(pred_jg or "")
            # predictions に該当レース行が存在し、算出 m_score と大きく乖離しない場合のみ同期
            if pred_ms > 0 and abs(pred_ms - m_score) <= 25.0:
                m_score = round(pred_ms, 1)
            if pred_rs and not pred_rs.startswith("基礎能力:"):
                stress_notes = [
                    n for n in stress_notes
                    if "位置取りショック" not in n and "短縮ショック" not in n and "延長ショック" not in n
                ]
                for sig in reversed([s.strip() for s in pred_rs.split("/") if s.strip()]):
                    if sig not in stress_notes:
                        stress_notes.insert(0, f"【Mシグナル】{sig}")
            if "危険な人気馬" in pred_jg or "危険:" in pred_rs:
                if not any(d["horse_name"] == hname for d in danger_horses):
                    danger_horses.append({
                        "horse_num": int(hnum or 0),
                        "horse_name": hname,
                        "popularity": int(pop or 0),
                        "reason": pred_rs,
                    })
            rank = "S" if m_score >= 72 else ("A" if m_score >= 62 else ("B" if m_score >= 50 else ("C" if m_score >= 40 else "D")))
            formation[style_key].append({"horse_num": int(hnum or 0), "horse_name": hname})

            _ped_info = ("", "", "", "")
            try:
                _pr = con.execute(
                    "SELECT sire, sire_line, bms, bms_line FROM horse_pedigree WHERE horse_id_10 = ? LIMIT 1",
                    [clean_id]
                ).fetchone()
                if _pr:
                    _ped_info = (str(_pr[0] or ""), str(_pr[1] or ""), str(_pr[2] or ""), str(_pr[3] or ""))
            except Exception:
                pass
            horses_karte.append({
                "horse_num": int(hnum or 0),
                "bracket_num": int(bnum or 0),
                "horse_id": clean_id,
                "horse_name": hname,
                "sex_age": _fix_sex_age_from_id(_meta_lookup.get(clean_id, ("", "", ""))[0], str(r_row[0]), clean_id),
                "jockey": _meta_lookup.get(clean_id, ("", "", ""))[1] or str(jockey_id or ""),
                "trainer": _meta_lookup.get(clean_id, ("", "", ""))[2],
                "jockey_rhythm": f"\u76f4\u8fd1\u8907\u52dd\u7387{j_rate}% ({j_tendency})" if j_runs > 0 else "\u30c7\u30fc\u30bf\u5c11",
                "odds": float(odds or 0.0),
                "popularity": int(pop or 99),
                "weight": int(wt or 0),
                "weight_diff": int(wdiff or 0),
                "best_weight": wt_ctx.get("best_weight", 0),
                "weight_grade": wt_ctx.get("weight_grade", "B"),
                "style_label": style_label,
                "lap_aptitude": lap_aptitude,
                "pack_tag": pack_tag,
                "dist_tag": dist_tag,
                "rote_tag": rote_tag,
                "career_runs": actual_runs,
                "rank": rank,
                "m_score": m_score,
                "top_trait": top_trait,
                "traits": {
                    "c": round(float(sc) * 100),
                    "s": round(float(ss) * 100),
                    "l": round(float(sl) * 100),
                    "m": round(float(sm) * 100),
                },
                "stress_notes": stress_notes if stress_notes else ["\u6a19\u6e96\u30ed\u30fc\u30c6\u30fb\u5927\u304d\u306a\u53cd\u52d5\u306a\u3057"],
                "sire": _ped_info[0],
                "sire_line": _ped_info[1],
                "bms": _ped_info[2],
                "bms_line": _ped_info[3],
                "past_runs": past_list,
            })

        # === PERMANENT_KARTE_SCHEMA_GUARD ===
        if 'past_10_trend' not in locals() or not isinstance(past_10_trend, dict):
            past_10_trend = {'items': []}
        else:
            past_10_trend.setdefault('items', [])
        if 'danger_horses' not in locals() or not isinstance(danger_horses, list):
            danger_horses = []
        if 'horses_karte' not in locals() or not isinstance(horses_karte, list):
            horses_karte = []
        return {
            "race": {
                "race_id": str(r_row[0]),
                "date": r_date,
                "post_time": str(r_row[2] or ""),
                "course": curr_course,
                "race_num": _extract_rnum(str(r_row[0])),
                "name": curr_name,
                "surface": curr_surface,
                "distance": curr_dist,
                "pace_label": pace_info.get("pace_label", "\u2696\ufe0f \u5e73\u5747"),
                "pace_reason": pace_info.get("pace_reason", ""),
                "expected_lap_type": expected_lap_type,
                "benchmark_win_time": _fmt_sec(avg_win_sec),
                "benchmark_3f": round(avg_win_3f, 1) if avg_win_3f > 0 else 0.0,
                "bias_note": bias_note,
            },
            "past_10_trend": past_10_trend,
            "formation": formation,
            "danger_horses": danger_horses,
            "horses": horses_karte,
        }
    finally:
        con.close()


@router.post("/api/karte/export-notebooklm")
def api_export_notebooklm(payload: dict):
    from fastapi import HTTPException
    import sys
    be_dir = str(Path(__file__).resolve().parents[2])
    if be_dir not in sys.path:
        sys.path.insert(0, be_dir)
    from notebooklm_exporter import export_notebooklm_md
    rid = str(payload.get("race_id") or "").strip()
    if not rid:
        raise HTTPException(status_code=400, detail="race_id is required")
    try:
        return export_notebooklm_md(rid, payload.get("forced_override"))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
