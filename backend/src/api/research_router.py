import glob
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter
import duckdb

router = APIRouter()
base_dir = Path(__file__).resolve().parents[2]

@router.get("/api/research-report")
def get_research_report():
    log_dir = base_dir / "logs"
    logs = sorted(glob.glob(str(log_dir / "weekday_*.log")), reverse=True)
    latest_log_text = ""
    last_run_time = "未実行"
    status = "unknown"

    if logs:
        latest_file = Path(logs[0])
        last_run_time = datetime.fromtimestamp(latest_file.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        latest_log_text = latest_file.read_text(encoding="utf-8", errors="replace")
        status = "success" if "完了" in latest_log_text or "保存しました" in latest_log_text else "warning"

    con = duckdb.connect(str(base_dir / "data" / "keiba.duckdb"), read_only=True)
    tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
    if "next_race_targets" in tables:
        hidden_gems = con.execute("SELECT * FROM next_race_targets ORDER BY ev_score DESC, popularity DESC LIMIT 30").df().to_dict(orient="records")
    else:
        hidden_gems = []
    con.close()

    return {
        "status": status,
        "last_run_time": last_run_time,
        "hidden_gems": hidden_gems,
        "log_tail": latest_log_text[-4000:]
    }
