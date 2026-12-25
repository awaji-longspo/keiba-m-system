import os
import duckdb
import random
from datetime import datetime, timedelta
import pandas as pd

def add_historical_mock_data(conn):
    # 既存のモックレース（対象レース）の出走馬を取得
    horses_query = conn.execute("SELECT DISTINCT horse_id FROM race_entries WHERE race_id = '202611220501'").fetchall()
    horses = [h[0] for h in horses_query]
    
    courses = ["Tokyo", "Nakayama", "Hanshin", "Kyoto", "Niigata"]
    surfaces = ["Turf", "Dirt"]
    
    for horse in horses:
        # 馬ごとに1〜6戦の過去履歴を作成（Window関数の検証のため）
        num_past = random.randint(1, 6)
        curr_date = datetime(2026, 11, 22)
        
        for i in range(num_past):
            days_ago = random.randint(14, 120)
            curr_date = curr_date - timedelta(days=days_ago)
            
            race_id = f"HIST_{horse}_{i}"
            date_str = curr_date.strftime("%Y-%m-%d")
            course = random.choice(courses)
            distance = random.choice([1200, 1400, 1600, 1800, 2000, 2400])
            surface = random.choice(surfaces)
            
            # races
            conn.execute("""
                INSERT OR IGNORE INTO races (race_id, date, course, distance, surface, race_class, pace_index, pack_dispersion_score)
                VALUES (?, ?, ?, ?, ?, 'G1', 1.0, 1.0)
            """, (race_id, date_str, course, distance, surface))
            
            # race_entries
            bracket = random.randint(1, 8)
            conn.execute("""
                INSERT OR IGNORE INTO race_entries (race_id, horse_id, bracket_num, horse_num, jockey_id, weight)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (race_id, horse, bracket, random.randint(1, 18), "J01", 480))
            
            # race_results
            finish_pos = random.randint(1, 18)
            pop = random.randint(1, 18)
            time_diff = random.uniform(0.0, 1.5)
            conn.execute("""
                INSERT OR IGNORE INTO race_results (race_id, horse_id, finish_pos, finish_time, odds, popularity, time_diff)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (race_id, horse, finish_pos, 90.0, pop * 2.5, pop, time_diff))
            
    print("Added past historical mock races for horses to test Window functions.")

def execute_features_m(conn):
    with open("backend/src/features/features_m.sql", "r", encoding="utf-8") as f:
        sql = f.read()
    
    # テンポラリテーブルに一括で計算結果を格納
    conn.execute("DROP TABLE IF EXISTS temp_m_features")
    conn.execute(f"CREATE TABLE temp_m_features AS {sql}")
    
    # 対象レース(202611220501)の特徴量を更新
    conn.execute("""
        UPDATE m_features
        SET interval_days = t.interval_days,
            career_runs = t.career_runs,
            runs_in_current_prep = t.runs_in_current_prep,
            prev_stress_index = t.prev_stress_index,
            is_rebound_risk = t.is_rebound_risk,
            unlucky_loss_score = t.unlucky_loss_score,
            dist_diff = t.dist_diff,
            is_dist_shorten = t.is_dist_shorten,
            is_dist_lengthen = t.is_dist_lengthen,
            surface_change = t.surface_change,
            class_diff = t.class_diff
        FROM temp_m_features t
        WHERE m_features.race_id = t.race_id AND m_features.horse_id = t.horse_id
          AND m_features.race_id = '202611220501'
    """)
    print("Executed features_m.sql and updated m_features table.")

def main():
    db_path = "backend/data/keiba.duckdb"
    conn = duckdb.connect(db_path)
    
    # 1. 過去データの投入
    add_historical_mock_data(conn)
    
    # 2. Window関数を利用したSQLでの特徴量生成
    execute_features_m(conn)
    conn.close()
    
    # 3. Mの法則パーソナリティスコアリングエンジンの実行
    import sys
    sys.path.insert(0, os.path.abspath("backend/src"))
    from features.personality_profiler import PersonalityProfiler
    
    profiler = PersonalityProfiler(db_path)
    profiler.profile_all()
    
    # 4. バリデーション結果の表示
    conn = duckdb.connect(db_path)
    print("\n[Validation] Output of Window-function based M-Law features (Sample 5 rows):")
    df_feat = conn.execute("""
        SELECT horse_id, interval_days, career_runs, runs_in_current_prep, prev_stress_index, 
               is_rebound_risk, unlucky_loss_score, dist_diff, is_dist_shorten 
        FROM m_features WHERE race_id = '202611220501' LIMIT 5
    """).df()
    print(df_feat)
    
    print("\n[Validation] Output of Personality Scores with Bayesian Blending (Sample 5 rows):")
    df_scores = conn.execute("SELECT horse_id, score_c, score_s, score_l, score_m FROM m_personality_scores LIMIT 5").df()
    print(df_scores)
    
    conn.close()

if __name__ == "__main__":
    main()