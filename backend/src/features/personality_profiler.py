import duckdb
import pandas as pd
from datetime import datetime
import hashlib

class PersonalityProfiler:
    def __init__(self, db_path: str):
        self.db_path = db_path
        
    def _get_sire_priors(self, horse_id: str) -> dict:
        """
        Returns mock Bayesian priors for Sire/Broodmare-Sire profiling.
        In a real scenario, this would query a sire_stats table.
        Here we generate deterministic pseudo-random priors (0.3 to 0.7) based on horse_id.
        """
        h = int(hashlib.md5(horse_id.encode()).hexdigest(), 16)
        return {
            "c": 0.3 + (h % 40) / 100.0,
            "s": 0.3 + ((h >> 4) % 40) / 100.0,
            "l": 0.3 + ((h >> 8) % 40) / 100.0,
            "m": 0.3 + ((h >> 12) % 40) / 100.0,
        }

    def profile_all(self):
        conn = duckdb.connect(self.db_path)
        
        # Get horse history for horses that have entry records
        query = """
            SELECT 
                e.horse_id,
                r.date,
                r.distance,
                r.course,
                e.bracket_num,
                res.finish_pos,
                res.time_diff,
                res.odds,
                res.popularity,
                LAG(r.distance) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_distance,
                CAST(r.date - LAG(r.date) OVER (PARTITION BY e.horse_id ORDER BY r.date) AS INTEGER) as interval_days
            FROM race_entries e
            JOIN races r ON e.race_id = r.race_id
            JOIN race_results res ON e.race_id = res.race_id AND e.horse_id = res.horse_id
            ORDER BY e.horse_id, r.date
        """
        history = conn.execute(query).df()
        
        scores = {}
        # Iterate per horse
        for horse_id, group in history.groupby("horse_id"):
            career_runs = len(group)
            if career_runs == 0:
                continue
                
            c_points, s_points, l_points, m_points = 0.0, 0.0, 0.0, 0.0
            
            for _, row in group.iterrows():
                # score_c (Concentration): Shortening distance, Inner gate(1-3), Tight finish(<=0.2s)
                if not pd.isna(row['prev_distance']) and row['distance'] < row['prev_distance']:
                    if not pd.isna(row['finish_pos']) and row['finish_pos'] <= 3: c_points += 1.0
                if pd.notna(row['bracket_num']) and row['bracket_num'] <= 3 and pd.notna(row['finish_pos']) and row['finish_pos'] <= 3: c_points += 0.5
                if not pd.isna(row['time_diff']) and row['time_diff'] <= 0.2 and pd.notna(row['finish_pos']) and row['finish_pos'] <= 3: c_points += 1.0
                
                # score_s (Struggle/Initiative): Outer gates(6-8), Layoffs(>=60d)
                if pd.notna(row['bracket_num']) and row['bracket_num'] >= 6 and pd.notna(row['finish_pos']) and row['finish_pos'] <= 3: s_points += 1.0
                if not pd.isna(row['interval_days']) and row['interval_days'] >= 60 and pd.notna(row['finish_pos']) and row['finish_pos'] <= 3: s_points += 1.0
                
                # score_l (Length/Stamina): Lengthening distance, Long straight courses
                if not pd.isna(row['prev_distance']) and row['distance'] > row['prev_distance'] and pd.notna(row['finish_pos']) and row['finish_pos'] <= 3: l_points += 1.0
                if row['course'] in ['Tokyo', 'Niigata', 'Hanshin'] and pd.notna(row['finish_pos']) and row['finish_pos'] <= 3: l_points += 1.0
                
                # score_m (Mass/Stability): Low variance, consistent placement even without top popularity
                if pd.notna(row['finish_pos']) and row['finish_pos'] <= 5 and pd.notna(row['popularity']) and row['popularity'] >= 3: m_points += 1.0
            
            # Normalize raw scores to 0.0 - 1.0 range
            max_possible = max(career_runs * 1.5, 1.0)
            raw_c = min(c_points / max_possible, 1.0)
            raw_s = min(s_points / max_possible, 1.0)
            raw_l = min(l_points / max_possible, 1.0)
            raw_m = min(m_points / max_possible, 1.0)
            
            # Bayesian smoothing for < 5 runs
            if career_runs < 5:
                priors = self._get_sire_priors(horse_id)
                weight_actual = career_runs / 5.0
                weight_prior = 1.0 - weight_actual
                
                final_c = (raw_c * weight_actual) + (priors['c'] * weight_prior)
                final_s = (raw_s * weight_actual) + (priors['s'] * weight_prior)
                final_l = (raw_l * weight_actual) + (priors['l'] * weight_prior)
                final_m = (raw_m * weight_actual) + (priors['m'] * weight_prior)
            else:
                final_c, final_s, final_l, final_m = raw_c, raw_s, raw_l, raw_m
                
            scores[horse_id] = (final_c, final_s, final_l, final_m)
            
        # Bulk Upsert to DB
        now = datetime.now()
        for horse_id, (c, s, l, m) in scores.items():
            conn.execute("""
                INSERT OR REPLACE INTO m_personality_scores (horse_id, score_c, score_s, score_l, score_m, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (horse_id, float(c), float(s), float(l), float(m), now))
            
        conn.close()
        print(f"M-Law Personality Profiler: Updated {len(scores)} horses.")

if __name__ == "__main__":
    profiler = PersonalityProfiler("backend/data/keiba.duckdb")
    profiler.profile_all()