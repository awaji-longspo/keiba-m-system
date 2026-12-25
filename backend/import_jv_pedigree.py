import json
import subprocess
import sys
from pathlib import Path
import duckdb

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "keiba.duckdb"
DUMP_FILE = BASE_DIR / "data" / "jv_pedigree_dump.jsonl"


def _dec(b: bytes, start: int, end: int) -> str:
    return b[start:end].decode("cp932", errors="ignore").replace("\u3000", " ").strip()


def import_jv_pedigree(run_worker: bool = True) -> int:
    if run_worker:
        print("[JRA-VAN UM/BT] 競走馬マスタ・系統データ取得開始...", flush=True)
        subprocess.run(
            ["py", "-3.12-32", str(BASE_DIR / "jv_worker_32bit.py"), str(DUMP_FILE), "pedigree"],
            check=True,
            timeout=600,
        )

    if not DUMP_FILE.exists():
        print("[JRA-VAN UM/BT] ダンプファイルが見つかりません", flush=True)
        return 0

    bt_line_by_hanshoku: dict[str, str] = {}
    um_records: list[tuple[str, str, str, str, str]] = []

    with open(DUMP_FILE, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            try:
                rec = json.loads(line)
                b = rec.encode("cp932", errors="replace")
                rt = b[:2].decode("cp932", errors="ignore")
                if rt == "BT" and len(b) >= 87:
                    hanshoku_num = _dec(b, 11, 21)
                    keito_name = _dec(b, 51, 87)
                    if hanshoku_num and keito_name:
                        bt_line_by_hanshoku[hanshoku_num] = keito_name
                elif rt == "UM" and len(b) >= 434:
                    ketto_num = _dec(b, 11, 21)
                    # 実データで確定したオフセット: 父=204(10B番号+36B馬名), 母父=204+46*4=388
                    sire_hanshoku = _dec(b, 204, 214)
                    sire_name = _dec(b, 214, 250)
                    bms_hanshoku = _dec(b, 388, 398)
                    bms_name = _dec(b, 398, 434)
                    if len(ketto_num) == 10 and ketto_num.isdigit() and sire_name:
                        um_records.append((ketto_num, sire_hanshoku, sire_name, bms_hanshoku, bms_name))
            except Exception:
                continue

    if not um_records:
        print("[JRA-VAN UM/BT] 新規 UM レコード 0件", flush=True)
        return 0

    con = duckdb.connect(str(DB_PATH))
    try:
        # 既存の horse_pedigree から「種牡馬名 -> 系統名」逆引き辞書も補完用に構築
        existing_sire_lines: dict[str, str] = {}
        for s_nm, s_ln in con.execute(
            "SELECT DISTINCT sire, sire_line FROM horse_pedigree WHERE sire IS NOT NULL AND sire_line IS NOT NULL AND sire_line != '-'"
        ).fetchall():
            existing_sire_lines[str(s_nm).strip()] = str(s_ln).strip()

        upserted = 0
        for ketto_num, sire_han, sire_nm, bms_han, bms_nm in um_records:
            sire_line = bt_line_by_hanshoku.get(sire_han) or existing_sire_lines.get(sire_nm) or "-"
            bms_line = bt_line_by_hanshoku.get(bms_han) or existing_sire_lines.get(bms_nm) or "-"
            con.execute(
                """
                INSERT OR REPLACE INTO horse_pedigree (horse_id_10, sire, sire_line, bms, bms_line)
                VALUES (?, ?, ?, ?, ?)
                """,
                [ketto_num, sire_nm, sire_line, bms_nm or "未登録", bms_line],
            )
            upserted += 1

        print(f"[JRA-VAN UM/BT] 10桁血統登録番号キーで {upserted}頭の父・母父・系統を取り込みました（BT系統辞書={len(bt_line_by_hanshoku)}件）", flush=True)
        return upserted
    finally:
        con.close()


if __name__ == "__main__":
    import_jv_pedigree(run_worker="--no-worker" not in sys.argv)

