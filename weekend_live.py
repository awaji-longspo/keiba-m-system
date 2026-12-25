import importlib, sys, time
from datetime import datetime
sys.path.insert(0, "backend")
sys.path.insert(0, "backend/src")
import notify_discord, import_real_jv, run_phase4
from sync_netlify import sync_to_netlify

print("=== 週末レース自動配信ワーカー稼働開始（10分間隔・17:00まで自動運転） ===")
while True:
    now = datetime.now()
    print(f"[{now:%H:%M:%S}] 速報オッズ更新・EV再計算・同期・通知...")
    try:
        import_real_jv.import_rt_data(now.strftime("%Y%m%d"))
        run_phase4.run_prediction(target_date=now.strftime("%Y-%m-%d"), stage="rt")
        sync_to_netlify(rebuild=False)
        importlib.reload(notify_discord)
        notify_discord.notify_weekend()
    except Exception as e:
        print("WARN:", e)
    if now.hour >= 17: break
    time.sleep(600)
