import sys, json, time
from pathlib import Path
import win32com.client

out_path = Path(r"backend\data\jv_weights_10y_full.jsonl")
jv = win32com.client.Dispatch("JVDTLab.JVLink")
rc = jv.JVInit("UNKNOWN")
if rc != 0:
    print(f"[ERR] JVInit failed: {rc}")
    sys.exit(1)

res = jv.JVOpen("RACE", "20160101000000", 4, 0, 0, "")
rc = res[0] if isinstance(res, tuple) else res
read_files = res[1] if isinstance(res, tuple) else 0
dl_files = res[2] if isinstance(res, tuple) else 0
print(f"[INFO] JVOpen rc={rc}, read_files={read_files}, dl_files={dl_files}")
if rc < 0:
    jv.JVClose()
    sys.exit(1)

cnt = 0
stop_code = 0
with out_path.open("w", encoding="utf-8") as f:
    while True:
        r = jv.JVRead("", 110000, "")
        code = r[0]
        if code == 0:
            stop_code = 0
            break
        if code == -1:
            continue  # ファイル切り替え
        if code == -3:
            time.sleep(0.2)
            continue
        if code < 0:
            stop_code = code
            print(f"[WARN] JVRead stopped code={code} at cnt={cnt}")
            break
        buf = r[1]
        if not buf or buf[:2] != "SE":
            continue
        b = buf.encode("cp932", errors="replace")
        if len(b) < 332:
            continue
        def s_sub(start, length):
            return b[start-1:start-1+length].decode("cp932", errors="replace").strip()
        year_s, month_s, day_s = s_sub(12, 4), s_sub(16, 2), s_sub(18, 2)
        jyo, r_num = s_sub(20, 2), s_sub(26, 2)
        hid10 = s_sub(31, 10)
        w_s, ws_s, wd_s = s_sub(325, 3), s_sub(328, 1), s_sub(329, 3)
        if not (year_s.isdigit() and jyo.isdigit() and r_num.isdigit() and hid10.isdigit() and w_s.isdigit()):
            continue
        w_val = int(w_s)
        if not (300 <= w_val <= 700):
            continue
        wd_val = int(wd_s) if wd_s.isdigit() else None
        if wd_val is not None and ws_s == "-":
            wd_val = -wd_val
        race_id = f"{year_s}{month_s}{day_s}{jyo}{r_num}"
        f.write(json.dumps([race_id, hid10, w_val, wd_val]) + "\n")
        cnt += 1
        if cnt % 50000 == 0:
            print(f"  ... {cnt} rows (last: {race_id})")

jv.JVClose()
print(f"[OK] Saved {cnt} weight rows (stop_code={stop_code}) -> {out_path}")
