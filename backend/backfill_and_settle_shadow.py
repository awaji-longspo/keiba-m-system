from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import duckdb

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "data" / "keiba.duckdb"
DEFAULT_DUMP = BASE_DIR / "data" / "jv_dump.jsonl"
DEFAULT_WORKER = BASE_DIR / "jv_worker_32bit.py"
DEFAULT_SETTLE = BASE_DIR / "settle_shadow_axis_o3_20_mix3.py"
PY32_CANDIDATES = [
    Path(r"C:\Users\awaji\AppData\Local\Programs\Python\Python312-32\python.exe"),
    Path(r"C:\Python312-32\python.exe"),
]


def find_py32() -> Path | None:
    for p in PY32_CANDIDATES:
        if p.exists():
            return p
    return None


def s_sub(b: bytes, start_1based: int, length: int) -> str:
    return b[start_1based - 1 : start_1based - 1 + length].decode("cp932", errors="replace").strip()


def fmt_yen(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not digits:
        return "-"
    val = int(digits)
    return "-" if val <= 0 else f"{val:,}円"


def parse_hr_12digit(line: str) -> tuple[str, str, str, str, str, str, str] | None:
    b = line.encode("cp932", errors="replace")
    if len(b) < 200 or b[:2] != b"HR":
        return None
    year, month, day = s_sub(b, 12, 4), s_sub(b, 16, 2), s_sub(b, 18, 2)
    jyo = s_sub(b, 20, 2)
    r_num = s_sub(b, 26, 2)
    if not (r_num.isdigit() and 1 <= int(r_num) <= 12):
        return None
    race_id = f"{year}{month}{day}{jyo}{r_num}"
    win_p = fmt_yen(s_sub(b, 105, 9))
    plc_1 = fmt_yen(s_sub(b, 144, 9))
    plc_2 = fmt_yen(s_sub(b, 157, 9))
    plc_3 = fmt_yen(s_sub(b, 170, 9))
    plc_p = " / ".join([x for x in (plc_1, plc_2, plc_3) if x != "-"]) or "-"
    qui_p = fmt_yen(s_sub(b, 250, 9))
    exa_p = fmt_yen(s_sub(b, 458, 9))
    tri_p = fmt_yen(s_sub(b, 556, 9))
    trf_p = fmt_yen(s_sub(b, 610, 9))
    return (race_id, win_p, plc_p, qui_p, exa_p, tri_p, trf_p)


def get_unsettled_dates(db_path: Path, max_age_days: int = 14) -> list[str]:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        if "shadow_axis_o3_20_mix3" not in tables:
            return []
        rows = con.execute(
            """
            SELECT DISTINCT CAST(run_date AS VARCHAR) AS d
            FROM shadow_axis_o3_20_mix3
            WHERE is_hit IS NULL
              AND CAST(run_date AS DATE) <= CURRENT_DATE
              AND (CURRENT_DATE - CAST(run_date AS DATE)) <= ?
            ORDER BY d ASC
            """,
            [max_age_days],
        ).fetchall()
        return [r[0].replace("-", "") for r in rows if r[0]]
    finally:
        con.close()


def append_unique_hr_to_dump(dump_path: Path, hr_lines: list[str]) -> int:
    if not hr_lines:
        return 0
    existing = set()
    if dump_path.exists():
        for raw in dump_path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = raw.strip()
            if '"HR' in s:
                existing.add(s)
    appended = 0
    with dump_path.open("a", encoding="utf-8") as f:
        for line in hr_lines:
            dumped = json.dumps(line, ensure_ascii=False)
            if dumped not in existing:
                f.write(dumped + "\n")
                existing.add(dumped)
                appended += 1
    return appended


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--dump", default=str(DEFAULT_DUMP))
    ap.add_argument("--max-age-days", type=int, default=14)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    db_path = Path(args.db)
    dump_path = Path(args.dump)
    dates = get_unsettled_dates(db_path, args.max_age_days)
    print(f"[BACKFILL] unsettled_dates={dates}")

    if not dates:
        print("[BACKFILL] no unsettled dates; skipping 0B12")
        return

    py32 = find_py32()
    if py32 is None or not DEFAULT_WORKER.exists():
        print("[BACKFILL][WARN] 32-bit Python or jv_worker_32bit.py not found")
        return

    hr_rows: dict[str, tuple[str, str, str, str, str, str, str]] = {}
    all_hr_lines: list[str] = []

    with tempfile.TemporaryDirectory(prefix="jv_0b12_") as td:
        td_path = Path(td)
        for ymd in dates:
            out_jsonl = td_path / f"res_{ymd}.jsonl"
            cmd = [str(py32), "-X", "utf8", str(DEFAULT_WORKER), str(out_jsonl), "res", ymd]
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            print(f"[0B12] ymd={ymd} rc={proc.returncode} msg={(proc.stdout or '').strip()}")
            if not out_jsonl.exists():
                continue
            for raw in out_jsonl.read_text(encoding="utf-8", errors="replace").splitlines():
                raw = raw.strip()
                if not raw:
                    continue
                rec = json.loads(raw)
                if isinstance(rec, str) and rec.startswith("HR"):
                    all_hr_lines.append(rec)
                    parsed = parse_hr_12digit(rec)
                    if parsed:
                        hr_rows[parsed[0]] = parsed

    print(f"[BACKFILL] parsed_hr_12digit={len(hr_rows)}")
    if args.dry_run:
        return

    appended = append_unique_hr_to_dump(dump_path, all_hr_lines)
    print(f"[BACKFILL] dump_appended={appended}")

    if hr_rows:
        con = duckdb.connect(str(db_path))
        try:
            con.executemany(
                "INSERT OR REPLACE INTO race_payouts VALUES (?, ?, ?, ?, ?, ?, ?)",
                list(hr_rows.values()),
            )
            con.commit()
        finally:
            con.close()
        print(f"[BACKFILL] race_payouts_upserted={len(hr_rows)}")

    if DEFAULT_SETTLE.exists():
        cmd = [sys.executable, "-u", "-X", "utf8", str(DEFAULT_SETTLE), "--db", str(db_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print((proc.stdout or "").strip())
        if proc.returncode != 0:
            print((proc.stderr or "").strip())


if __name__ == "__main__":
    main()