import subprocess, sys
from datetime import datetime, timedelta
from pathlib import Path
from jv_schedule import check_jra_race_day

base = Path(__file__).resolve().parent

def run_step(title, cmd):
    print(f"\n=== {title} ===")
    res = subprocess.run(cmd, cwd=str(base))
    if res.returncode != 0:
        print(f"[WARN] {title} failed")

def run_race_pipeline():
    run_step("1. import_real_jv", ["py", "-3.14", "import_real_jv.py"])
    run_step("2. run_phase3", ["py", "-3.14", "run_phase3.py"])
    run_step("3. run_phase4", ["py", "-3.14", "run_phase4.py"])
    run_step("4a. notify_discord_eve_card", ["py", "-3.14", "-X", "utf8", "notify_discord.py", "eve_card"])
    run_step("4b. notify_discord_weekend", ["py", "-3.14", "-X", "utf8", "notify_discord.py", "weekend"])

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "weekday"
    if mode == "weekday":
        run_step("1. eval_weekend", ["py", "-3.14", "eval_weekend.py"])
        run_step("2. backtest_wf", ["py", "-3.14", "backtest_wf.py"])
        run_step("3. notify_discord", ["py", "-3.14", "notify_discord.py", "weekday"])
    elif mode == "auto_eve":
        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        is_race, msg = check_jra_race_day(tomorrow)
        print(f"[23:00 0B15 Check] {tomorrow}: {is_race} ({msg})")
        if is_race: run_race_pipeline()
    elif mode == "auto_morning":
        today = datetime.now().strftime("%Y-%m-%d")
        is_race, msg = check_jra_race_day(today)
        print(f"[08:30 0B15 Check] {today}: {is_race} ({msg})")
        if is_race: run_race_pipeline()
    else:
        run_race_pipeline()
