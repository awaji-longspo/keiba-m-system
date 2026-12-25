import time, traceback
from datetime import datetime
import sys
sys.path.insert(0, "backend")
sys.path.insert(0, "backend/src")
import race_day_daemon

print("=== Mの法則 デーモン（自動復帰ガード付き）稼働開始 ===")
while True:
    try:
        race_day_daemon.daemon_loop()
    except KeyboardInterrupt:
        print("手動停止しました")
        break
    except Exception as e:
        print(f"[{datetime.now():%H:%M:%S}] 一時エラー検知・5秒後に自動復帰します: {e}")
        traceback.print_exc()
        time.sleep(5)
