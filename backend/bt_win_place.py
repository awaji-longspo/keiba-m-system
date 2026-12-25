import shutil, tempfile, duckdb
import pandas as pd
from pathlib import Path

tmp = Path(tempfile.gettempdir()) / "bt_win_place.duckdb"
shutil.copy2("data/keiba.duckdb", tmp)
con = duckdb.connect(str(tmp), read_only=True)

tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
print("DB Tables:", tables)
for t in tables:
    if any(k in t.lower() for k in ("pay", "hr", "odds", "entry", "entries", "pred", "result")):
        cols = [c[1] for c in con.execute(f"PRAGMA table_info('{t}')").fetchall()]
        print(f" - {t}: {cols}")

con.close()
tmp.unlink(missing_ok=True)
