import json, subprocess, tempfile
from pathlib import Path
import duckdb

base_dir = Path(__file__).resolve().parent
FORCE_RACE_DAYS = {"2026-12-26", "2026-12-27"}

def check_jra_race_day(date_str: str) -> tuple[bool, str]:
    ymd = date_str.replace("-", "")
    iso_date = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
    if iso_date in FORCE_RACE_DAYS:
        return True, f"??????? ({iso_date})"

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jsonl")
    tmp_path = Path(tmp.name)
    tmp.close()

    try:
        subprocess.run(
            ["py", "-3.14-32", str(base_dir / "jv_worker_32bit.py"), str(tmp_path), "sched", ymd],
            cwd=str(base_dir), capture_output=True, text=True, timeout=30
        )
        if tmp_path.exists():
            lines = [l.strip() for l in tmp_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            matched = [l for l in lines if ymd in json.loads(l)[:24]]
            if matched:
                return True, f"0B15???? ({len(matched)}?)"
    except Exception as e:
        print(f"[WARN] 0B15 error: {e}")
    finally:
        if tmp_path.exists():
            try: tmp_path.unlink()
            except Exception: pass

    try:
        con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"), read_only=True)
        for tbl, col in [("races", "date"), ("races", "race_date"), ("predictions", "race_date")]:
            try:
                cnt = con.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE SUBSTR(CAST({col} AS VARCHAR),1,10) = '{iso_date}'"
                ).fetchone()[0]
                if cnt > 0:
                    con.close()
                    return True, f"DB??? ({tbl}.{col}: {cnt}?)"
            except Exception:
                continue
        con.close()
    except Exception:
        pass

    races_dir = base_dir.parent / "frontend" / "public" / "data" / "races"
    if races_dir.exists() and list(races_dir.glob(f"{ymd}*.json")):
        return True, f"JSON???? ({ymd}*.json)"

    return False, f"{iso_date} ????"
