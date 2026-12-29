import argparse, json, sys
from pathlib import Path

def validate_file(p: Path, min_horses: int = 1, require_p10: bool = True) -> list[str]:
    errs = []
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return [f"JSON_PARSE_ERROR: {e}"]

    if not isinstance(obj, dict):
        return ["ROOT_NOT_DICT"]

    race = obj.get("race")
    if not isinstance(race, dict) or not race.get("name") or not race.get("course"):
        errs.append("MISSING_RACE_META")

    horses = obj.get("horses")
    if not isinstance(horses, list) or len(horses) < min_horses:
        errs.append(f"HORSES_COUNT_LOW({len(horses) if isinstance(horses, list) else 0}<{min_horses})")
    else:
        for i, h in enumerate(horses):
            if not isinstance(h, dict):
                errs.append(f"HORSE[{i}]_NOT_DICT")
                continue
            if not h.get("horse_name"):
                errs.append(f"HORSE[{i}]_NO_NAME")
            if h.get("m_score") is None:
                errs.append(f"HORSE[{i}]_NO_M_SCORE")
            tr = h.get("traits")
            if not isinstance(tr, dict) or not all(k in tr for k in ("c", "s", "l", "m")):
                errs.append(f"HORSE[{i}]_BAD_TRAITS")

    fmt = obj.get("formation")
    if not isinstance(fmt, dict) or (
        not any(k in fmt for k in ("nige", "senko", "sashi", "oikomi"))
        and "columns" not in fmt
    ):
        errs.append("MISSING_FORMATION")

    if require_p10:
        items = ((obj.get("past_10_trend") or {}).get("items") if isinstance(obj.get("past_10_trend"), dict) else None)
        if not isinstance(items, list) or len(items) == 0:
            errs.append("MISSING_PAST_10_TREND")

    return errs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--min-horses", type=int, default=1)
    ap.add_argument("--no-require-p10", action="store_true")
    args = ap.parse_args()

    failed = 0
    for f in args.files:
        p = Path(f)
        if not p.exists():
            print(f"FAIL {f}: FILE_NOT_FOUND")
            failed += 1
            continue
        errs = validate_file(p, min_horses=args.min_horses, require_p10=not args.no_require_p10)
        if errs:
            print(f"FAIL {p.name}: " + ", ".join(errs))
            failed += 1
        else:
            print(f"OK   {p.name}")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()