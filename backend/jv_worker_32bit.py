import json
import sys
import time
from datetime import datetime, timedelta
import win32com.client

def _fix_jv_str(s):
    if not isinstance(s, str):
        return s
    out = bytearray()
    for ch in s:
        try:
            out.extend(ch.encode("cp1252"))
        except UnicodeEncodeError:
            code = ord(ch)
            if code < 256:
                out.append(code)
            else:
                out.extend(ch.encode("cp932", errors="replace"))
    return bytes(out).decode("cp932", errors="replace")



def fetch_toku(jv, out_path):
    """日曜20:00用: 今週・次週の特別登録(TOKU)と直近7日の番組表(RA/SE)のみを高速取得"""
    from_time = (datetime.now() - timedelta(days=7)).strftime("%Y%m%d000000")
    records = []
    for spec_name, keep_rt, opt in [
        ("TOKU", ("TK",), 2),
        ("TOKU", ("TK",), 1),
        ("RACE", ("RA", "SE"), 2),
    ]:
        res = jv.JVOpen(spec_name, from_time, opt, 0, 0, "")
        rc = res[0] if isinstance(res, tuple) else res
        if rc < 0:
            continue
        while True:
            r = jv.JVRead("", 200000, "")
            code = r[0]
            if code > 0:
                if r[1][:2] in keep_rt:
                    records.append(r[1])
            elif code == 0:
                break
            elif code == -1:
                continue
            elif code == -3:
                time.sleep(0.3)
                continue
            else:
                break
        jv.JVClose()
        if spec_name == "TOKU" and any(x.startswith("TK") for x in records):
            break
    with open(out_path, "w", encoding="utf-8") as f:
        for line in records:
            f.write(json.dumps(_fix_jv_str(line), ensure_ascii=False) + "\n")
    print(f"Fetched {len(records)} TOKU/RA/SE records successfully.")


def fetch_pedigree(jv, out_path):
    """JRA-VAN DIFF/BLOD から UM(競走馬マスタ) と BT(系統情報) を取得"""
    from_time = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d000000")
    records = []
    for spec_name, keep_rt, opt in [
        ("DIFN", ("UM", "BT"), 1),
        ("DIFF", ("UM", "BT"), 1),
        ("BLOD", ("BT",), 1),
    ]:
        res = jv.JVOpen(spec_name, from_time, opt, 0, 0, "")
        rc = res[0] if isinstance(res, tuple) else res
        if rc < 0:
            continue
        while True:
            r = jv.JVRead("", 200000, "")
            code = r[0]
            if code > 0:
                if r[1][:2] in keep_rt:
                    records.append(r[1])
            elif code == 0:
                break
            elif code == -1:
                continue
            elif code == -3:
                time.sleep(0.3)
                continue
            else:
                break
        jv.JVClose()
    with open(out_path, "w", encoding="utf-8") as f:
        for line in records:
            f.write(json.dumps(_fix_jv_str(line), ensure_ascii=False) + "\n")
    print(f"Fetched {len(records)} UM/BT pedigree records successfully.")


def fetch_past_laps(jv, out_path):
    """2016年以降の蓄積RACE(RA)からメイン・重賞のハロンラップ復元用レコードを取得"""
    records = []
    res = jv.JVOpen("RACE", "20160101000000", 1, 0, 0, "")
    rc = res[0] if isinstance(res, tuple) else res
    if rc >= 0:
        while True:
            r = jv.JVRead("", 200000, "")
            code = r[0]
            if code > 0:
                b = r[1].encode("cp932", errors="replace")
                if b[:2] == b"RA":
                    rnum = b[25:27]
                    grade = b[614:615]
                    if rnum == b"11" or grade in (b"A", b"B", b"C", b"D", b"L"):
                        records.append(r[1])
            elif code == 0:
                break
            elif code == -1:
                continue
            elif code == -3:
                time.sleep(0.3)
                continue
            else:
                break
        jv.JVClose()
    with open(out_path, "w", encoding="utf-8") as f:
        for line in records:
            f.write(json.dumps(_fix_jv_str(line), ensure_ascii=False) + "\n")
    print(f"Fetched {len(records)} main/graded RA records for laps.")


def fetch_batch(jv, out_path):
    from_time = (datetime.now() - timedelta(days=90)).strftime("%Y%m%d000000")
    records = []
    for spec_name, keep_rt in [("TOKU", ("TK",)), ("RACE", ("RA", "SE"))]:
        res = jv.JVOpen(spec_name, from_time, 1, 0, 0, "")
        rc = res[0] if isinstance(res, tuple) else res
        if rc < 0:
            continue
        while True:
            r = jv.JVRead("", 200000, "")
            code = r[0]
            if code > 0:
                if r[1][:2] in keep_rt:
                    records.append(r[1])
            elif code == 0:
                break
            elif code == -1:
                continue
            elif code == -3:
                time.sleep(0.3)
                continue
            else:
                break
        jv.JVClose()
    with open(out_path, "w", encoding="utf-8") as f:
        for line in records:
            f.write(json.dumps(_fix_jv_str(line), ensure_ascii=False) + "\n")
    print(f"Fetched {len(records)} RA/SE records successfully.")



def fetch_rt(jv, out_path, rt_key):
    """????????: O1(?????: 0B31) ? WH(?????: 0B11) ???"""
    records = []
    keys = [k.strip() for k in (rt_key or "").split(",") if k.strip()]
    if not keys:
        keys = [datetime.now().strftime("%Y%m%d")]

    for k in keys:
        # 0B31: ?????(????O1), 0B11: ?????(WH)
        for dataspec, keep_rt in [("0B31", ("O1",)), ("0B11", ("WH",))]:
            res = jv.JVRTOpen(dataspec, k)
            rc = res[0] if isinstance(res, tuple) else res
            if rc < 0:
                continue
            try:
                while True:
                    r = jv.JVRead("", 110000, "")
                    code = r[0] if isinstance(r, tuple) else r
                    if code > 0:
                        line = r[1]
                        if line[:2] in keep_rt:
                            records.append(line)
                    elif code == -1:
                        continue
                    elif code == 0:
                        break
                    else:
                        break
            finally:
                jv.JVClose()

    with open(out_path, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(_fix_jv_str(rec), ensure_ascii=False) + "\n")
    print(f"Fetched {len(records)} RT (O1/WH) records successfully.")

def fetch_res(jv, out_path, key_arg=""):
    """0B12: ???????(RA/SE/HR)???"""
    if key_arg:
        keys = [k.strip() for k in key_arg.split(",") if k.strip()]
    else:
        keys = [datetime.now().strftime("%Y%m%d")]

    records = []
    for k in keys:
        res = jv.JVRTOpen("0B12", k)
        rc = res[0] if isinstance(res, tuple) else res
        if rc < 0:
            print(f"[RES] JVRTOpen(0B12, {k}) rc={rc}")
            continue
        try:
            while True:
                r = jv.JVRead("", 110000, "")
                code = r[0] if isinstance(r, tuple) else r
                if code > 0:
                    line = r[1]
                    if line[:2] in ("RA", "SE", "HR"):
                        records.append(line)
                elif code == -1:
                    continue
                elif code == 0:
                    break
                else:
                    break
        finally:
            jv.JVClose()

    with open(out_path, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(_fix_jv_str(rec), ensure_ascii=False) + "\n")
    print(f"Fetched {len(records)} 0B12 RA/SE/HR records successfully.")


def main():
    if len(sys.argv) < 2:
        sys.exit(1)
    out_path = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else "batch"

    jv = win32com.client.Dispatch("JVDTLab.JVLink")
    jv.JVInit("UNKNOWN")
    try:
        if mode == "toku":
            fetch_toku(jv, out_path)
        elif mode == "pedigree":
            fetch_pedigree(jv, out_path)
        elif mode == "past_laps":
            fetch_past_laps(jv, out_path)
        elif mode == "rt":

            rt_key = sys.argv[3] if len(sys.argv) > 3 else ""

            fetch_rt(jv, out_path, rt_key)

        elif mode == "res":
            res_key = sys.argv[3] if len(sys.argv) > 3 else ""
            fetch_res(jv, out_path, res_key)
        else:
            fetch_batch(jv, out_path)
    finally:
        try:
            jv.JVClose()
        except Exception:
            pass


if __name__ == "__main__":
    main()
