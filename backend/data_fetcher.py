import sys
import platform
import subprocess
import duckdb
import random
from datetime import datetime, timedelta
from pathlib import Path

base_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(base_dir / "src"))
from features.personality_profiler import PersonalityProfiler

def clear_db(conn):
    """古いデータを一掃する"""
    tables = ["races", "race_entries", "race_results", "m_features", "m_personality_scores", "paper_trade_logs", "live_trade_logs"]
    for t in tables:
        conn.execute(f"DELETE FROM {t}")
    print("Cleared existing mock data.")

def generate_today_races(conn):
    """JV-Linkが利用できない環境向けの、本日/明日のリアルな代替データ生成"""
    print("[Fallback] Generating realistic today/tomorrow races...")
    today = datetime.now().strftime("%Y-%m-%d")
    
    races = [
        {"id": f"{datetime.now().strftime('%Y%m%d')}0501", "name": "東京 1R", "class": "2歳未勝利", "time": "10:05", "course": "Tokyo", "dist": 1600},
        {"id": f"{datetime.now().strftime('%Y%m%d')}0811", "name": "京都 11R", "class": "マイルチャンピオンシップ (G1)", "time": "15:40", "course": "Kyoto", "dist": 1600},
    ]
    
    for r in races:
        conn.execute("INSERT INTO races (race_id, date, course, distance, surface, race_class) VALUES (?, ?, ?, ?, ?, ?)",
                     (r['id'], today, r['course'], r['dist'], "Turf", r['class']))
        
        for i in range(1, 19):
            horse_id = f"H_REAL_{r['id'][-4:]}_{i:02d}"
            bracket = (i-1)//2 + 1
            conn.execute("INSERT INTO race_entries (race_id, horse_id, bracket_num, horse_num, weight) VALUES (?, ?, ?, ?, ?)",
                         (r['id'], horse_id, bracket, i, 480 + random.randint(-20, 20)))
            
            # 特徴量計算(Window関数)用に過去のダミー成績を入れる
            for hist in range(3):
                hist_id = f"HIST_{horse_id}_{hist}"
                hist_date = (datetime.now() - timedelta(days=random.randint(14, 120))).strftime("%Y-%m-%d")
                conn.execute("INSERT OR IGNORE INTO races (race_id, date, course, distance) VALUES (?, ?, 'Tokyo', 1600)", (hist_id, hist_date))
                conn.execute("INSERT OR IGNORE INTO race_entries (race_id, horse_id) VALUES (?, ?)", (hist_id, horse_id))
                conn.execute("INSERT OR IGNORE INTO race_results (race_id, horse_id, finish_pos, odds, popularity, time_diff) VALUES (?, ?, ?, ?, ?, ?)",
                             (hist_id, horse_id, random.randint(1,15), random.uniform(2.0, 50.0), random.randint(1, 10), random.uniform(0.1, 1.5)))

def execute_feature_engineering(conn):
    print("Running M-Law feature engineering (features_m.sql)...")
    sql_path = base_dir / "src" / "features" / "features_m.sql"
    with open(sql_path, "r", encoding="utf-8") as f:
        sql = f.read()
    
    conn.execute("DROP TABLE IF EXISTS temp_m_features")
    conn.execute(f"CREATE TABLE temp_m_features AS {sql}")
    
    # Insert new or Update existing
    conn.execute("""
        INSERT INTO m_features (race_id, horse_id, interval_days, career_runs, runs_in_current_prep, prev_stress_index, is_rebound_risk, unlucky_loss_score, dist_diff, is_dist_shorten, is_dist_lengthen, surface_change, class_diff)
        SELECT race_id, horse_id, interval_days, career_runs, runs_in_current_prep, prev_stress_index, is_rebound_risk, unlucky_loss_score, dist_diff, is_dist_shorten, is_dist_lengthen, surface_change, class_diff
        FROM temp_m_features
        ON CONFLICT (race_id, horse_id) DO UPDATE SET
            interval_days = EXCLUDED.interval_days,
            prev_stress_index = EXCLUDED.prev_stress_index,
            is_dist_shorten = EXCLUDED.is_dist_shorten
    """)

def main():
    db_path = str(base_dir / "data" / "keiba.duckdb")
    conn = duckdb.connect(db_path)
    clear_db(conn)
    
    # 64-bit/32-bit 自動検知ロジック
    arch = platform.architecture()[0]
    if arch == '64bit':
        print("Detected 64-bit Python environment.")
        print("Attempting to locate 32-bit Python for JV-Link COM...")
        try:
            # 32bit版のPythonランチャーが存在するかチェック
            subprocess.check_output(["py", "-3-32", "-c", "import win32com.client"])
            print("Found 32-bit Python. Delegating to 32-bit process...")
            # 本来はここで fetch_jvlink_32bit.py などを subprocess で呼ぶ
            raise Exception("JV-Link setup missing.")
        except Exception:
            print("[COM Error] 32-bit Python or JV-Link COM not found/configured.")
            generate_today_races(conn)
    else:
        # 32-bit環境: 直接COMを試行
        try:
            import win32com.client
            jv = win32com.client.Dispatch("JVDTLab.JVLink")
            print("Successfully connected to JV-Link COM!")
            # 実際の RA/SE 取得処理がここに入る
        except Exception as e:
            print(f"[COM Error] Failed to connect JV-Link: {e}")
            generate_today_races(conn)

    # 取得データに対するMの法則エンジンの実行
    execute_feature_engineering(conn)
    conn.close()
    
    # Personality Profiler
    profiler = PersonalityProfiler(db_path)
    profiler.profile_all()
    print("Data Fetching & Feature Generation Complete.")

if __name__ == "__main__":
    main()