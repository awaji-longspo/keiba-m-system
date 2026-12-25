import json, subprocess, tempfile
from pathlib import Path
import duckdb

base_dir = Path(__file__).resolve().parent

def check_jra_race_day(date_str: str) -> tuple[bool, str]:
    ymd = date_str.replace("-", "")
    iso_date = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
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
                return True, f"0B15開催確認 ({len(matched)}場)"
            if lines:
                return False, f"0B15対象外 ({iso_date}非開催)"
    except Exception as e:
        print(f"[WARN] 0B15 error: {e}")
    finally:
        if tmp_path.exists():
            try: tmp_path.unlink()
            except Exception: pass

    try:
        con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"), read_only=True)
        cnt = con.execute(
            f"SELECT COUNT(*) FROM races WHERE SUBSTR(CAST(date AS VARCHAR),1,10) = '{iso_date}'"
        ).fetchone()[0]
        con.close()
        if cnt > 0:
            return True, f"DB登録済 ({cnt}R)"
    except Exception:
        pass

    return False, f"{iso_date} 開催なし"
