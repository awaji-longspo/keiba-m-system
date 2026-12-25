import re, json, time
from pathlib import Path
import win32com.client

out_path = Path(r"backend\data\jv_weights_2016_2024.jsonl")
jv = win32com.client.Dispatch("JVDTLab.JVLink")
rc = jv.JVInit("UNKNOWN")
if rc != 0:
    print(f"[ERR] JVInit failed: {rc}", flush=True)
    raise SystemExit(1)

res = jv.JVOpen("RACE", "20160101000000", 4, 0, 0, "")
print(f"JVOpen(2016-2024) res={res}", flush=True)

w_pat = re.compile(rb"([3-6]\d{2})([+-])(\d{3})")
jra_set = {"01","02","03","04","05","06","07","08","09","10"}
target_years = {str(y) for y in range(2016, 2025)}

cnt = 0
t0 = time.time()
with out_path.open("w", encoding="utf-8") as f:
    while True:
        r = jv.JVRead("", 110000, "")
        code = r[0]
        if code == 0:
            break
        if code == -1:
            continue
        if code == -3:
            time.sleep(0.2)
            continue
        if code < 0:
            print(f"WARN code={code}", flush=True)
            break
        buf = r[1]
        if not buf or buf[:2] != "SE":
            continue
        b = buf.encode("cp932", errors="replace")
        jyo = b[19:21].decode("cp932", errors="replace").strip()
        if jyo not in jra_set:
            continue
        yr = b[11:15].decode("cp932", errors="replace")
        if yr not in target_years:
            continue
        m = w_pat.search(b[310:360])
        if not m:
            continue
        mo = b[15:17].decode("cp932", errors="replace")
        da = b[17:19].decode("cp932", errors="replace")
        rn = b[25:27].decode("cp932", errors="replace")
        hid = b[30:40].decode("cp932", errors="replace")
        if not (mo.isdigit() and da.isdigit() and rn.isdigit() and hid.isdigit()):
            continue
        w_val = int(m.group(1))
        wd_val = int(m.group(3)) * (-1 if m.group(2) == b"-" else 1)
        race_id = f"{yr}{mo}{da}{jyo}{rn}"
        f.write(json.dumps([race_id, hid, w_val, wd_val]) + "\n")
        cnt += 1
        if cnt % 25000 == 0:
            print(f"  [2016-2024] {cnt} rows saved ({time.time()-t0:.1f}s, last={race_id})", flush=True)

jv.JVClose()
print(f"[OK] 2016-2024 saved {cnt} rows in {time.time()-t0:.1f}s -> {out_path}", flush=True)
