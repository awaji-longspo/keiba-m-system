import shutil, tempfile, duckdb
from pathlib import Path

tmp = Path(tempfile.gettempdir()) / "chk_today_filter.duckdb"
shutil.copy2("data/keiba.duckdb", tmp)
con = duckdb.connect(str(tmp), read_only=True)

df = con.execute("""
    SELECT
        p.post_time,
        p.race_label,
        r.course,
        r.surface,
        r.distance,
        p.hnum,
        p.horse_id,
        p.live_odds,
        p.ev,
        p.judge,
        p.reason
    FROM predictions p
    JOIN races r ON p.race_id = r.race_id
    WHERE SUBSTR(CAST(r.date AS VARCHAR), 1, 10) = '2026-11-29'
      AND (p.reason LIKE '%後方脚余し%' OR p.reason LIKE '%位置取りショック%' OR p.reason LIKE '%ガス抜き%')
    ORDER BY p.post_time ASC, p.ev DESC
""").df()

con.close()
tmp.unlink(missing_ok=True)

print(f"=== 本日(11/29) 厳選シグナル該当馬 全{len(df)}件 ===")
if len(df) > 0:
    df["中距離(1700-2000)"] = (df["distance"] >= 1700) & (df["distance"] <= 2000)
    df["オッズ(10-79.9)"] = (df["live_odds"] >= 10.0) & (df["live_odds"] <= 79.9)
    df["得意場(京都)"] = df["course"].isin(["Sapporo", "Hakodate", "Fukushima", "Niigata", "Nakayama", "Kyoto"])
    df["パターンA(中距離×オッズ)"] = df["中距離(1700-2000)"] & df["オッズ(10-79.9)"]
    df["パターンC(A×得意場)"] = df["パターンA(中距離×オッズ)"] & df["得意場(京都)"]
    cols = ["post_time", "race_label", "surface", "distance", "hnum", "horse_id", "live_odds", "ev", "パターンA(中距離×オッズ)", "パターンC(A×得意場)"]
    print(df[cols].to_string(index=False))
