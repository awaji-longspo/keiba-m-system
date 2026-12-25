import duckdb
import pandas as pd
import numpy as np
import re

DB_PATH = r"backend\data\keiba.duckdb"
con = duckdb.connect(DB_PATH, read_only=True)

def extract_age(sex_age: str) -> str:
    m = re.search(r"(\d+)", str(sex_age or ""))
    return f"{m.group(1)}歳" if m else "不明"

def style_from_c4(c4):
    try:
        v = int(c4)
    except Exception:
        return "不明"
    if v <= 0: return "不明"
    if v == 1: return "逃げ"
    if v <= 4: return "先行"
    if v <= 9: return "差し"
    return "追込"

def pop_band(pop):
    try:
        p = int(pop)
    except Exception:
        return "不明"
    if p <= 0: return "不明"
    if p <= 3: return "1-3人気"
    if p <= 6: return "4-6人気"
    if p <= 9: return "7-9人気"
    return "10人気~"

def mine_race(target_keyword: str, max_years: int = 10):
    print(f"\n{'='*60}")
    print(f"【特別カルテ自動マイニング】対象: {target_keyword}（直近{max_years}年）")
    print(f"{'='*60}")

    q_races = f"""
        SELECT race_id, race_name, grade, baba, front_3f, front_5f, back_5f, back_3f
        FROM race_lap_details
        WHERE race_name LIKE '%{target_keyword}%'
        ORDER BY race_id DESC
        LIMIT {max_years}
    """
    df_r = con.execute(q_races).df()
    if df_r.empty:
        print("該当レースが見つかりませんでした。")
        return

    df_r["year"] = df_r["race_id"].astype(str).str[:4].astype(int)
    print(f"抽出レース数: {len(df_r)}R ({df_r['year'].min()}〜{df_r['year'].max()})")

    # 1. ラップ波形
    valid_lap = df_r[(df_r["front_3f"] > 0) & (df_r["back_3f"] > 0)]
    if not valid_lap.empty:
        f3, b3 = valid_lap["front_3f"].mean(), valid_lap["back_3f"].mean()
        f5, b5 = valid_lap["front_5f"].mean(), valid_lap["back_5f"].mean()
        diff = b3 - f3
        wave = "前傾消耗" if diff >= 0.8 else ("後傾瞬発" if diff <= -0.8 else "一貫持続")
        print(f"\n[1. ラップ波形] {wave} (平均 前3F:{f3:.2f} / 後3F:{b3:.2f} / 差:{diff:+.2f}s | 前5F:{f5:.2f} / 後5F:{b5:.2f})")

    rids = tuple(df_r["race_id"].astype(str).tolist())
    rids_sql = "(" + ",".join(f"'{x}'" for x in rids) + ")"

    q_res = f"""
        SELECT
            h.race_id,
            SUBSTR(h.race_id, 1, 4)::INT AS year,
            h.horse_id_10,
            h.horse_name,
            h.sex_age,
            h.finish_pos,
            h.c4,
            h.odds,
            h.popularity,
            h.last_3f,
            p.sire,
            p.sire_line,
            p.bms,
            p.bms_line
        FROM horse_full_results h
        LEFT JOIN horse_pedigree p ON h.horse_id_10 = p.horse_id_10
        WHERE h.race_id IN {rids_sql}
          AND h.finish_pos > 0
    """
    df = con.execute(q_res).df()
    df["age"] = df["sex_age"].apply(extract_age)
    df["style"] = df["c4"].apply(style_from_c4)
    df["pop_band"] = df["popularity"].apply(pop_band)
    df["is_win"] = (df["finish_pos"] == 1).astype(int)
    df["is_top3"] = (df["finish_pos"] <= 3).astype(int)
    df["win_ret"] = np.where(df["finish_pos"] == 1, df["odds"].fillna(0) * 100, 0)
    # 時間減衰ウェイト（最新年=1.0、1年ごとに0.85倍）
    max_y = df["year"].max()
    df["w"] = 0.85 ** (max_y - df["year"])

    def summarize(grp_col: str, min_n: int = 5):
        g = df.groupby(grp_col).agg(
            n=("finish_pos", "count"),
            win=("is_win", "sum"),
            top3=("is_top3", "sum"),
            win_roi=("win_ret", lambda s: round(s.sum() / (len(s) * 100) * 100, 1)),
            w_top3=("is_top3", lambda s: round(np.average(s, weights=df.loc[s.index, "w"]) * 100, 1)),
        ).reset_index()
        g["top3_rate"] = (g["top3"] / g["n"] * 100).round(1)
        g = g[g["n"] >= min_n].sort_values(["w_top3", "win_roi"], ascending=False)
        return g

    print("\n[2. 脚質別（4角位置）]")
    print(summarize("style", 3).to_string(index=False))

    print("\n[3. 馬齢別]")
    print(summarize("age", 3).to_string(index=False))

    print("\n[4. 人気帯別]")
    print(summarize("pop_band", 3).to_string(index=False))

    print("\n[5. 父系 (sire_line) 上位 (n>=4)]")
    print(summarize("sire_line", 4).head(6).to_string(index=False))

    print("\n[6. 母父系 (bms_line) 上位 (n>=4)]")
    print(summarize("bms_line", 4).head(6).to_string(index=False))

    # 直近3年 vs それ以前（トレンド変化）
    df["era"] = np.where(df["year"] >= max_y - 2, "直近3年", "4年以上前")
    print("\n[7. 直近3年 vs 過去 トレンド（脚質別 複勝率）]")
    piv = df.pivot_table(index="style", columns="era", values="is_top3", aggfunc="mean") * 100
    print(piv.round(1).to_string())

mine_race("有馬記念", 10)
mine_race("ホープフル", 10)
