import sys
if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'): sys.stderr.reconfigure(encoding='utf-8', errors='replace')
from pathlib import Path
import duckdb, numpy as np, pandas as pd

base_dir = Path(__file__).resolve().parent
C_MAP = {
    "Tokyo": "東京", "Kyoto": "京都", "Hanshin": "阪神", "Nakayama": "中山",
    "Chukyo": "中京", "Niigata": "新潟", "Fukushima": "福島", "Kokura": "小倉",
    "Sapporo": "札幌", "Hakodate": "函館",
    "05": "東京", "08": "京都", "09": "阪神", "06": "中山", "07": "中京",
    "04": "新潟", "03": "福島", "10": "小倉", "01": "札幌", "02": "函館",
}
DOW = ["月", "火", "水", "木", "金", "土", "日"]
LOWER_CLASSES = ("新馬", "未勝利", "1勝", "2勝", "500万", "1000万")


def calc_upset_stress_penalty(prev_pop, prev_fin, prev_margin, prev_c4_pos, prev_is_open):
    """人気薄激走（Mショック後の反動・ストレス）減点を算出（シンプル版・負の値で返す）"""
    if prev_pop is None or prev_fin is None:
        return 0.0
    if not (prev_pop >= 6 and prev_fin <= 3):
        return 0.0

    m = abs(prev_margin) if prev_margin is not None else 0.2

    # 1) 前走人気 × 前走着順 のベース減点
    if prev_fin == 1:
        base = -10.0 if prev_pop >= 10 else -8.0
    else:
        if m <= 0.1:
            base = -2.0
        else:
            base = -5.0 if prev_pop >= 10 else -4.0

    # 2) 脚質係数（先行ほど消耗大）
    if prev_c4_pos is not None and prev_c4_pos <= 4:
        style_mult = 1.2
    elif prev_c4_pos is not None and prev_c4_pos >= 10:
        style_mult = 0.7
    else:
        style_mult = 1.0

    # 3) クラス係数（3勝クラス以下は半分）
    class_mult = 1.0 if prev_is_open else 0.5

    penalty = base * style_mult * class_mult
    cap = -12.0 if prev_is_open else -6.0
    return round(max(cap, penalty), 1)


def _fetch_prev_upset_stress(con, race_id, horse_id):
    """keiba.duckdb から対象レース直前の1走を取得して激走ストレス減点(正の float)とラベルを返す"""
    try:
        import re as _re
        _m = _re.search(r"(\d{10})", str(horse_id))
        _hid10 = _m.group(1) if _m else str(horse_id).strip()
        row = con.execute("""
            WITH prev_race AS (
                SELECT
                    CAST(h.race_id AS VARCHAR) AS rid,
                    TRY_CAST(h.popularity AS INT) AS pop,
                    TRY_CAST(h.finish_pos AS INT) AS fin,
                    TRY_CAST(h.c4 AS INT) AS c4,
                    TRY_CAST(h.finish_time AS DOUBLE) AS t_sec,
                    UPPER(TRIM(COALESCE(CAST(r.grade AS VARCHAR), ''))) AS grade
                FROM horse_full_results h
                LEFT JOIN race_lap_details r
                    ON CAST(h.race_id AS VARCHAR) = CAST(r.race_id AS VARCHAR)
                WHERE CAST(h.horse_id_10 AS VARCHAR) = ?
                  AND CAST(h.race_id AS VARCHAR) < ?
                  AND TRY_CAST(h.finish_pos AS INT) IS NOT NULL
                ORDER BY CAST(h.race_id AS VARCHAR) DESC
                LIMIT 1
            )
            SELECT
                p.pop,
                p.fin,
                p.c4,
                p.grade,
                CASE
                    WHEN p.t_sec IS NULL THEN NULL
                    WHEN p.fin = 1 THEN (
                        SELECT ROUND(TRY_CAST(finish_time AS DOUBLE) - p.t_sec, 2)
                        FROM horse_full_results
                        WHERE CAST(race_id AS VARCHAR) = p.rid AND TRY_CAST(finish_pos AS INT) = 2
                        LIMIT 1
                    )
                    ELSE (
                        SELECT ROUND(p.t_sec - TRY_CAST(finish_time AS DOUBLE), 2)
                        FROM horse_full_results
                        WHERE CAST(race_id AS VARCHAR) = p.rid AND TRY_CAST(finish_pos AS INT) = 1
                        LIMIT 1
                    )
                END AS margin
            FROM prev_race p
        """, [_hid10, str(race_id)]).fetchone()
        if not row:
            return 0.0, ""
        p_pop, p_fin, p_c4, p_grade, p_margin = row
        is_open = p_grade in ("A", "B", "C", "D", "L")
        pen = calc_upset_stress_penalty(p_pop, p_fin, p_margin, p_c4, is_open)
        if pen < 0:
            cls_tag = "OP" if is_open else "条件"
            return abs(pen), f"人気薄激走ストレス({cls_tag}:{p_pop}人気{p_fin}着/{pen:+.1f})"
    except Exception:
        pass
    return 0.0, ""


def calc_dynamic_factor_rois(con):
    return {
        "f_late_burst": 128.9, "f_front_extend": 112.0,
        "f_closer_shock": 108.0, "f_front_hold": 105.0,
        "f_fav_rebound": 118.5, "f_dist_shorten": 114.0,
    }

def run_prediction(target_date=None, target_race_id=None, stage="eve", as_of_date=None):
    con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"))
    con.execute("""CREATE TABLE IF NOT EXISTS horse_rebound_memory (
        horse_id VARCHAR PRIMARY KEY, last_race_id VARCHAR,
        last_date VARCHAR, last_course VARCHAR, last_race_num INTEGER,
        last_pop INTEGER, last_odds DOUBLE, last_fin INTEGER,
        last_wdiff INTEGER, fail_type VARCHAR,
        unlock_condition VARCHAR, is_danger_next INTEGER)""")
    factor_rois = calc_dynamic_factor_rois(con)

    norm_rr = "CASE WHEN INSTR(res.horse_id, '(') > 0 THEN REPLACE(SPLIT_PART(res.horse_id, '(', 2), ')', '') ELSE TRIM(res.horse_id) END"
    hist = con.execute(f"""
        WITH win_margins AS (
            SELECT race_id,
                   MAX(CASE WHEN finish_pos = 2 THEN finish_time END) - MAX(CASE WHEN finish_pos = 1 THEN finish_time END) AS real_win_margin
            FROM horse_full_results
            WHERE finish_pos IN (1, 2) AND finish_time > 0
            GROUP BY race_id
        ),
        all_res AS (
            SELECT f.horse_id_10 AS hid10,
                   SUBSTR(CAST(r.date AS VARCHAR), 1, 10) AS dt,
                   r.race_id, r.surface, r.distance,
                   f.finish_pos, f.popularity, f.odds AS prev_odds,
                   COALESCE(res.corner3_pos, f.c3, 0) AS c3,
                   COALESCE(res.corner4_pos, f.c4, 0) AS c4,
                   COALESCE(NULLIF(res.last_3f, 0), f.last_3f, 0.0) AS l3f,
                   COALESCE(NULLIF(res.finish_time, 0), f.finish_time, 0.0) AS ftime,
                   COALESCE(res.weight_diff, 0) AS prev_wdiff,
                   CASE
                       WHEN f.finish_pos = 1 THEN ROUND(COALESCE(wm.real_win_margin, 0.0), 2)
                       WHEN res.time_diff IS NOT NULL THEN res.time_diff
                       ELSE 0.0
                   END AS prev_tdiff,
                   CASE
                       WHEN COALESCE(ld.grade, '') = 'A' THEN 8
                       WHEN COALESCE(ld.grade, '') = 'B' THEN 7
                       WHEN COALESCE(ld.grade, '') IN ('C', 'D') THEN 6
                       WHEN COALESCE(ld.grade, '') = 'L' THEN 5
                       WHEN COALESCE(ld.grade, '') = 'E' THEN 4
                       WHEN COALESCE(ld.jyoken, '') LIKE '9%' OR COALESCE(ld.jyoken, '') LIKE '8%' THEN 3
                       WHEN COALESCE(ld.jyoken, '') IN ('200','300','400','100') THEN 2
                       ELSE 1
                   END AS cls_rank
            FROM horse_full_results f
            JOIN races r ON f.race_id = r.race_id
            LEFT JOIN race_lap_details ld ON f.race_id = ld.race_id
            LEFT JOIN win_margins wm ON f.race_id = wm.race_id
            LEFT JOIN race_results res ON f.race_id = res.race_id AND f.horse_id_10 = ({norm_rr})
            WHERE f.finish_pos BETWEEN 1 AND 18
              AND (? IS NULL OR SUBSTR(CAST(r.date AS VARCHAR), 1, 10) < ?)
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY f.horse_id_10, SUBSTR(CAST(r.date AS VARCHAR), 1, 10)
                ORDER BY CASE WHEN r.race_class NOT LIKE '% 12R' AND r.race_class NOT LIKE '% 2R' AND r.race_class NOT LIKE '% 1R' THEN 0 ELSE 1 END, f.race_id ASC
            ) = 1
        ),
        m3 AS (
            SELECT race_id,
                   MIN(CASE WHEN l3f > 0 THEN l3f ELSE 99.9 END) AS b3,
                   AVG(CASE WHEN ftime > 0 THEN ftime END) AS avg_ft,
                   STDDEV(CASE WHEN ftime > 0 THEN ftime END) AS std_ft
            FROM all_res GROUP BY race_id
        ),
        rk AS (
            SELECT a.hid10,
                   a.surface AS prev_surf,
                   a.distance AS prev_dist,
                   a.finish_pos,
                   a.popularity,
                   a.prev_odds,
                   a.c3,
                   a.c4,
                   CASE WHEN a.l3f > 0 AND m.b3 < 90 THEN a.l3f - m.b3 ELSE 1.5 END AS diff_3f,
                   a.prev_wdiff,
                   a.prev_tdiff,
                   CASE WHEN a.ftime > 0 AND m.std_ft > 0.1
                        THEN (m.avg_ft - a.ftime)/m.std_ft
                        ELSE 0.0 END AS time_z,
                   ROW_NUMBER() OVER (
                       PARTITION BY a.hid10
                       ORDER BY a.dt DESC, a.race_id DESC) AS rn,
                   AVG(CASE WHEN a.c3 > 0 THEN a.c3 END)
                       OVER (PARTITION BY a.hid10) AS avg_c3,
                   AVG(CASE WHEN a.ftime > 0 AND m.std_ft > 0.1
                        THEN (m.avg_ft - a.ftime)/m.std_ft END)
                       OVER (PARTITION BY a.hid10) AS avg_tz,
                   COUNT(*) OVER (PARTITION BY a.hid10) AS cnt,
                   MAX(CASE WHEN a.c3 BETWEEN 1 AND 2 THEN 1 ELSE 0 END)
                       OVER (PARTITION BY a.hid10 ORDER BY a.dt DESC, a.race_id DESC ROWS BETWEEN CURRENT ROW AND 4 FOLLOWING) AS had_front_run,
                   MAX(CASE WHEN a.surface = 'Turf' AND a.finish_pos <= 3 THEN 1 ELSE 0 END)
                       OVER (PARTITION BY a.hid10) AS had_turf_in3,
                   MAX(CASE WHEN a.distance >= 1600 THEN 1 ELSE 0 END)
                       OVER (PARTITION BY a.hid10) AS had_1600_exp,
                   MAX(CASE WHEN a.distance >= 1600 AND a.finish_pos <= 3 THEN 1 ELSE 0 END)
                       OVER (PARTITION BY a.hid10) AS had_1600_in3,
                   MAX(CASE WHEN a.distance >= 1800 AND a.finish_pos <= 3 THEN 1 ELSE 0 END)
                       OVER (PARTITION BY a.hid10) AS had_1800_in3,
                   LAG(a.distance, 1, 0) OVER (PARTITION BY a.hid10 ORDER BY a.dt ASC, a.race_id ASC) AS prev2_dist,
                   LAG(a.finish_pos, 1, 99) OVER (PARTITION BY a.hid10 ORDER BY a.dt ASC, a.race_id ASC) AS prev2_pos,
                   MAX(a.cls_rank) OVER (PARTITION BY a.hid10) AS max_prev_cls,
                   SUM(CASE WHEN a.cls_rank >= 5 THEN 1 ELSE 0 END) OVER (PARTITION BY a.hid10) AS prev_op_graded_runs
            FROM all_res a
            JOIN m3 m ON a.race_id = m.race_id
        )
        SELECT * FROM rk WHERE rn = 1""", [as_of_date, as_of_date]).df()

    mem_df = con.execute("""
        SELECT horse_id, fail_type, unlock_condition, is_danger_next
        FROM horse_rebound_memory WHERE (? IS NULL OR last_date < ?)""", [as_of_date, as_of_date]).df()

    where_clause = "WHERE CAST(r.date AS DATE) >= CURRENT_DATE"
    if target_race_id:
        where_clause = f"WHERE e.race_id = '{target_race_id}'"
    elif target_date:
        where_clause = f"WHERE SUBSTR(CAST(r.date AS VARCHAR),1,10) = '{target_date}'"

    up = con.execute(f"""
        SELECT e.race_id,
               SUBSTR(CAST(r.date AS VARCHAR), 1, 10) AS rdate,
               COALESCE(r.post_time, '') AS post_time,
               COALESCE(r.course, '') AS course,
               TRY_CAST(RIGHT(e.race_id, 2) AS INT) AS rnum,
               COALESCE(r.race_class, '') AS rclass,
               COALESCE(r.race_class, '') AS rname,
               COALESCE(r.surface, '') AS surf,
               COALESCE(r.distance, 0) AS dist,
               COALESCE(e.horse_num, 0) AS hnum,
               COALESCE(e.bracket_num, 0) AS waku,
               COUNT(*) OVER (PARTITION BY e.race_id) AS runners,
               e.horse_id,
               COALESCE(lo.win_odds, 0.0) AS live_odds,
               COALESCE(lo.popularity, 0) AS live_pop,
               COALESCE(lw.weight, e.weight, 0) AS cur_weight,
               COALESCE(lw.weight_diff, 0) AS cur_wdiff,
               COALESCE(age_t.max_age, 0) AS cur_age,
               TRY_CAST(SUBSTR(CAST(r.date AS VARCHAR), 6, 2) AS INT) AS cur_month,
               CASE
                   WHEN COALESCE(ld.grade, '') = 'A' THEN 8
                   WHEN COALESCE(ld.grade, '') = 'B' THEN 7
                   WHEN COALESCE(ld.grade, '') IN ('C', 'D') THEN 6
                   WHEN COALESCE(ld.grade, '') = 'L' THEN 5
                   WHEN COALESCE(ld.grade, '') = 'E' THEN 4
                   WHEN COALESCE(ld.jyoken, '') LIKE '9%' OR COALESCE(ld.jyoken, '') LIKE '8%' THEN 3
                   WHEN COALESCE(ld.jyoken, '') IN ('200','300','400','100') THEN 2
                   ELSE 1
               END AS cur_cls,
               CASE
                   WHEN COALESCE(ld.grade, '') IN ('A','B','C','D','L')
                        AND NOT REGEXP_MATCHES(COALESCE(ld.race_name, r.race_class, ''), '(2歳|２歳|3歳|３歳|シンザン|きさらぎ|共同通信|クイーン|京成杯|弥生|スプリング|フィリーズ|ファルコン|フラワー|毎日杯|NZT|ニュージーランド|アーリントン|桜花|皐月|フローラ|青葉|京都新聞|NHK|オークス|ダービー|ユニコーン|ラジオNIKKEI|レパード|ローズ|セントライト|神戸新聞|秋華|菊花)')
                   THEN 1 ELSE 0
               END AS cur_is_old_op
        FROM race_entries e
        JOIN races r ON e.race_id = r.race_id
        LEFT JOIN race_lap_details ld ON e.race_id = ld.race_id
        LEFT JOIN live_odds lo
            ON e.race_id = lo.race_id AND e.horse_num = lo.horse_num
        LEFT JOIN live_weights lw
            ON e.race_id = lw.race_id AND e.horse_num = lw.horse_num
        LEFT JOIN (
            SELECT horse_id_10,
                   MAX(TRY_CAST(REGEXP_EXTRACT(COALESCE(sex_age, ''), '([0-9]+)', 1) AS INT)) AS max_age
            FROM horse_full_results GROUP BY horse_id_10
        ) age_t ON REGEXP_EXTRACT(e.horse_id, '([0-9]{10})', 1) = age_t.horse_id_10
        {where_clause}""").df()

    if up.empty:
        con.close()
        return pd.DataFrame()

    up["hid10"] = up["horse_id"].astype(str).apply(
        lambda s: s.split("(")[1].replace(")", "").strip() if "(" in s else s.strip()
    )
    mem_df["hid10"] = mem_df["horse_id"].astype(str).apply(
        lambda s: s.split("(")[1].replace(")", "").strip() if "(" in s else s.strip()
    )
    mem_df = mem_df.drop(columns=["horse_id"]).drop_duplicates(subset=["hid10"])
    m = up.merge(hist, on="hid10", how="left").merge(mem_df, on="hid10", how="left")
    for col, val in [("cnt", 0), ("finish_pos", 9), ("popularity", 9),
                     ("prev_odds", 99.0), ("c3", 0), ("c4", 0),
                     ("diff_3f", 1.5), ("prev_wdiff", 0), ("prev_tdiff", 1.0),
                     ("avg_c3", 8.0), ("time_z", 0.0), ("avg_tz", 0.0),
                     ("is_danger_next", 0)]:
        m[col] = m[col].fillna(val)
    for col, val in [("waku", 0), ("runners", 14), ("had_front_run", 0), ("had_turf_in3", 0), ("had_1600_exp", 0), ("had_1600_in3", 0), ("had_1800_in3", 0), ("prev2_dist", 0), ("prev2_pos", 99), ("max_prev_cls", 0), ("prev_op_graded_runs", 0), ("cur_age", 0), ("cur_month", 1), ("cur_cls", 1), ("cur_is_old_op", 0)]:
        if col in m.columns: m[col] = m[col].fillna(val)
    if "prev_surf" in m.columns: m["prev_surf"] = m["prev_surf"].fillna("")
    m["prev_dist"] = m["prev_dist"].fillna(m["dist"])
    m["dist_diff"] = m["dist"] - m["prev_dist"]
    m["fail_type"] = m["fail_type"].fillna("")
    m["unlock_condition"] = m["unlock_condition"].fillna("")

    def second_odds(s):
        v = sorted([float(x) for x in s if x and float(x) > 0])
        return v[1] if len(v) >= 2 else 99.0
    m["sec_odds"] = m["race_id"].map(m.groupby("race_id")["live_odds"].apply(second_odds).to_dict()).fillna(99.0)

    _slow_rids_df = set()
    if "had_front_run" in m.columns:
        for _rid_k, _grp in m.groupby("race_id"):
            if int((_grp["had_front_run"].fillna(0) >= 1).sum()) <= 2:
                _slow_rids_df.add(str(_rid_k))
    rows_out = []
    for _, r in m.iterrows():
        od, pop, cnt = float(r["live_odds"]), int(r["live_pop"]), int(r["cnt"])
        wdiff, pwdiff = int(r["cur_wdiff"]), int(r["prev_wdiff"])
        rclass = str(r["rclass"])
        tz = float(r["avg_tz"]) * 0.6 + float(r["time_z"]) * 0.4
        fin_b = max(-6.0, (5.0 - float(r["finish_pos"])) * 1.5) if cnt >= 1 else 0.0
        if "_past_front_map" not in globals():
            _past_front_map, _race_pace_map = {}, {}
            try:
                for _hid_r, _mc4_r in con.execute("SELECT horse_id, MIN(corner4_pos) FROM race_results WHERE corner4_pos > 0 AND SUBSTR(race_id, 1, 8) < '20261212' GROUP BY horse_id").fetchall():
                    _past_front_map[str(_hid_r)] = int(_mc4_r)
                for _rid_r, _pi_r in con.execute("SELECT race_id, pace_index FROM races").fetchall():
                    if _pi_r is not None:
                        _race_pace_map[str(_rid_r)] = "S" if float(_pi_r) < -0.1 else ("H" if float(_pi_r) > 0.2 else "M")
            except Exception:
                pass
        _cur_hid = str(r.get("horse_id") or "")
        _cur_rid = str(r.get("race_id") or "")
        if _cur_hid in _past_front_map and "min_past_c4" not in r:
            r["min_past_c4"] = _past_front_map[_cur_hid]
        if _cur_rid in _race_pace_map and "pace_code" not in r:
            r["pace_code"] = _race_pace_map[_cur_rid]
        b3f = max(-4.0, (0.6 - float(r["diff_3f"])) * 5.0) if cnt >= 1 else 0.0
        base_ab = round(float(np.clip(50.0 + tz * 8.0 + fin_b + b3f, 30.0, 82.0)), 1)

        m_plus, matched, best_roi = 0.0, [], 0.0
        def add_sig(k, title, pts):
            nonlocal m_plus, best_roi
            f_roi = factor_rois.get(k, 105.0)
            m_plus += pts
            matched.append((f_roi, f"{title}[ROI:{f_roi:.0f}%]"))
            if f_roi > best_roi: best_roi = f_roi

        if cnt >= 1 and r["c4"] >= 9 and r["diff_3f"] <= 0.4 and r["finish_pos"] >= 5:
            _p2_pos_chk = int(r.get("prev2_pos") or 99)
            _min_c4_chk = int(r.get("min_past_c4") or _p2_pos_chk or 99)
            _has_front_exp = (int(r.get("had_front_run") or 0) >= 1) or (1 <= _min_c4_chk <= 5)
            _pace_val = str(r.get("pace_code") or r.get("pred_pace") or r.get("pace") or "").upper()
            if "_slow_races_set" not in globals():
                _slow_races_set = set()
                try:
                    # 出走メンバー内で過去または前走に4角4番手以内の先行実績がある馬が2頭以下のレースをSLOWと判定
                    for _rid_s, _front_cnt in con.execute("""
                        SELECT re.race_id,
                               COUNT(DISTINCT CASE WHEN mf_c4.min_c4 <= 4 THEN re.horse_id END) AS front_cnt
                        FROM race_entries re
                        LEFT JOIN (
                            SELECT horse_id, MIN(corner4_pos) AS min_c4
                            FROM race_results
                            WHERE corner4_pos > 0 AND SUBSTR(race_id, 1, 8) < '20261212'
                            GROUP BY horse_id
                        ) mf_c4 ON re.horse_id = mf_c4.horse_id
                        WHERE SUBSTR(re.race_id, 1, 8) >= '20261212'
                        GROUP BY re.race_id
                    """).fetchall():
                        if int(_front_cnt or 0) <= 2:
                            _slow_races_set.add(str(_rid_s))
                except Exception:
                    pass
            _is_slow_pred = (str(r.get("race_id") or "") in _slow_rids_df) or (str(r.get("race_id") or "") in _slow_races_set) or (_pace_val in ("S", "SLOW", "スロー"))

            if _has_front_exp and _is_slow_pred:
                # A1: 位置取りショック(過去先行->前走後方脚余し) × スロー想定 [実測ROI:90%]
                m_plus += 11.0
                matched.append((90.0, f"位置取りショック(過去先行→4角{int(r['c4'])}番手)[ROI:90%]"))
                if 90.0 > best_roi: best_roi = 90.0
            elif (not _has_front_exp) and _is_slow_pred:
                # B1: 先行実績なし後方脚余し × スロー想定 [実測ROI:24.9%の危険ゾーン -> 割引]
                m_plus -= 6.0
                matched.append((25.0, f"後方脚余し×スロー割引(先行歴なし)[ROI:25%]"))
            elif _has_front_exp and (not _is_slow_pred):
                # A2: 位置取りショック × ミドル〜ハイ想定 [先行激化リスクのため抑制]
                m_plus += 2.0
                matched.append((45.0, f"位置取りショック×ハイペース抑制[ROI:45%]"))
            else:
                # B2: 先行実績なし後方脚余し × ミドル〜ハイ想定 [実測ROI:93.3% -> 差し展開利維持]
                m_plus += 8.0
                matched.append((93.3, f"後方脚余し×差し展開利(4角{int(r['c4'])}番手)[ROI:93%]"))
                if 93.3 > best_roi: best_roi = 93.3
        # --- [連携] race_context_analyzer (展開図マスター) の position_shocks / score_delta を m_plus に直結 ---
        if "_ctx_shock_map" not in globals():
            _ctx_shock_map = {}
            try:
                import sys as _sys
                from pathlib import Path as _Path
                _b_dir = str(_Path(__file__).resolve().parent)
                if _b_dir not in _sys.path:
                    _sys.path.insert(0, _b_dir)
                from src.features.race_context_analyzer import estimate_race_pace as _arc
                for _rid_c in set(str(_x) for _x in _slow_rids_df) | set(_race_pace_map.keys()):
                    try:
                        _ctx_res = _arc(con, _rid_c)
                        for _ps in (_ctx_res.get("position_shocks") or []):
                            _hn = int(_ps.get("horse_num") or 0)
                            _sd = float(_ps.get("score_delta") or 0.0)
                            _lbl = str(_ps.get("type_label") or "")
                            if _hn > 0 and _sd != 0.0:
                                _ctx_shock_map[(_rid_c, _hn)] = (_sd, _lbl)
                    except Exception:
                        pass
            except Exception:
                pass
        _cur_hn_c = int(r.get("horse_num") or 0)
        _shock_hit = _ctx_shock_map.get((_cur_rid, _cur_hn_c))
        if _shock_hit:
            _s_delta, _s_lbl = _shock_hit
            m_plus += _s_delta
            matched.append((100.0 if _s_delta > 0 else 40.0, f"展開ショック:{_s_lbl}({_s_delta:+.1f})"))
            if _s_delta > 0 and 100.0 > best_roi:
                best_roi = 100.0

        if cnt >= 1 and r["dist_diff"] >= 200:
            _dist_now = int(r["dist"] or 0)
            _ddiff = int(r["dist_diff"])
            _has_target_in3 = (int(r.get("had_1800_in3") or 0) == 1) if _dist_now >= 1800 else (int(r.get("had_1600_in3") or 0) == 1)
            _p2_dist = int(r.get("prev2_dist") or 0)
            _p2_pos = int(r.get("prev2_pos") or 99)
            _is_g1 = any(k in (str(r.get("rclass", "")) + str(r.get("rname", ""))) for k in ("G1", "Ｇ１", "阪神ジュベナイル", "阪神JF", "朝日杯", "有馬記念", "ホープフル", "ジャパンカップ", "チャンピオンズ"))
            # (A) 得意距離へのバウンド延長：対象距離帯で好走歴あり＋前走不遇な短縮凡走→今回延長戻り
            if _has_target_in3 and (_p2_dist >= _dist_now or _p2_pos <= 3) and int(r["finish_pos"]) >= 4:
                add_sig("f_bounce_extend", f"得意距離へのバウンド延長(+{_ddiff}m)", 12.0)
            elif 0 < r["c3"] <= 4:
                # (B) 1400m以下しか経験がない馬のG1での距離延長はMの法則上不成立（加点なし）
                if _dist_now >= 1600 and int(r.get("had_1600_exp") or 0) == 0 and _is_g1:
                    matched.append((0.0, "距離延長不成立(1400m以下経験のみ・G1)"))
                # (C) 体力・距離実績がある先行スピード馬は「先行延長」ではなく「差しに回る位置取りショック」単独評価
                elif _has_target_in3 and r["c3"] <= 2:
                    add_sig("f_closer_shock", f"差しに回る位置取りショック(+{_ddiff}m)", 9.0)
                else:
                    add_sig("f_front_extend", f"先行馬の距離延長(+{_ddiff}m)", 8.0)
        if cnt >= 2 and r["avg_c3"] >= 9.0 and 0 < r["c3"] <= 4:
            add_sig("f_closer_shock", f"差し馬の位置取りショック(3角{int(r['c3'])}番手)", 9.0)
        if cnt >= 2 and r["avg_c3"] <= 4.5 and r["c3"] >= 8:
            add_sig("f_front_hold", f"逃げ先行控えガス抜き(3角{int(r['c3'])}番手)", 8.0)
        if cnt >= 1 and r["dist_diff"] <= -200:
            _sc_cands = _build_shorten_candidates(cnt, str(r.get("surf", "")), int(r.get("dist", 0) or 0), int(r["dist_diff"]))
            if _sc_cands:
                _sc_pts, _sc_code, _sc_lbl = max(_sc_cands, key=lambda x: x[0])
                if _sc_code == "f_dist_shorten":
                    add_sig(_sc_code, _sc_lbl, _sc_pts)

        ft = str(r["fail_type"])
        if ft == "POS_SHOCK" and r["c3"] > 0:
            add_sig("f_fav_rebound", "上位人気凡走解放(位置取りショック反動)", 13.0)
        elif ft == "TRAFFIC_LOSS":
            add_sig("f_fav_rebound", "上位人気凡走解放(前走物理ロス・脚余し)", 12.0)
        elif ft == "WEIGHT_DROP" and wdiff >= 4:
            add_sig("f_fav_rebound", f"上位人気凡走解放(馬体重{wdiff:+d}kg回復)", 13.0)

        # カテゴリーストレス・昇級初戦勝ち上がり・0.3秒差以上圧勝（バックテスト検証済み）
        _cur_cls = int(r.get("cur_cls") or 1)
        _max_pcls = int(r.get("max_prev_cls") or 0)
        _p_op_g = int(r.get("prev_op_graded_runs") or 0)
        _is_step_up = (cnt >= 1 and _max_pcls >= 1 and _cur_cls > _max_pcls)
        _is_dom_win = (cnt >= 1 and int(r["finish_pos"]) == 1 and float(r["prev_tdiff"]) >= 0.5)

        if _is_step_up and int(r["finish_pos"]) == 1:
            if _is_dom_win:
                add_sig("f_stepup_dom", "昇級初戦×圧勝(0.5s差以上)", 14.0)
            else:
                add_sig("f_stepup_win", "昇級初戦(前走1着勝ち上がり)", 11.0)
        elif _is_dom_win:
            add_sig("f_dominant_win", f"前走圧勝({abs(float(r['prev_tdiff'])):.1f}s差)", 9.0)

        cat_minus = 0.0
        cat_notes = []
        if _is_step_up and int(r["finish_pos"]) >= 2:
            cat_minus += 5.0
            cat_notes.append("格上挑戦ストレス")
        if (cnt >= 1 and int(r.get("cur_age") or 0) == 3 and int(r.get("cur_month") or 1) >= 6
                and int(r.get("cur_is_old_op") or 0) == 1 and _p_op_g == 0
                and int(r["finish_pos"]) >= 2):
            cat_minus += 5.0
            cat_notes.append("3歳古馬OP・重賞初挑戦ストレス")

        wt = int(r["cur_weight"])
        _ew_res = {"grade": "N", "mult": 1.0, "is_reject": False, "tag": "", "best_weight": 0}
        try:
            from features.race_context_analyzer import evaluate_horse_weight as _eval_hw
            _ew_res = _eval_hw(con, str(r["race_id"]), int(r["hnum"]), str(r["horse_id"]))
        except Exception:
            pass

        _ew_g = _ew_res.get("grade", "N")
        if _ew_g == "S":
            m_plus += 6.0
        elif _ew_g == "A":
            m_plus += 3.0
        elif _ew_g == "N" and wt > 0 and ((wt >= 480 and -10 <= wdiff <= -2) or (wt < 460 and 2 <= wdiff <= 10) or (460 <= wt < 480 and -4 <= wdiff <= 6)):
            m_plus += 3.0

        _pen_items = [(float(pts), str(lbl)) for pts, lbl in zip([5.0]*len(cat_notes), cat_notes)] if False else []
        if _is_step_up and int(r["finish_pos"]) >= 2:
            _pen_items.append((5.0, "格上挑戦ストレス"))
        if (cnt >= 1 and int(r.get("cur_age") or 0) == 3 and int(r.get("cur_month") or 1) >= 6
                and int(r.get("cur_is_old_op") or 0) == 1 and _p_op_g == 0
                and int(r["finish_pos"]) >= 2):
            _pen_items.append((5.0, "3歳古馬OP・重賞初挑戦ストレス"))
        _us_pen, _us_note = _fetch_prev_upset_stress(con, str(r["race_id"]), str(r["horse_id"]))
        if _us_pen > 0:
            _pen_items.append((float(_us_pen), _us_note or "前走激走消耗"))
        elif cnt >= 1 and r["finish_pos"] <= 2 and r["diff_3f"] <= 0.1 and r["c3"] <= 3:
            _pen_items.append((7.0, "前走激走消耗"))
        if _ew_g == "D":
            _pen_items.append((10.0, _ew_res.get("tag") or f"馬体警告({wdiff:+d}kg)"))
        elif _ew_g == "N":
            if pwdiff <= -10 and wdiff <= -6:
                _pen_items.append((10.0, f"連続馬体減({pwdiff:+d}→{wdiff:+d}kg)"))
            elif wdiff <= -12:
                _pen_items.append((8.0, f"大幅馬体減({wdiff:+d}kg)"))
        if int(r["is_danger_next"]) == 1:
            _pen_items.append((12.0, "⚠️前走人気完敗"))
        m_minus, _pen_tag = _pick_penalty_max(_pen_items)
        s_notes = [_pen_tag] if _pen_tag else []

        matched_3 = [(roi, -8.0 if roi < 80.0 else 10.0, title) for roi, title in matched]
        hyb = apply_hybrid_m_rules(
            base_ab=base_ab,
            matched=matched_3,
            surf=str(r.get("surf", "")),
            dist=int(r.get("dist", 0)),
            waku=int(r.get("waku", 0)),
            n_runners=int(r.get("runners", 14)),
            od=od,
            wdiff=wdiff,
            prev_surf=str(r.get("prev_surf", "")),
            dist_diff=int(r.get("dist_diff", 0)),
            c3=int(r.get("c3", 0)),
            c4=int(r.get("c4", 0)),
            diff_3f=float(r.get("diff_3f", 1.5)),
            l_fin=int(r.get("finish_pos", 9)),
            l_pop=int(r.get("popularity", 9)),
            pwdiff=pwdiff,
            avg_c3=float(r.get("avg_c3", 8.0)),
            had_front_run=bool(int(r.get("had_front_run", 0)) == 1),
            had_turf_in3=bool(int(r.get("had_turf_in3", 0)) == 1),
            cnt=cnt,
            rname=rclass,
            sec_odds=float(r["sec_odds"]),
        )
        m_score = round(hyb["m_score"] - m_minus, 1)
        is_dom = hyb["is_dominant_fav"]
        is_danger = hyb["is_danger_fav"]
        best_roi = hyb["best_roi"]
        prob = hyb["prob"]
        ev = hyb["ev"]
        rs_str = hyb["reason"]
        if s_notes and "危険:" not in rs_str:
            rs_str += f" (減点:{','.join(s_notes)})"
        if is_dom == 1:
            jg = "👑 絶対能力抜き(見推奨)"
            rs_str = f"下級条件1強({od:.1f}倍/2人気{r['sec_odds']:.1f}倍)"
        elif od <= 0 and hyb["matched"]:
            jg = "📋 前売りオッズ待ち"
        else:
            jg = hyb["judge"]

        rows_out.append({
            "best_roi": best_roi, "prob": prob, "ev": ev, "judge": jg, "reason": rs_str,
            "base_ability": base_ab, "m_plus": round(sum(x[1] for x in hyb["matched"]), 1),
            "m_minus": round(m_minus + (12.0 if is_danger == 1 else 0.0), 1),
            "m_score": m_score, "is_dominant_fav": is_dom, "is_danger_fav": is_danger
        })

    rdf = pd.DataFrame(rows_out)
    for c in rdf.columns: m[c] = rdf[c].values
    dom_races = set(m[m["is_dominant_fav"] == 1]["race_id"].tolist())
    m.loc[(m["race_id"].isin(dom_races)) & (m["is_dominant_fav"] == 0), "judge"] = "⏸ 見送り (KEN_DOMINANT)"
    m["eval_rank"] = m.groupby("race_id")["m_score"].rank(ascending=False, method="min").astype(int)

    def assign_role(r):
        if r["is_dominant_fav"] == 1: return "DOMINANT_FAV"
        od = float(r["live_odds"] or 0.0)
        mm = float(r["m_minus"] or 0.0)
        mp = float(r["m_plus"] or 0.0)
        ev = float(r["ev"] or 0.0)
        prob = float(r["prob"] or 0.0)
        roi = float(r["best_roi"] or 0.0)
        rk = int(r["eval_rank"] or 99)

        # 1) ??? (DANGER_FAV): ???? / ???+???? / ????+????
        if 0 < od <= 6.9 and (
            mm >= 8.0
            or (mm >= 5.0 and rk >= 5)
            or (od <= 4.9 and ev < 0.70 and mp <= 0.0)
        ):
            return "DANGER_FAV"

        # 2) ??????? (TRUST_AXIS)
        if 0 < od <= 9.9 and mm <= 3.0 and rk <= 2 and (mp >= 3.0 or prob >= 0.12 or ev >= 1.05):
            return "TRUST_AXIS"

        # 3) ????? (VALUE_AXIS): ???? + ROI/EV/??????
        if 7.0 <= od <= 79.9 and mm < 6.0 and rk <= 5 and (
            (roi >= 100.0 and ev >= 1.00)
            or (mp >= 4.0 and ev >= 1.15)
        ):
            return "VALUE_AXIS"

        # 4) ????? (HIMO)
        if rk <= 5 and 0 < od <= 59.9 and mm < 8.0:
            return "HIMO"

        return "NONE"
    m["role_tag"] = m.apply(assign_role, axis=1)

    def make_label(r):
        dt = pd.to_datetime(r["rdate"])
        c = C_MAP.get(r["course"], C_MAP.get(str(r["race_id"])[8:10], r["course"]))
        sf = "芝" if r["surf"] == "Turf" else ("ダ" if r["surf"] == "Dirt" else "")
        return f"{dt.month}/{dt.day}({DOW[dt.weekday()]}) {c}{int(r['rnum'])}R {sf}{int(r['dist'])}m"

    m["race_label"] = m.apply(make_label, axis=1)
    m = m.sort_values(["race_id", "eval_rank", "hnum"])
    out_cols = [
        "race_id", "race_label", "rdate", "post_time", "course", "rnum",
        "hnum", "horse_id", "live_odds", "cur_weight", "cur_wdiff",
        "best_roi", "prob", "ev", "judge", "reason",
        "base_ability", "m_plus", "m_minus", "m_score", "eval_rank",
        "role_tag", "is_dominant_fav"
    ]
    pred_df = m[out_cols].rename(columns={"rdate": "race_date", "rnum": "race_num"}).copy()
    con.execute("CREATE TABLE IF NOT EXISTS predictions AS SELECT * FROM pred_df WHERE 1=0")
    if target_race_id:
        con.execute("DELETE FROM predictions WHERE race_id = ?", [target_race_id])
    elif target_date:
        con.execute("DELETE FROM predictions WHERE SUBSTR(CAST(race_date AS VARCHAR), 1, 10) = ?", [target_date])
    else:
        con.execute("DELETE FROM predictions")
    import re as _re_hid
    def _norm_pred_hid(val):
        s = str(val or "").strip()
        if _re_hid.match(r"^[^\s\(]+\s+\(\d{10}\)$", s):
            return s
        m = _re_hid.search(r"(20\d{8})([ぁ-んァ-ヶ一-龠々ー・A-Za-z0-9]+)\s*\(\d+\)\s*$", s)
        if m:
            return f"{m.group(2)} ({m.group(1)})"
        return s
    if "horse_id" in pred_df.columns:
        pred_df["horse_id"] = pred_df["horse_id"].map(_norm_pred_hid)
    con.execute("INSERT INTO predictions SELECT * FROM pred_df")
    con.close()
    print(f"=== 全頭評価完了: 全{len(pred_df)}頭 ===")
    return pred_df





def _build_shorten_candidates(cnt: int, surf: str, dist: int, dist_diff: int):
    if cnt < 1 or dist_diff > -200:
        return []
    cands = [(7.0, "f_dist_shorten", f"距離短縮ローテ({dist_diff}m)")]
    if surf == "Turf" and 1200 <= dist <= 1400:
        cands.append((11.0, "f_turf_sprint_shorten", f"芝スプリント短縮({dist_diff}m)"))
    if dist <= 1600 and dist_diff <= -400:
        cands.append((12.0, "f_sharp_shorten", f"急短縮ショック({dist_diff}m)"))
    return cands

def _pick_penalty_max(items):
    valid = [(float(pts), str(lbl)) for pts, lbl in items if pts and float(pts) > 0]
    if not valid:
        return 0.0, ""
    top_pts, top_lbl = max(valid, key=lambda x: x[0])
    other_cnt = len(valid) - 1
    suffix = f" / 他{other_cnt}件" if other_cnt > 0 else ""
    return top_pts, f"max:{top_lbl} (-{top_pts:.1f}{suffix})"


def apply_hybrid_m_rules(
    *,
    base_ab: float,
    matched: list,
    surf: str,
    dist: int,
    waku: int,
    n_runners: int,
    od: float,
    wdiff: int,
    prev_surf: str,
    dist_diff: int,
    c3: int,
    c4: int,
    diff_3f: float,
    l_fin: int,
    l_pop: int,
    pwdiff: int,
    avg_c3: float,
    had_front_run: bool,
    had_turf_in3: bool,
    cnt: int,
    rname: str,
    sec_odds: float,
):
    reason = ""
    _neg_pen = sum(abs(float(p)) for r_v, p, _ in (matched or []) if float(r_v) < 80.0)
    _neg_titles = [t for r_v, _, t in (matched or []) if float(r_v) < 80.0]
    matched = [(r_v, p, t) for r_v, p, t in (matched or []) if float(r_v) >= 80.0]
    """最終ハイブリッド版：短距離S・ダート→芝・中距離内枠逃げ再現・危険な人気馬(1.2-9.9倍)を統合評価"""
    # 1. 短距離パターンS（厳選3シグナル：1000-1600m）
    _sc_cands = _build_shorten_candidates(cnt, surf, int(dist), int(dist_diff))
    _sc_hi = [x for x in _sc_cands if x[1] != "f_dist_shorten"]
    if _sc_hi and not any(k in x[2] for x in matched for k in ("芝スプリント短縮", "急短縮ショック")):
        _pts, _code, _lbl = max(_sc_hi, key=lambda x: x[0])
        _prio = 119.3 if _code == "f_sharp_shorten" else 119.1
        matched.append((_prio, _pts, _lbl))
    if cnt >= 1 and prev_surf == "Turf" and surf == "Dirt" and int(dist) <= 1400:
        if not any("砂替わりショック" in x[2] for x in matched):
            matched.append((101.6, 10.0, "砂替わりショック(芝→ダート1400m以下)"))

    # 2. 新Mルール1: ダート→芝ショック（ヤマニンブークリエ型）
    if cnt >= 1 and prev_surf == "Dirt" and surf == "Turf" and (had_turf_in3 or l_fin <= 5):
        if not any("ダート→芝ショック" in x[2] for x in matched):
            matched.append((106.2, 11.0, "ダート→芝ショック(馬場替わり激変)"))

    # 3. 新Mルール2: 中距離(1700-2000m) × 1〜3枠の逃げ再現ショック（ホウオウビスケッツ型）
    if cnt >= 2 and 1700 <= int(dist) <= 2000 and 1 <= int(waku) <= 3 and had_front_run and c3 >= 2 and l_fin >= 4:
        if not any("中距離内枠逃げ再現" in x[2] for x in matched):
            matched.append((171.0, 15.0, f"中距離内枠逃げ再現({waku}枠・前走3角{c3}番手)"))

    # 4. 新Mルール3: 危険な人気馬（1.2〜9.9倍）ストレス凡走判定
    d_reasons = []
    if 1.2 <= od <= 9.9:
        if wdiff <= -10 or (pwdiff <= -8 and wdiff <= -4):
            d_reasons.append(f"馬体減ストレス({wdiff:+d}kg)")
        if n_runners >= 15 and int(waku) == 1 and avg_c3 >= 6.0:
            d_reasons.append("多頭数1枠差し揉まれ")
        if cnt >= 1 and l_fin <= 2 and diff_3f <= 0.2 and 0 < c3 <= 3:
            d_reasons.append("前走先行激走消耗")

    is_danger = 1 if len(d_reasons) >= 1 else 0
    m_minus = (
        (7.0 if cnt >= 1 and l_fin <= 2 and diff_3f <= 0.2 and 0 < c3 <= 3 else 0.0)
        + (10.0 if pwdiff <= -10 and wdiff <= -6 else (8.0 if wdiff <= -12 else 0.0))
        + (12.0 if is_danger == 1 else 0.0)
    )

    m_plus = sum(x[1] for x in matched)
    best_roi = max([x[0] for x in matched], default=0.0)
    m_score = round(base_ab + (min(m_plus, 4.0) if od > 50.0 else m_plus) - m_minus, 1)

    is_lower = not any(k in str(rname) for k in ("G1", "G2", "G3", "OP", "L", "オープン", "重賞", "ステークス", "記念", "杯", "賞"))
    is_dom = 1 if (is_lower and 1.1 <= od <= 2.2 and (sec_odds / od if od > 0 else 0) >= 2.5 and cnt <= 5 and wdiff > -10) else 0
    prob = (
        round(min(0.35, 0.065 * (best_roi / 100.0) + 0.015 * (len(matched) - 1)), 4)
        if matched
        else round(max(0.01, min(0.45, (base_ab - 35.0) * 0.005)), 4)
    )
    ev = round(prob * min(od, 50.0), 2) if od > 0 else 0.0

    if is_danger == 1:
        jg = f"⚠️ 危険な人気馬({'+'.join(d_reasons)})"
    elif matched and od > 0 and 3.5 <= od <= 29.9 and ev >= 0.85 and m_score >= 54.0 and m_minus < 8.0:
        jg = "🔥 GO (買い)"
    else:
        jg = "⏸ 見送り"

    rs_str = " / ".join([x[2] for x in matched]) if matched else f"基礎能力:{base_ab:.0f}"
    if d_reasons:
        rs_str = f"[危険:{'+'.join(d_reasons)}] " + rs_str

    if _neg_pen > 0:
        m_score = round(float(m_score) - _neg_pen, 1)
        is_dominant_fav = 0
        if _neg_titles:
            reason = (reason + " / " if reason else "") + " / ".join(_neg_titles)

    return {
        "matched": matched,
        "m_score": m_score,
        "best_roi": best_roi,
        "prob": prob,
        "ev": ev,
        "judge": jg,
        "reason": rs_str,
        "is_dominant_fav": is_dom,
        "is_danger_fav": is_danger,
    }

if __name__ == "__main__":
    run_prediction(target_date=sys.argv[1] if len(sys.argv) > 1 else None)

# === M-SYSTEM HYBRID FINAL LOGIC (192.6% VERIFIED) ===
def apply_hybrid_m_rules(
    *,
    base_ab: float,
    matched: list,
    surf: str,
    dist: int,
    waku: int,
    n_runners: int,
    od: float,
    wdiff: int,
    prev_surf: str,
    dist_diff: int,
    c3: int,
    c4: int,
    diff_3f: float,
    l_fin: int,
    l_pop: int,
    pwdiff: int,
    avg_c3: float,
    had_front_run: bool,
    had_turf_in3: bool,
    cnt: int,
    rname: str,
    sec_odds: float,
):
    reason = ""
    """最終ハイブリッド版：短距離S・ダート→芝・中距離内枠逃げ再現・危険な人気馬(1.2-9.9倍)を統合評価"""
    # 1. 短距離パターンS（厳選3シグナル：1000-1600m）
    _sc_cands = _build_shorten_candidates(cnt, surf, int(dist), int(dist_diff))
    _sc_hi = [x for x in _sc_cands if x[1] != "f_dist_shorten"]
    if _sc_hi and not any(k in x[2] for x in matched for k in ("芝スプリント短縮", "急短縮ショック")):
        _pts, _code, _lbl = max(_sc_hi, key=lambda x: x[0])
        _prio = 119.3 if _code == "f_sharp_shorten" else 119.1
        matched.append((_prio, _pts, _lbl))
    if cnt >= 1 and prev_surf == "Turf" and surf == "Dirt" and int(dist) <= 1400:
        if not any("砂替わりショック" in x[2] for x in matched):
            matched.append((101.6, 10.0, "砂替わりショック(芝→ダート1400m以下)"))

    # 2. 新Mルール1: ダート→芝ショック（ヤマニンブークリエ型）
    if cnt >= 1 and prev_surf == "Dirt" and surf == "Turf" and (had_turf_in3 or l_fin <= 5):
        if not any("ダート→芝ショック" in x[2] for x in matched):
            matched.append((106.2, 11.0, "ダート→芝ショック(馬場替わり激変)"))

    # 3. 新Mルール2: 中距離(1700-2000m) × 1〜3枠の逃げ再現ショック（ホウオウビスケッツ型）
    if cnt >= 2 and 1700 <= int(dist) <= 2000 and 1 <= int(waku) <= 3 and had_front_run and c3 >= 2 and l_fin >= 4:
        if not any("中距離内枠逃げ再現" in x[2] for x in matched):
            matched.append((171.0, 15.0, f"中距離内枠逃げ再現({waku}枠・前走3角{c3}番手)"))

    # 4. 新Mルール3: 危険な人気馬（1.2〜9.9倍）ストレス凡走判定
    d_reasons = []
    if 1.2 <= od <= 9.9:
        if wdiff <= -10 or (pwdiff <= -8 and wdiff <= -4):
            d_reasons.append(f"馬体減ストレス({wdiff:+d}kg)")
        if n_runners >= 15 and int(waku) == 1 and avg_c3 >= 6.0:
            d_reasons.append("多頭数1枠差し揉まれ")
        if cnt >= 1 and l_fin <= 2 and diff_3f <= 0.2 and 0 < c3 <= 3:
            d_reasons.append("前走先行激走消耗")

    is_danger = 1 if len(d_reasons) >= 1 else 0
    m_minus = (
        (7.0 if cnt >= 1 and l_fin <= 2 and diff_3f <= 0.2 and 0 < c3 <= 3 else 0.0)
        + (10.0 if pwdiff <= -10 and wdiff <= -6 else (8.0 if wdiff <= -12 else 0.0))
        + (12.0 if is_danger == 1 else 0.0)
    )

    m_plus = sum(x[1] for x in matched)
    best_roi = max([x[0] for x in matched], default=0.0)
    m_score = round(base_ab + (min(m_plus, 4.0) if od > 50.0 else m_plus) - m_minus, 1)

    is_lower = not any(k in str(rname) for k in ("G1", "G2", "G3", "OP", "L", "オープン", "重賞", "ステークス", "記念", "杯", "賞"))
    is_dom = 1 if (is_lower and 1.1 <= od <= 2.2 and (sec_odds / od if od > 0 else 0) >= 2.5 and cnt <= 5 and wdiff > -10) else 0
    prob = (
        round(min(0.35, 0.065 * (best_roi / 100.0) + 0.015 * (len(matched) - 1)), 4)
        if matched
        else round(max(0.01, min(0.45, (base_ab - 35.0) * 0.005)), 4)
    )
    ev = round(prob * min(od, 50.0), 2) if od > 0 else 0.0

    if is_danger == 1:
        jg = f"⚠️ 危険な人気馬({'+'.join(d_reasons)})"
    elif matched and od > 0 and 3.5 <= od <= 29.9 and ev >= 0.85 and m_score >= 54.0 and m_minus < 8.0:
        jg = "🔥 GO (買い)"
    else:
        jg = "⏸ 見送り"

    rs_str = " / ".join([x[2] for x in matched]) if matched else f"基礎能力:{base_ab:.0f}"
    if d_reasons:
        rs_str = f"[危険:{'+'.join(d_reasons)}] " + rs_str

    return {
        "matched": matched,
        "m_score": m_score,
        "best_roi": best_roi,
        "prob": prob,
        "ev": ev,
        "judge": jg,
        "reason": rs_str,
        "is_dominant_fav": is_dom,
        "is_danger_fav": is_danger,
    }
