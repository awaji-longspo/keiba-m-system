import argparse
import json
import re
import sys
from pathlib import Path
import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from api.karte_router import (
    _build_past_10_history,
    _core_race_name,
    _fmt_sec,
)

COURSE_MAP = {
    "01": "札幌", "02": "函館", "03": "福島", "04": "新潟", "05": "東京",
    "06": "中山", "07": "中京", "08": "京都", "09": "阪神", "10": "小倉",
}

def infer_course_from_sections(data: dict, fallback_name: str) -> str:
    sec = data.get("sections") or {}
    for k in ("5_waku_style", "4_experience_link", "2_distance_konkan"):
        note = str((sec.get(k) or {}).get("note") or "")
        for code, cname in COURSE_MAP.items():
            if cname in note:
                return cname
    for cname in COURSE_MAP.values():
        if cname in fallback_name:
            return cname
    return ""

def infer_surface_distance(data: dict) -> tuple[str, int]:
    dist = int(data.get("distance") or 0)
    sec = data.get("sections") or {}
    note = str((sec.get("2_distance_konkan") or {}).get("note") or "")
    surface = "ダート" if "ダ" in note else "芝"
    if dist <= 0:
        m = re.search(r"(芝|ダート?|ダ)\s*(\d{3,4})", note)
        if m:
            surface = "ダート" if m.group(1).startswith("ダ") else "芝"
            dist = int(m.group(2))
    return surface, dist

def build_one(con, path: Path, ref_race_id: str = "202612280611") -> tuple[dict, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    stem = path.stem
    race_name = str(data.get("race_name") or stem.removeprefix("g_"))
    course = infer_course_from_sections(data, race_name)
    surface, dist = infer_surface_distance(data)

    p10 = _build_past_10_history(con, ref_race_id, course, race_name, surface, dist)
    items = (p10 or {}).get("items") or []

    # 払戻を race_payouts から補完（未設定キーも安全に整形）
    for it in items:
        rid = str(it.get("race_id") or "")
        if rid and not it.get("payouts"):
            row = con.execute(
                """
                SELECT win_pay, place_pay, quinella_pay, exacta_pay, trio_pay, trifecta_pay
                FROM race_payouts WHERE race_id = ?
                """,
                [rid],
            ).fetchone()
            if row:
                it["payouts"] = {
                    "win": row[0] or "-",
                    "place": row[1] or "-",
                    "quinella": row[2] or "-",
                    "exacta": row[3] or "-",
                    "trio": row[4] or "-",
                    "trifecta": row[5] or "-",
                }
            else:
                it["payouts"] = {
                    "win": "-", "place": "-", "quinella": "-",
                    "exacta": "-", "trio": "-", "trifecta": "-",
                }

    out = dict(data)
    out["race"] = {
        "race_id": stem,
        "date": str(data.get("years") or ""),
        "course": course,
        "race_num": 11,
        "name": race_name,
        "surface": surface,
        "distance": dist,
    }
    out["past_10_trend"] = p10 or {"summary": "", "count": 0, "items": []}
    out.setdefault("formation", {"nige": [], "senko": [], "sashi": [], "oikomi": []})
    out.setdefault("danger_horses", [])
    out.setdefault("horses", [])
    return out, len(items)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--karte-dir", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", nargs="*", default=[])
    args = ap.parse_args()

    kdir = Path(args.karte_dir)
    files = sorted(kdir.glob("g_*.json"))
    if args.only:
        wanted = set(args.only)
        files = [p for p in files if p.stem in wanted or p.name in wanted]
    if args.limit > 0:
        files = files[: args.limit]

    con = duckdb.connect(args.db, read_only=True)
    ok_cnt = 0
    zero_cnt = 0
    try:
        for p in files:
            out, n_items = build_one(con, p)
            if n_items > 0:
                ok_cnt += 1
            else:
                zero_cnt += 1
            print(f"{p.stem}: items={n_items} course={out['race']['course']} dist={out['race']['distance']}")
            if args.apply:
                p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        con.close()
    print(f"SUMMARY: total={len(files)} with_items={ok_cnt} empty={zero_cnt} apply={args.apply}")

if __name__ == "__main__":
    main()