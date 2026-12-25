import os
import duckdb
import random
from datetime import datetime

def main():
    # Ensure data directory exists
    os.makedirs("backend/data", exist_ok=True)
    db_path = "backend/data/keiba.duckdb"
    
    print(f"Connecting to DuckDB at {db_path}...")
    conn = duckdb.connect(db_path)
    
    # Read and execute schema
    schema_path = "backend/src/core/schema.sql"
    with open(schema_path, "r", encoding="utf-8") as f:
        schema = f.read()
        
    conn.execute(schema)
    print("Schema executed successfully.")
    
    # Seed mock data
    race_id = "202611220501" # Mock race ID for today
    date = "2026-11-22"
    
    # Insert mock race
    conn.execute("""
        INSERT OR REPLACE INTO races (race_id, date, course, distance, surface, race_class, pace_index, pack_dispersion_score)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (race_id, date, "Tokyo", 1600, "Turf", "G1", 1.15, 0.82))
    
    print(f"Inserted mock race: {race_id}")
    
    # Insert 18 mock horses
    for i in range(1, 19):
        horse_id = f"H{i:04d}"
        bracket = (i-1)//2 + 1
        
        # race_entries
        conn.execute("""
            INSERT OR REPLACE INTO race_entries (race_id, horse_id, bracket_num, horse_num, jockey_id, weight)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (race_id, horse_id, bracket, i, f"J{i:02d}", 480 + random.randint(-20, 20)))
        
        # m_features
        conn.execute("""
            INSERT OR REPLACE INTO m_features (
                race_id, horse_id, interval_days, career_runs, runs_in_current_prep, is_first_time_condition,
                prev_stress_index, prev_pace_burden, is_rebound_risk, unlucky_loss_score,
                dist_diff, is_dist_shorten, is_dist_lengthen, surface_change, class_diff,
                failed_frontrunner_rebound_prob, forward_pos_shock_prob, tactical_hold_shock_prob, crowding_prob
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            race_id, horse_id, random.randint(14, 180), random.randint(2, 20), random.randint(1, 5), random.choice([0, 1]),
            random.uniform(0.5, 3.5), random.uniform(0.8, 1.2), random.choice([0, 1]), random.uniform(0.0, 1.0),
            random.choice([-400, -200, 0, 200, 400]), random.choice([0, 1]), random.choice([0, 1]), 0, 0,
            random.uniform(0, 1), random.uniform(0, 1), random.uniform(0, 1), random.uniform(0, 1)
        ))
        
        # m_personality_scores
        conn.execute("""
            INSERT OR REPLACE INTO m_personality_scores (horse_id, score_c, score_s, score_l, score_m, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (horse_id, random.uniform(0,1), random.uniform(0,1), random.uniform(0,1), random.uniform(0,1), datetime.now()))
        
    print("Inserted 18 mock horses entries, features, and personality scores.")
    
    # Query test to verify DB
    entries_count = conn.execute("SELECT count(*) FROM race_entries WHERE race_id = ?", (race_id,)).fetchone()[0]
    print(f"Verification: Total entries in mock race '{race_id}': {entries_count}")
    
    sample_c = conn.execute("SELECT score_c FROM m_personality_scores LIMIT 1").fetchone()[0]
    print(f"Verification: Sample personality score (C): {sample_c:.4f}")
    
    conn.close()
    print("Database connection closed. Seed completed successfully.")

if __name__ == "__main__":
    main()