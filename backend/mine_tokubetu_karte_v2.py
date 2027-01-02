def weight_band_8(w):
    try:
        v = float(w)
    except Exception:
        return "不明"
    if v != v or v <= 0:
        return "不明"
    if v < 400: return "〜399kg"
    if v < 420: return "400-419kg"
    if v < 440: return "420-439kg"
    if v < 460: return "440-459kg"
    if v < 480: return "460-479kg"
    if v < 500: return "480-499kg"
    if v < 520: return "500-519kg"
    return "520kg〜"

import duckdb
import json
import pathlib
import re
import pandas as pd
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DB_PATH = str(Path(__file__).resolve().parent / "data" / "keiba.duckdb")
OUT_DIR = pathlib.Path(r"frontend\public\data\karte")
OUT_DIR.mkdir(parents=True, exist_ok=True)

con = duckdb.connect(DB_PATH, read_only=True)

h_cols = [r[0] for r in con.execute("DESCRIBE horse_full_results").fetchall()]
kinryo_col = next((c for c in ("kinryo", "carried_weight", "impost", "weight_carried") if c in h_cols), None)


def c4_band(c4) -> str:
    try:
        v = int(float(c4))
    except Exception:
        return "不明"
    if v <= 0: return "不明"
    if v == 1: return "1番手"
    if v <= 4: return "2〜4番手"
    if v <= 9: return "5〜9番手"
    return "10番手以降"

def normalize_rote_name(race_name: str, grade: str, jyoken: str) -> str:
    rn = str(race_name or "").strip()
    g = str(grade or "").strip()
    j = str(jyoken or "").strip()
    if g in ("A", "B", "C") and rn:
        return rn
    j_pad = j.zfill(3) if j.isdigit() else j
    if "新馬" in rn or "Newcomer" in rn or "Maiden" not in rn and ("5R" in rn or "6R" in rn) and any(k in rn for k in ("Hanshin", "Tokyo", "Nakayama", "Kyoto", "Chukyo", "Kokura", "Niigata", "Sapporo", "Hakodate", "Fukushima")):
        if j_pad in ("701", "702") or "5R" in rn or "6R" in rn:
            return "新馬"
    if "新馬" in rn or j_pad in ("701", "702"):
        return "新馬"
    if "未勝利" in rn or "Maiden" in rn or j_pad in ("703", "704"):
        return "未勝利"
    # 特別戦ではない条件戦の英語表記 (例: Tokyo 1R〜4R など) もクラスでまとめる
    if any(k in rn for k in ("Hanshin", "Tokyo", "Nakayama", "Kyoto", "Chukyo", "Kokura", "Niigata", "Sapporo", "Hakodate", "Fukushima")) and rn.endswith("R"):
        if j_pad in ("005",):
            return "1勝クラス"
        if j_pad in ("010",):
            return "2勝クラス"
        if j_pad in ("016",):
            return "3勝クラス"
        return "未勝利"
    if "1勝" in rn or "１勝" in rn or "500万" in rn or j == "005":
        return "1勝クラス"
    if "2勝" in rn or "２勝" in rn or "1000万" in rn or j == "010":
        return "2勝クラス"
    if "3勝" in rn or "３勝" in rn or "1600万" in rn or j == "016":
        return "3勝クラス"
    if rn:
        return rn
    return grade_label(g, j)

def dist_from_laps_json(raw):
    if raw is None: return 0
    try:
        arr = json.loads(raw) if isinstance(raw, str) else list(raw)
        vals = [float(x) for x in arr if float(x) > 0]
        if not vals: return 0
        return (100 + (len(vals) - 1) * 200) if vals[0] < 9.5 else len(vals) * 200
    except Exception:
        return 0

def extract_age(sex_age: str) -> str:
    m = re.search(r"(\d+)", str(sex_age or ""))
    if not m: return "不明"
    a = int(m.group(1))
    return f"{a}歳" if a <= 5 else "6歳+"

def extract_sex(sex_age: str) -> str:
    s = str(sex_age or "")
    if "牝" in s: return "牝"
    if "牡" in s: return "牡"
    if "セ" in s or "騸" in s: return "セ"
    return "不明"

def kinryo_band(val):
    try: v = float(val)
    except Exception: return "不明"
    if v <= 0: return "不明"
    if v < 54: return "~53.5kg"
    if v < 56: return "54-55.5kg"
    if v < 58: return "56-57.5kg"
    return "58kg~"

def kinryo_diff_label(curr, prev):
    try: c, p = float(curr), float(prev)
    except Exception: return "不明"
    if c <= 0 or p <= 0: return "不明"
    d = c - p
    if d == 0: return "同斤量"
    return f"増(+{d:.1f})" if d > 0 else f"減({d:.1f})"

def style_from_c4(c4):
    try: v = int(c4)
    except Exception: return "不明"
    if v <= 0: return "不明"
    return "逃" if v == 1 else ("先" if v <= 4 else ("差" if v <= 9 else "追"))

def pop_band(pop):
    try: p = int(pop)
    except Exception: return "不明"
    if p <= 0: return "不明"
    return "1-3人気" if p <= 3 else ("4-6人気" if p <= 6 else ("7-9人気" if p <= 9 else "10人気~"))

def grade_label(g, jyoken):
    g = str(g or "").strip()
    if g == "A": return "G1"
    if g == "B": return "G2"
    if g == "C": return "G3"
    if g in ("D", "E"): return "OP/L"
    j = str(jyoken or "")
    return "3勝" if ("16" in j or "3勝" in j) else "条件/他"

def fin_band(f):
    try: v = int(f)
    except Exception: return "不明"
    if v <= 0: return "不明"
    return "1-3着" if v <= 3 else ("4-6着" if v <= 6 else "7着~")

def is_non_konkan(dist: int) -> bool:
    return dist in (1400, 1800, 2200, 2500)

def dist_change_label(prev_dist, target_dist):
    try: pd_v, td_v = int(prev_dist), int(target_dist)
    except Exception: return "不明"
    if pd_v <= 0 or td_v <= 0: return "不明"
    diff = td_v - pd_v
    if diff == 0: return "同距離"
    if diff >= 400: return "延長(400m~)"
    if diff > 0: return "延長(100-300m)"
    return "短縮(400m~)" if diff <= -400 else "短縮(100-300m)"

def parse_place_payout_map(raw_val) -> dict:
    res = {}
    if raw_val is None: return res
    s = str(raw_val).strip()
    if not s: return res
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            vals = [float(v) for v in obj.values() if str(v).replace(".", "").isdigit()]
            if len(vals) >= 3: return {1: vals[0], 2: vals[1], 3: vals[2]}
        elif isinstance(obj, list):
            for i, v in enumerate([float(v) for v in obj if str(v).replace(".", "").isdigit()][:3], start=1):
                res[i] = v
            if res: return res
    except Exception:
        pass
    pays = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", s) if float(x.replace(",", "")) >= 100]
    for i, v in enumerate(pays[:3], start=1):
        res[i] = v
    return res

def build_record_str(c1, c2, c3, out):
    return f"{int(c1)}-{int(c2)}-{int(c3)}-{int(out)}"

def safe_key(race_name: str) -> str:
    if race_name == "有馬記念": return "arima_kinen"
    if race_name == "ホープフルステークス": return "hopeful_s"
    cleaned = re.sub(r'[\\/:*?"<>|\s ]+', "_", race_name.strip())
    return f"g_{cleaned}"

def build_karte_json(exact_name: str, max_years: int = 10):
    q_races = f"""
        SELECT r.race_id, r.race_name, r.grade, r.baba, r.laps_json, r.front_3f, r.front_5f, r.back_5f, r.back_3f, p.place_pay
        FROM race_lap_details r
        LEFT JOIN race_payouts p ON r.race_id = p.race_id
        WHERE r.race_name = '{exact_name}'
          AND r.grade IN ('A', 'B', 'C')
        ORDER BY r.race_id DESC
        LIMIT {max_years}
    """
    df_r = con.execute(q_races).df()
    if df_r.empty: return None

    dists = [dist_from_laps_json(x) for x in df_r["laps_json"]]
    dists = [d for d in dists if d > 0]
    target_dist = int(pd.Series(dists).mode().iloc[0]) if dists else 0

    place_map_by_race = {str(rr["race_id"]): parse_place_payout_map(rr["place_pay"]) for _, rr in df_r.iterrows()}
    rids = df_r["race_id"].astype(str).tolist()
    rids_sql = "(" + ",".join(f"'{x}'" for x in rids) + ")"

    v = df_r[(df_r["front_5f"] > 0) & (df_r["back_5f"] > 0)]
    lap_info = {}
    if not v.empty:
        f5, b5 = float(v["front_5f"].mean()), float(v["back_5f"].mean())
        f3, b3 = float(v["front_3f"].mean()), float(v["back_3f"].mean())
        d5, d3 = b5 - f5, b3 - f3
        if target_dist >= 1800:
            wave = "後傾ロンスパ型" if (d5 <= -0.5 and abs(d3) < 0.6) else ("後傾瞬発型" if d5 <= -0.5 else ("前傾消耗型" if d5 >= 0.5 else "一貫持続型"))
        else:
            wave = "前傾消耗型" if d3 >= 0.6 else ("後傾瞬発型" if d3 <= -0.6 else "一貫持続型")
        lap_info = {
            "wave": wave,
            "front_5f": round(f5, 2), "back_5f": round(b5, 2), "diff_5f": round(d5, 2),
            "front_3f": round(f3, 2), "back_3f": round(b3, 2), "diff_3f": round(d3, 2),
        }

    sel_kin = f"h.{kinryo_col} AS raw_kinryo" if kinryo_col else "NULL AS raw_kinryo"
    q_res = f"""
        SELECT
            h.race_id, SUBSTR(h.race_id, 1, 4)::INT AS year,
            h.horse_id_10, h.horse_name, h.sex_age, h.finish_pos,
            h.c4, h.odds, h.popularity, {sel_kin},
            p.sire, p.bms
        FROM horse_full_results h
        LEFT JOIN horse_pedigree p ON h.horse_id_10 = p.horse_id_10
        WHERE h.race_id IN {rids_sql} AND h.finish_pos > 0
    """
    df = con.execute(q_res).df()
    if df.empty: return None

    hids = df["horse_id_10"].dropna().astype(str).unique().tolist()
    hids_sql = "(" + ",".join(f"'{x}'" for x in hids) + ")"

    sel_kin_h = f"h.{kinryo_col} AS prev_kinryo" if kinryo_col else "NULL AS prev_kinryo"
    q_hist = f"""
        SELECT
            h.horse_id_10, h.race_id, SUBSTR(h.race_id, 9, 2) AS jyo_cd,
            h.finish_pos, h.c4, {sel_kin_h}, l.grade, l.jyoken, l.race_name, l.laps_json
        FROM horse_full_results h
        LEFT JOIN race_lap_details l ON h.race_id = l.race_id
        WHERE h.horse_id_10 IN {hids_sql} AND h.finish_pos > 0
        ORDER BY h.horse_id_10, h.race_id
    """
    df_h = con.execute(q_hist).df()
    df_h["g_lbl"] = [grade_label(g, j) for g, j in zip(df_h["grade"], df_h["jyoken"])]
    df_h["style"] = df_h["c4"].apply(style_from_c4)
    df_h["c4_b"] = df_h["c4"].apply(c4_band)
    df_h["rote_name"] = [normalize_rote_name(rn, g, j) for rn, g, j in zip(df_h["race_name"], df_h["grade"], df_h["jyoken"])]
    try:
        df_w = con.execute("SELECT race_id, horse_id_10, weight FROM horse_weights_history").df()
        df_h = df_h.merge(df_w, on=["race_id", "horse_id_10"], how="left")
    except Exception:
        df_h["weight"] = None
    ODD_DIST_FIX = {
        "アルゼンチン共和国杯": 2500, "目黒記念": 2500, "日経賞": 2500,
        "ステイヤーズステークス": 3600, "有馬記念": 2500,
    }
    def _fix_prev_dist(rn, lj):
        rns = str(rn or "").strip()
        for k, v in ODD_DIST_FIX.items():
            if k in rns:
                return v
        return dist_from_laps_json(lj)
    df_h["prev_dist"] = [_fix_prev_dist(rn, lj) for rn, lj in zip(df_h["race_name"], df_h["laps_json"])]
    hist_by_horse = {hid: grp.reset_index(drop=True) for hid, grp in df_h.groupby("horse_id_10")}

    link_top2_stats = defaultdict(lambda: {"c1": 0, "c2": 0, "c3": 0, "out": 0, "w_ret": 0.0, "p_ret": 0.0, "grade": ""})

    rows_ext = []
    for _, r in df.iterrows():
        hid, rid = str(r["horse_id_10"]), str(r["race_id"])
        fin = int(r["finish_pos"])
        target_jyo = rid[8:10]
        c1, c2, c3, cout = int(fin == 1), int(fin == 2), int(fin == 3), int(fin >= 4)
        w_ret = float(r["odds"] or 0) * 100 if fin == 1 else 0.0
        pmap = place_map_by_race.get(rid, {})
        p_ret = float(pmap.get(fin, max(110.0, float(r["odds"] or 0) * 28.0))) if fin in (1, 2, 3) else 0.0

        sex_lbl = extract_sex(r["sex_age"])
        k_band = kinryo_band(r["raw_kinryo"]) if kinryo_col else "不明"
        k_diff = "不明"

        grp = hist_by_horse.get(hid)
        p1_g, p1_fin, p1_st, p1_c4b, p1_dist_chg, p1_rname = "初/不明", "不明", "不明", "不明", "不明", "不明"
        p2_g, p2_st, p2_rname = "初/不明", "不明", "不明"
        same_jyo_top2 = "同競馬場経験 なし"
        if grp is not None:
            past = grp[grp["race_id"] < rid]
            if len(past) >= 1:
                p1 = past.iloc[-1]
                p1_g, p1_fin, p1_st, p1_c4b = p1["g_lbl"], fin_band(p1["finish_pos"]), p1["style"], p1["c4_b"]
                p1_dist_chg = dist_change_label(p1["prev_dist"], target_dist)
                rn1 = str(p1["rote_name"] or "").strip()
                if rn1: p1_rname = rn1
                if kinryo_col:
                    k_diff = kinryo_diff_label(r["raw_kinryo"], p1["prev_kinryo"])
            if len(past) >= 2:
                p2 = past.iloc[-2]
                p2_g, p2_st = p2["g_lbl"], p2["style"]
                rn2 = str(p2["rote_name"] or "").strip()
                if rn2: p2_rname = rn2
            if ((past["jyo_cd"] == target_jyo) & (past["finish_pos"] <= 2)).any():
                same_jyo_top2 = "同競馬場経験 あり"

            graded_past = past[past["grade"].isin(["A", "B", "C"]) & past["race_name"].notna()]
            seen_top2 = {}
            for _, pr in graded_past.iterrows():
                rn = str(pr["race_name"]).strip()
                if not rn or rn == exact_name: continue
                if pr["finish_pos"] <= 2: seen_top2[rn] = pr["g_lbl"]
            for rn, gl in seen_top2.items():
                st = link_top2_stats[rn]
                st["c1"] += c1; st["c2"] += c2; st["c3"] += c3; st["out"] += cout
                st["w_ret"] += w_ret; st["p_ret"] += p_ret; st["grade"] = gl

        rows_ext.append({
            **r.to_dict(),
            "age": extract_age(r["sex_age"]),
            "sex": sex_lbl,
            "k_band": k_band,
            "k_diff": k_diff,
            "style": style_from_c4(r["c4"]),
            "c4_b": c4_band(r["c4"]),
            "dist_chg": p1_dist_chg,
            "dist_major": ("同距離" if "同距離" in str(p1_dist_chg) else ("短縮" if "短縮" in str(p1_dist_chg) else ("延長" if "延長" in str(p1_dist_chg) else "不明"))),
            "pop_band": pop_band(r["popularity"]),
            "weight_band": weight_band_8(r.get("weight") if hasattr(r, "get") else (r["weight"] if "weight" in r.index else None)),
            "p1_weight_band": weight_band_8(locals()["p1"]["weight"] if ("p1" in locals() and locals()["p1"] is not None and "weight" in locals()["p1"].index) else None),
            "pop_single": (f"{int(r['popularity'])}人気" if (r["popularity"] is not None and str(r["popularity"]).replace(".0","").isdigit() and 1 <= int(float(r["popularity"])) <= 9) else ("10人気～" if (r["popularity"] is not None and str(r["popularity"]).replace(".0","").isdigit() and int(float(r["popularity"])) >= 10) else "不明")),
            "p1_g": p1_g, "p1_fin": p1_fin, "p1_st": p1_st, "p1_c4b": p1_c4b,
            "p2_g": p2_g, "p2_st": p2_st,
            "p1_rname": p1_rname,
            "p2_rname": p2_rname,
            "rname_flow": f"{p2_rname} → {p1_rname}" if (p1_rname != "不明" and p2_rname != "不明") else "不明",
            "style_flow": f"{p2_st}→{p1_st}",
            "same_jyo_top2": same_jyo_top2,
            "c1": c1, "c2": c2, "c3": c3, "cout": cout,
            "is_win": c1, "is_top3": c1 + c2 + c3,
            "win_ret": w_ret, "place_ret": p_ret,
        })

    d = pd.DataFrame(rows_ext)

    linked_races = []
    for rn, st in link_top2_stats.items():
        n = st["c1"] + st["c2"] + st["c3"] + st["out"]
        if n < 2: continue
        t3_rate = round((st["c1"] + st["c2"] + st["c3"]) / n * 100, 1)
        w_roi = round(st["w_ret"] / (n * 100) * 100, 1)
        p_roi = round(st["p_ret"] / (n * 100) * 100, 1)
        if t3_rate >= 25.0 or w_roi >= 80.0 or p_roi >= 80.0 or st["c1"] + st["c2"] + st["c3"] >= 3:
            linked_races.append({
                "label": f"{rn}({st['grade']}) 連対経験",
                "record": build_record_str(st["c1"], st["c2"], st["c3"], st["out"]),
                "n": n, "win": st["c1"], "top3": st["c1"] + st["c2"] + st["c3"],
                "top3_rate": t3_rate, "win_roi": w_roi, "place_roi": p_roi,
            })
    _MAJOR_G1_KW = ("東京優駿", "日本ダービー", "皐月賞", "菊花賞", "桜花賞", "優駿牝馬", "オークス", "秋華賞", "天皇賞", "有馬記念", "ジャパンカップ", "宝塚記念", "安田記念", "マイルＣＳ", "マイルチャンピオンシップ")
    linked_races.sort(key=lambda x: (
        0 if (any(k in str(x.get("label", "")) for k in _MAJOR_G1_KW) and x.get("n", 0) >= 2) else 1,
        0 if (x.get("win_roi", 0) >= 100 or x.get("place_roi", 0) >= 100) else 1,
        -(x.get("top3", 0) if "top3" in x else x.get("n", 0)),
        -x["place_roi"],
        -x["win_roi"],
    ))
    linked_races = linked_races[:12]

    def agg_base(cols, min_n=1, drop_unknown=False):
        dd = d
        if drop_unknown:
            for c in cols:
                dd = dd[dd[c] != "不明"]
        if dd.empty: return pd.DataFrame()
        g = dd.groupby(cols).agg(
            n=("finish_pos", "count"), c1=("c1", "sum"), c2=("c2", "sum"), c3=("c3", "sum"), cout=("cout", "sum"),
            top3=("is_top3", "sum"), top3_rate=("is_top3", lambda s: round(s.mean() * 100, 1)),
            win_roi=("win_ret", lambda s: round(s.sum() / (len(s) * 100) * 100, 1)),
            place_roi=("place_ret", lambda s: round(s.sum() / (len(s) * 100) * 100, 1)),
        ).reset_index()
        return g[g["n"] >= min_n]

    def pick_examples(sub_df, mode="good", limit=5):
        if sub_df.empty:
            return []
        tmp = sub_df.copy()
        tmp["_pop"] = pd.to_numeric(tmp["popularity"], errors="coerce").fillna(99).astype(int)
        tmp["_fin"] = pd.to_numeric(tmp["finish_pos"], errors="coerce").fillna(99).astype(int)
        if mode == "danger":
            # 4着以下を優先し、その中でも人気上位（裏切り度が高い順）
            tmp["_miss"] = (tmp["_fin"] >= 4).astype(int)
            tmp = tmp.sort_values(["_miss", "_pop", "_fin"], ascending=[False, True, True])
        else:
            # 1〜3着を優先し、着順が良い順 → 人気薄（穴馬）優先
            tmp["_hit"] = (tmp["_fin"] <= 3).astype(int)
            tmp = tmp.sort_values(["_hit", "_fin", "_pop"], ascending=[False, True, False])
        out = []
        seen = set()
        for _, er in tmp.iterrows():
            hn = str(er.get("horse_name") or "").strip()
            if not hn or hn in seen:
                continue
            seen.add(hn)
            pop_s = f"{int(er['_pop'])}人" if er["_pop"] < 99 else "-"
            fin_s = f"{int(er['_fin'])}着" if er["_fin"] < 99 else "-"
            out.append(f"{hn}({pop_s}{fin_s})")
            if len(out) >= limit:
                break
        return out

    def to_list(g, cols):
        res = []
        for _, row in g.iterrows():
            mask = pd.Series(True, index=d.index)
            for c in cols:
                mask &= (d[c] == row[c])
            sub = d[mask]
            res.append({
                "label": " × ".join(str(row[c]) for c in cols),
                "record": build_record_str(row["c1"], row["c2"], row["c3"], row["cout"]),
                "n": int(row["n"]), "win": int(row["c1"]), "top3": int(row["top3"]),
                "top3_rate": float(row["top3_rate"]), "win_roi": float(row["win_roi"]), "place_roi": float(row["place_roi"]),
                "examples": pick_examples(sub, mode="good", limit=5),
                "examples_danger": pick_examples(sub, mode="danger", limit=5),
            })
        return res

    def agg_rows(cols, min_n=4, top=12, drop_unknown=False):
        g = agg_base(cols, min_n=min_n, drop_unknown=drop_unknown)
        if g.empty: return []
        return to_list(g.sort_values(["place_roi", "win_roi"], ascending=False).head(top), cols)

    def agg_top_bottom_by_win(col, min_n=1, k=5):
        """勝利数（c1）上位k件 ＋ 下位k件（隠し用）を返す"""
        g = agg_base([col], min_n=min_n, drop_unknown=True)
        if g.empty: return [], []
        top_g = g.sort_values(["c1", "top3", "n"], ascending=[False, False, False]).head(k)
        bot_g = g.sort_values(["c1", "top3", "n"], ascending=[True, True, False]).head(k)
        return to_list(top_g, [col]), to_list(bot_g, [col])

    p1_top, p1_bot = agg_top_bottom_by_win("p1_rname", min_n=1, k=10)
    p2_top, p2_bot = agg_top_bottom_by_win("p2_rname", min_n=1, k=10)
    rf_top, rf_bot = agg_top_bottom_by_win("rname_flow", min_n=1, k=10)

    cat_summary_rows = agg_rows(["p1_g"], min_n=1, top=12, drop_unknown=True)
    dist_major_rows = agg_rows(["dist_major"], min_n=1, top=5, drop_unknown=True)
    dist_rows = agg_rows(["dist_chg"], min_n=1, top=8, drop_unknown=True)
    dist_c4_rows = agg_rows(["dist_chg", "p1_c4b"], min_n=1, top=20, drop_unknown=True)
    pop_summary_rows = agg_rows(["pop_single"], min_n=1, top=12, drop_unknown=True)

    if kinryo_col:
        kinryo_rows = agg_rows(["k_band", "sex", "k_diff"], min_n=3, top=16, drop_unknown=True)
        kinryo_note = "斤量帯 × 性別 × 前走からの斤量増減クロス集計"
    else:
        kinryo_rows = agg_rows(["sex"], min_n=1, top=6, drop_unknown=True)
        kinryo_note = "性別（牡/牝/セ）を表示中 ※過去10年の斤量データはDuckDB未収録のため取込待ち"

    # 現役騎手（2025年以降に騎乗実績あり）＆ 継続騎乗 / 乗替 判定
    try:
        active_j_df = con.execute("""
            SELECT DISTINCT jockey FROM horse_full_results
            WHERE CAST(SUBSTR(race_id, 1, 4) AS INT) >= 2025
              AND jockey IS NOT NULL AND TRIM(jockey) <> ''
        """).df()
        active_jockeys = set(active_j_df["jockey"].astype(str).str.strip().tolist())
    except Exception:
        active_jockeys = set()

    # horse_full_results から各馬の全出走履歴の「1つ前のレースの騎手」を取得
    prev_j_map = {}
    try:
        hids_cur = list(set(d["horse_id_10"].dropna().astype(str).tolist()))
        if hids_cur:
            ph_h = ",".join(["?"] * len(hids_cur))
            hist_j = con.execute(
                f"""SELECT horse_id_10, race_id, jockey
                    FROM horse_full_results
                    WHERE horse_id_10 IN ({ph_h})
                      AND jockey IS NOT NULL AND TRIM(jockey) <> ''
                    ORDER BY horse_id_10, race_id""",
                hids_cur
            ).df()
            for hid, grp in hist_j.groupby("horse_id_10"):
                rids_g = grp["race_id"].astype(str).tolist()
                jks_g = grp["jockey"].astype(str).str.strip().tolist()
                for idx_g in range(1, len(rids_g)):
                    prev_j_map[(str(hid), rids_g[idx_g])] = jks_g[idx_g - 1]
    except Exception as _epj:
        print("[WARN] prev_j_map error:", _epj)

    def _j_chg(row):
        cur = str(row.get("jockey") or "").strip()
        prv = str(prev_j_map.get((str(row["horse_id_10"]), str(row["race_id"])), "")).strip()
        if not cur or not prv or prv in ("None", "nan"):
            return "不明"
        return "継続騎乗" if cur == prv else "乗替"

    # d に jockey 列が無い場合、horse_full_results から (race_id, horse_id_10) で補完
    if "jockey" not in d.columns or d["jockey"].dropna().astype(str).str.strip().eq("").all():
        try:
            rids_j = list(set(d["race_id"].astype(str).tolist()))
            if rids_j:
                ph_j = ",".join(["?"] * len(rids_j))
                jf_df = con.execute(
                    f"SELECT race_id, horse_id_10, jockey FROM horse_full_results WHERE race_id IN ({ph_j}) AND jockey IS NOT NULL AND TRIM(jockey) <> ''",
                    rids_j
                ).df()
                if not jf_df.empty:
                    jf_df["race_id"] = jf_df["race_id"].astype(str)
                    jf_df["horse_id_10"] = jf_df["horse_id_10"].astype(str)
                    jf_sub = jf_df.drop_duplicates(["race_id", "horse_id_10"])
                    d["_rid_j"] = d["race_id"].astype(str)
                    d["_hid_j"] = d["horse_id_10"].astype(str)
                    d = d.merge(jf_sub, left_on=["_rid_j", "_hid_j"], right_on=["race_id", "horse_id_10"], how="left", suffixes=("", "_jf"))
                    if "jockey_jf" in d.columns:
                        d["jockey"] = d["jockey"].fillna(d["jockey_jf"]) if "jockey" in d.columns else d["jockey_jf"]
        except Exception as _ej:
            print("[WARN] jockey補完失敗:", _ej)

    if "jockey" in d.columns:
        d["jockey_change"] = d.apply(_j_chg, axis=1)
        if active_jockeys:
            d["jockey_active"] = d["jockey"].astype(str).str.strip().apply(
                lambda x: x if x in active_jockeys else "不明"
            )
        else:
            d["jockey_active"] = d["jockey"].astype(str).str.strip()
    else:
        d["jockey_change"] = "不明"
        d["jockey_active"] = "不明"

    # bracket_num / horse_num が d に無い場合は race_entries から補完
    if "bracket_num" not in d.columns or "horse_num" not in d.columns:
        try:
            rids_in_d = list(set(d["race_id"].astype(str).tolist()))
            if rids_in_d:
                ph = ",".join(["?"] * len(rids_in_d))
                re_df = con.execute(
                    f"SELECT race_id, horse_id_10 AS horse_id, bracket_num, horse_num FROM horse_waku_history WHERE race_id IN ({ph})",
                    rids_in_d
                ).df()
                if not re_df.empty:
                    import re as _re
                    re_df["horse_id_10"] = re_df["horse_id"].astype(str).apply(
                        lambda s: (_re.search(r"(\d{10})", s).group(1) if _re.search(r"(\d{10})", s) else "")
                    )
                    re_df["race_id"] = re_df["race_id"].astype(str)
                    re_sub = re_df[["race_id", "horse_id_10", "bracket_num", "horse_num"]].drop_duplicates(["race_id", "horse_id_10"])
                    d["race_id_s"] = d["race_id"].astype(str)
                    d["horse_id_10_s"] = d["horse_id_10"].astype(str)
                    d = d.merge(re_sub, left_on=["race_id_s", "horse_id_10_s"], right_on=["race_id", "horse_id_10"], how="left", suffixes=("", "_re"))
                    if "bracket_num_re" in d.columns:
                        d["bracket_num"] = d["bracket_num"].fillna(d["bracket_num_re"])
                    if "horse_num_re" in d.columns:
                        d["horse_num"] = d["horse_num"].fillna(d["horse_num_re"])
        except Exception:
            pass

    if "bracket_num" in d.columns:
        d["bracket_num"] = d["bracket_num"].apply(lambda x: f"{int(x)}枠" if str(x).replace(".0","").isdigit() and int(float(x)) > 0 else "不明")
    if "horse_num" in d.columns:
        d["horse_num"] = d["horse_num"].apply(lambda x: f"{int(x)}番" if str(x).replace(".0","").isdigit() and int(float(x)) > 0 else "不明")

    def _safe_agg(cols, min_n=1, top=999, drop_unknown=True):
        if any(c not in d.columns for c in cols):
            return []
        try:
            return agg_rows(cols, min_n=min_n, top=top, drop_unknown=drop_unknown)
        except Exception:
            return []

    _j_all = _safe_agg(["jockey_active"], min_n=1, top=999, drop_unknown=True)
    _jc_rows = _safe_agg(["jockey_change"], min_n=1, top=10, drop_unknown=True)
    _w_rows = _safe_agg(["bracket_num"], min_n=1, top=8, drop_unknown=True)
    _h_rows = _safe_agg(["horse_num"], min_n=1, top=18, drop_unknown=True)

    sections = {
        "1_category_stress": {"title": "① カテゴリー＆ストレス（前走格 × 前走着順）", "point": "格上挑戦か同格か、前走大敗からの巻き返しが可能かを見る。", "status": "ok", "summary_rows": cat_summary_rows, "rows": agg_rows(["p1_g", "p1_fin"], 4, 12)},
        "2_distance_konkan": {"title": "② 距離適性＆根幹・非根幹（延長/同距離/短縮 × 前走4角位置）", "point": "距離変更と前走の勝負どころ（4角位置）の相性を確認する。", "status": "ok", "note": f"対象距離 {target_dist}m（{'非根幹' if is_non_konkan(target_dist) else '根幹'}）｜前走4角（1/2〜4/5〜9/10以降）クロス付き", "rows": dist_c4_rows if dist_c4_rows else dist_rows, "summary_rows": dist_major_rows, "detail_summary_rows": dist_rows},
        "3_lap_profile": {"title": "③ ラップ適性（5F＋3F二段判定）", "point": "前後半のバランスから持続力戦か瞬発力戦か、レースの性格を掴む。", "status": "ok", "summary": lap_info, "rows": []},
        "4_experience_link": {"title": "④ 経験リンク（個別重賞の連対実績 ＋ 同競馬場経験 あり/なし）", "point": "コース特有の坂・コーナー適性が問われる舞台か判定する。", "status": "ok", "note": "同競馬場での連対経験の有無と個別重賞リンクを表示", "linked_races": linked_races, "rows": agg_rows(["same_jyo_top2"], 1, 5)},
        "5_waku_style": {"title": "⑤ 枠順 × 脚質 × 4角位置取り", "point": "実戦で4角どの位置にいれば勝負になるかの勝ちパターンを特定する。", "status": "ok", "note": "脚質 × 4角位置取りを表示中 ※過去10年の枠番はDuckDB未収録のため取込待ち", "rows": agg_rows(["style", "c4_b"], 3, 12, drop_unknown=True)},
        "6_pop_age": {"title": "⑥ 人気帯 × 馬齢（クロス）", "point": "1〜9人気と10人気～の着順内訳・回収率と、馬齢帯の答え合わせ。", "status": "ok", "summary_rows": pop_summary_rows, "rows": agg_rows(["pop_band", "age"], 4, 12)},
        "7_style_transition": {"title": "⑦ 脚質別推移（前々走 → 前走）", "point": "位置取りの変化（先行化・控えて差し化）のローテ傾向を把握。", "status": "ok", "rows": agg_rows(["style_flow"], 5, 10)},
        "8_rote_p1": {"title": "⑧-1 ローテ：前走（新馬・未勝利・条件戦集約／勝利数上位5）", "point": "条件戦をクラス単位に集約して母数を確保。王道ステップを特定。", "status": "ok", "rows": p1_top, "hidden_rows": p1_bot},
        "8_rote_p2": {"title": "⑧-2 ローテ：前々走（クラス集約／勝利数上位5）", "point": "2走前にどの格・レースを使っていた馬が勝ち切るか確認。", "status": "ok", "rows": p2_top, "hidden_rows": p2_bot},
        "8_rote_cross": {"title": "⑧-3 ローテ：前々走 × 前走クロス（勝利数上位5）", "point": "王道の2戦ローテ（ステップの組み合わせ）を一覧化。", "status": "ok", "rows": rf_top, "hidden_rows": rf_bot},
        "9_kinryo_sex": {"title": "⑨ 斤量（斤量帯 × 牡馬牝馬 × 前走比増減）", "point": "ハンデ・別定の負荷や性別差による有利不利を確認。", "status": "ok", "note": kinryo_note, "rows": kinryo_rows},
        "10_age_sex": {"title": "⑩ 馬齢 × 牡馬牝馬（クロス）", "point": "年齢の勢いか古馬の経験値か、性別とのクロスで見極める。", "status": "ok", "rows": agg_rows(["age", "sex"], 3, 16, drop_unknown=True)},
        "11_weight_dist": {"title": "⑪ 馬体重分布（20kgレンジ・8区分）", "point": "〜399kgから520kg〜まで8区分での好走傾向・回収率を確認。（展開で前走馬体重を表示）", "status": "ok", "rows": agg_rows(["weight_band"], 1, 10, drop_unknown=True), "hidden_rows": agg_rows(["p1_weight_band"], 1, 10, drop_unknown=True)},
        "pedigree_sire": (lambda _all: {"title": "血統：父 (sire)", "point": "上位10頭を表示。11位以降の下位は折りたたみで展開できます。", "status": "ok", "rows": _all[:10], "hidden_rows": _all[10:]})(agg_rows(["sire"], 1, 999, drop_unknown=True)),
        "pedigree_bms": (lambda _all: {"title": "血統：母父 (bms)", "point": "上位10頭を表示。11位以降の下位は折りたたみで展開できます。", "status": "ok", "rows": _all[:10], "hidden_rows": _all[10:]})(agg_rows(["bms"], 1, 999, drop_unknown=True)),
    }

    # [PATCH_11_WEIGHT_RANGE] horse_weights_history から当日馬体重(rows)と直前走馬体重(hidden_rows)を馬キー突合で集計
    try:
        wh_df = con.execute(
            "SELECT race_id, horse_id_10, weight FROM horse_weights_history WHERE weight BETWEEN 300 AND 700"
        ).df()
        if not wh_df.empty and not d.empty:
            wh_df["race_id"] = wh_df["race_id"].astype(str)
            wh_df["horse_id_10"] = wh_df["horse_id_10"].astype(str)
            wh_df["weight"] = wh_df["weight"].astype(int)

            # (race_id, horse_id_10) -> weight
            wt_cur_map = {
                (r.race_id, r.horse_id_10): int(r.weight)
                for r in wh_df.itertuples(index=False)
            }
            # horse_id_10 -> sorted list of (race_id, weight)
            by_horse = {}
            for r in wh_df.itertuples(index=False):
                by_horse.setdefault(r.horse_id_10, []).append((r.race_id, int(r.weight)))
            for hid in by_horse:
                by_horse[hid].sort(key=lambda x: x[0])

            def to_band(w):
                if w is None:
                    return None
                if w < 400:
                    return "~399kg"
                if w < 420:
                    return "400-419kg"
                if w < 440:
                    return "420-439kg"
                if w < 460:
                    return "440-459kg"
                if w < 480:
                    return "460-479kg"
                if w < 500:
                    return "480-499kg"
                if w < 520:
                    return "500-519kg"
                return "520kg~"

            def prev_weight_for(rid, hid):
                lst = by_horse.get(hid)
                if not lst:
                    return None
                # max race_id < rid
                lo, hi = 0, len(lst)
                while lo < hi:
                    mid = (lo + hi) // 2
                    if lst[mid][0] < rid:
                        lo = mid + 1
                    else:
                        hi = mid
                return lst[lo - 1][1] if lo > 0 else None

            cur_bands = []
            prev_bands = []
            for r in d.itertuples(index=False):
                rid = str(getattr(r, "race_id", ""))
                hid = str(getattr(r, "horse_id_10", ""))
                cw = wt_cur_map.get((rid, hid))
                pw = prev_weight_for(rid, hid)
                cur_bands.append(to_band(cw))
                prev_bands.append(to_band(pw))

            df_tmp = d.copy()
            df_tmp["cur_w_band"] = cur_bands
            df_tmp["prev_w_band"] = prev_bands

            def build_dist_rows(col_name, prefix=""):
                sub = df_tmp[df_tmp[col_name].notna()]
                if sub.empty:
                    return []
                order = ["~399kg","400-419kg","420-439kg","440-459kg","460-479kg","480-499kg","500-519kg","520kg~"]
                out_rows = []
                for b in order:
                    g = sub[sub[col_name] == b]
                    n = len(g)
                    if n == 0:
                        continue
                    fp = pd.to_numeric(g["finish_pos"], errors="coerce")
                    wins = int((fp == 1).sum())
                    top3 = int((fp <= 3).sum())
                    win_ret = float(g.loc[fp == 1, "win_pay"].sum()) if "win_pay" in g.columns else 0.0
                    plc_ret = float(g.loc[fp <= 3, "plc_pay"].sum()) if "plc_pay" in g.columns else 0.0
                    plc_only = max(top3 - wins, 0)
                    out_rows.append({
                        "label": f"{prefix}{b}",
                        "n": n,
                        "runs": n,
                        "win": wins,
                        "place": top3,
                        "wins": wins,
                        "top3": top3,
                        "record": f"{wins}-{plc_only}-{max(n - top3, 0)}",
                        "win_rate": round(wins / n * 100, 1),
                        "top3_rate": round(top3 / n * 100, 1),
                        "win_roi": round(win_ret / (n * 100) * 100, 1) if n else 0.0,
                        "place_roi": round(plc_ret / (n * 100) * 100, 1) if n else 0.0,
                        "plc_roi": round(plc_ret / (n * 100) * 100, 1) if n else 0.0,
                    })
                return out_rows

            cur_rows = build_dist_rows("cur_w_band", "")
            prev_rows = build_dist_rows("prev_w_band", "前走 ")
            target_sec = None
            if "sections" in locals() and isinstance(sections, dict) and isinstance(sections.get("11_weight_dist"), dict):
                target_sec = sections["11_weight_dist"]
            elif "karte" in locals() and isinstance(karte, dict) and isinstance(karte.get("11_weight_dist"), dict):
                target_sec = karte["11_weight_dist"]
            if target_sec is not None:
                if cur_rows:
                    target_sec["rows"] = cur_rows
                if prev_rows:
                    target_sec["hidden_rows"] = prev_rows
                target_sec["status"] = "ok" if (target_sec.get("rows") or target_sec.get("hidden_rows")) else "empty"
    except Exception as _e_wt:
        print(f"[WARN] PATCH_11_WEIGHT_RANGE: {_e_wt}")

    # ⑫-3 同コース（直近3年・現役騎手）＆ ⑫-4 同距離（直近3年・現役騎手）
    def _agg_jockey_from_df(jdf, top_k=10):
        if jdf is None or jdf.empty:
            return [], []
        tmp = jdf.copy()
        tmp["jockey"] = tmp["jockey"].astype(str).str.strip()
        if active_jockeys:
            tmp = tmp[tmp["jockey"].isin(active_jockeys)]
        tmp = tmp[tmp["jockey"] != ""]
        if tmp.empty:
            return [], []
        tmp["fp"] = pd.to_numeric(tmp["finish_pos"], errors="coerce")
        tmp = tmp.dropna(subset=["fp"])
        tmp["fp"] = tmp["fp"].astype(int)
        tmp["c1"] = (tmp["fp"] == 1).astype(int)
        tmp["c2"] = (tmp["fp"] == 2).astype(int)
        tmp["c3"] = (tmp["fp"] == 3).astype(int)
        tmp["cout"] = (tmp["fp"] >= 4).astype(int)
        tmp["is_top3"] = (tmp["fp"] <= 3).astype(int)
        tmp["odds_num"] = pd.to_numeric(tmp["odds"], errors="coerce").fillna(0.0)
        tmp["win_ret"] = tmp.apply(lambda r: r["odds_num"] * 100.0 if r["c1"] == 1 else 0.0, axis=1)
        # 複勝回収率の簡易推定（既存のwin_ret/place_retがあれば優先）
        tmp["place_ret"] = tmp["is_top3"] * 100.0

        g = tmp.groupby("jockey").agg(
            n=("fp", "count"),
            c1=("c1", "sum"),
            c2=("c2", "sum"),
            c3=("c3", "sum"),
            cout=("cout", "sum"),
            top3=("is_top3", "sum"),
            top3_rate=("is_top3", lambda s: round(s.mean() * 100, 1)),
            win_roi=("win_ret", lambda s: round(s.sum() / (len(s) * 100) * 100, 1)),
            place_roi=("place_ret", lambda s: round(s.sum() / (len(s) * 100) * 100, 1)),
        ).reset_index()
        g["win_rate"] = (g["c1"] / g["n"] * 100).round(1)
        g["quinella_rate"] = ((g["c1"] + g["c2"]) / g["n"] * 100).round(1)
        g = g.sort_values(["c1", "top3", "win_roi", "n"], ascending=[False, False, False, False])

        rows_out = []
        for _, r in g.iterrows():
            rows_out.append({
                "label": str(r["jockey"]),
                "n": int(r["n"]),
                "win": int(r["c1"]),
                "c1": int(r["c1"]),
                "c2": int(r["c2"]),
                "c3": int(r["c3"]),
                "cout": int(r["cout"]),
                "record": f"{int(r['c1'])}-{int(r['c2'])}-{int(r['c3'])}-{int(r['cout'])}",
                "win_rate": float(r["win_rate"]),
                "quinella_rate": float(r["quinella_rate"]),
                "top3_rate": float(r["top3_rate"]),
                "win_roi": float(r["win_roi"]),
                "place_roi": float(r["place_roi"]),
            })
        return rows_out[:top_k], rows_out[top_k:]

    _j_course_top, _j_course_bot = [], []
    _j_dist_top, _j_dist_bot = [], []
    try:
        rids_target = list(set(df_r["race_id"].astype(str).tolist()))
        jyo_code = rids_target[0][8:10] if rids_target and len(rids_target[0]) >= 10 else ""
        # 直近3年（2024年以降）の同距離・同コースを horse_full_results + race_lap_details(laps_json) から取得
        q_dist3y = """
            SELECT f.race_id, f.jockey, f.finish_pos, f.odds, l.laps_json
            FROM horse_full_results f
            JOIN race_lap_details l ON CAST(f.race_id AS VARCHAR) = CAST(l.race_id AS VARCHAR)
            WHERE CAST(SUBSTR(CAST(f.race_id AS VARCHAR), 1, 4) AS INT) >= 2024
              AND f.jockey IS NOT NULL AND TRIM(f.jockey) <> ''
              AND l.laps_json IS NOT NULL AND TRIM(l.laps_json) <> ''
        """
        df_all3 = con.execute(q_dist3y).df()
        def _dist_from_laps(s):
            try:
                arr = json.loads(s)
                if isinstance(arr, list) and len(arr) > 0:
                    # 端数ハロン（例: 有馬記念2500mの100m＋200m×12）を補正
                    first = float(arr[0])
                    if first < 9.5:
                        return (len(arr) - 1) * 200 + 100
                    return len(arr) * 200
            except Exception:
                pass
            return -1
        if not df_all3.empty:
            df_all3["_dist_est"] = df_all3["laps_json"].astype(str).apply(_dist_from_laps)
            df_d3 = df_all3[df_all3["_dist_est"] == int(target_dist)].copy()
        else:
            df_d3 = df_all3
        _j_dist_top, _j_dist_bot = _agg_jockey_from_df(df_d3, top_k=10)

        if jyo_code and not df_d3.empty:
            df_c3 = df_d3[df_d3["race_id"].astype(str).str.slice(8, 10) == jyo_code]
            _j_course_top, _j_course_bot = _agg_jockey_from_df(df_c3, top_k=10)
    except Exception as _ej3:
        print("[WARN] 同コース/同距離3年騎手集計エラー:", _ej3)

    sections["12_jockey_course"] = {
        "title": "⑫-3 騎手（同コース・直近3年・現役上位10位）",
        "point": "同競馬場・同距離の直近3年（2024年〜）における現役騎手成績。",
        "status": "ok",
        "rows": _j_course_top,
        "hidden_rows": _j_course_bot,
    }
    sections["12_jockey_dist3y"] = {
        "title": "⑫-4 騎手（同距離・直近3年・現役上位10位）",
        "point": "同距離（全場）の直近3年（2024年〜）における現役騎手成績。",
        "status": "ok",
        "rows": _j_dist_top,
        "hidden_rows": _j_dist_bot,
    }

    sections["13_waku"] = {
        "title": "⑬ 枠番別成績（折りたたみに馬番別）",
        "point": "枠番1〜8別の成績を表示。馬番別（1〜18番）は折りたたみで展開。",
        "status": "ok",
        "rows": _w_rows,
        "hidden_rows": _h_rows,
    }

    win_picks, partner_picks, danger_picks = [], [], []
    for lr in linked_races[:2]:
        if lr["win_roi"] >= 100.0 or (lr["n"] >= 4 and lr["win"] / lr["n"] >= 0.2):
            win_picks.append({"section": "④ 経験リンク（個別重賞）", "tier": "win", **lr})
        else:
            partner_picks.append({"section": "④ 経験リンク（個別重賞）", "tier": "partner", **lr})

    for skey, sec in sections.items():
        if skey in ("3_lap_profile", "8_rote_p1", "8_rote_p2", "8_rote_cross"): continue
        for row in sec["rows"]:
            n = row["n"]
            win_rate = (row["win"] / n * 100.0) if n > 0 else 0.0
            if n >= 4 and (row["win_roi"] >= 100.0 or win_rate >= 20.0):
                win_picks.append({"section": sec["title"], "tier": "win", **row})
            elif n >= 4 and (row["place_roi"] >= 100.0 or row["top3_rate"] >= 35.0):
                partner_picks.append({"section": sec["title"], "tier": "partner", **row})
            if n >= 6 and (row["top3_rate"] <= 5.0 or row["place_roi"] < 45.0):
                danger_picks.append({"section": sec["title"], "tier": "danger", **row})

    win_picks.sort(key=lambda x: (-x["win_roi"], -x["win"]))
    partner_picks.sort(key=lambda x: (-x["place_roi"], -x["top3_rate"]))
    danger_picks.sort(key=lambda x: (x["place_roi"], -x["n"]))
    buy_picks = (win_picks[:3] + partner_picks[:3])
    fade_picks = danger_picks[:6]

    check_points = []
    if win_picks:
        wp = win_picks[0]
        check_points.append(f"【勝ち馬】{wp.get('section', '')}: {wp['label']}（単回{wp['win_roi']}% / {wp['record']}）" if wp.get('section') else f"【勝ち馬】{wp['label']}（単回{wp['win_roi']}% / {wp['record']}）")
    if partner_picks:
        pp = partner_picks[0]
        check_points.append(f"【相手】{pp.get('section', '')}: {pp['label']}（複回{pp['place_roi']}% / 複勝率{pp['top3_rate']}%）" if pp.get('section') else f"【相手】{pp['label']}（複回{pp['place_roi']}% / 複勝率{pp['top3_rate']}%）")
    if danger_picks:
        dp = danger_picks[0]
        check_points.append(f"【危険】{dp.get('section', '')}: {dp['label']}（複勝率{dp['top3_rate']}% / 複回{dp['place_roi']}%）" if dp.get('section') else f"【危険】{dp['label']}（複勝率{dp['top3_rate']}% / 複回{dp['place_roi']}%）")

    key = safe_key(exact_name)
    payload = {
        "key": key, "race_name": exact_name, "distance": target_dist,
        "is_non_konkan": is_non_konkan(target_dist), "sample_races": len(df_r),
        "years": f"{str(df_r['race_id'].min())[:4]}〜{str(df_r['race_id'].max())[:4]}",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "briefing": {"check_points": check_points},
        "highlights": {
            "win": win_picks[:6],
            "partner": partner_picks[:6],
            "danger": danger_picks[:6],
            "buy": buy_picks[:6],
            "fade": fade_picks[:6],
        },
        "sections": sections,
    }

    (OUT_DIR / f"{key}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"name": exact_name, "key": key, "races": len(df_r)}

q_all_g = """
    SELECT DISTINCT race_name
    FROM race_lap_details
    WHERE grade IN ('A', 'B', 'C')
      AND race_name IS NOT NULL AND TRIM(race_name) != ''
    ORDER BY race_name
"""
all_names = [r[0].strip() for r in con.execute(q_all_g).fetchall()]
print(f"[INFO] 対象重賞数: {len(all_names)} レース")

index = {}
ok_cnt = 0
import os as _os
_only = [x.strip() for x in _os.environ.get("ONLY_RACES", "").split(",") if x.strip()]
for rn in all_names:
    if _only and not any(k in rn for k in _only):
        continue
    res = build_karte_json(rn, 10)
    if res:
        index[res["name"]] = res["key"]
        ok_cnt += 1

(OUT_DIR / "mining_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"[OK] 全 {ok_cnt} 重賞のJSON更新完了（⑧ローテ3種＋⑩馬齢×性別）")
con.close()
