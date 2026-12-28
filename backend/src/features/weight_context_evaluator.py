import pandas as pd
import duckdb
import time

class WeightContextEvaluator:
    def __init__(self, db_path: str):
        self.db_path = db_path
        
    def _get_conn(self, read_only=False):
        for i in range(10):
            try:
                return duckdb.connect(self.db_path, read_only=read_only)
            except duckdb.IOException as e:
                if i < 9:
                    time.sleep(0.5)
                else:
                    raise e
                    
    def evaluate(self, race_id: str) -> pd.DataFrame:
        conn = self._get_conn(read_only=False)
        
        # 現在の馬体重と前走馬体重、その他Mの法則コンテキストの取得
        query = f"""
            SELECT 
                e.horse_id,
                e.weight as current_weight,
                f.interval_days,
                f.prev_stress_index,
                f.is_dist_shorten,
                -- 前走の馬体重を取得
                (SELECT weight FROM race_entries re
                 JOIN races r ON re.race_id = r.race_id
                 WHERE re.horse_id = e.horse_id AND r.date < (SELECT date FROM races WHERE race_id = '{race_id}')
                 ORDER BY r.date DESC LIMIT 1) as prev_weight,
                (SELECT finish_pos FROM race_results rr
                 JOIN races r ON rr.race_id = r.race_id
                 WHERE rr.horse_id = e.horse_id AND r.date < (SELECT date FROM races WHERE race_id = '{race_id}')
                 ORDER BY r.date DESC LIMIT 1) as prev_finish_pos
            FROM race_entries e
            JOIN m_features f ON e.race_id = f.race_id AND e.horse_id = f.horse_id
            WHERE e.race_id = '{race_id}'
        """
        df = conn.execute(query).df()
        conn.close()
        
        # 欠損補完
        df['prev_weight'] = df['prev_weight'].fillna(df['current_weight'])
        df['prev_finish_pos'] = df['prev_finish_pos'].fillna(9)
        df['weight_diff'] = df['current_weight'] - df['prev_weight']
        
        results = []
        for _, row in df.iterrows():
            label = "NORMAL"
            wd = row['weight_diff']
            days = row['interval_days']
            stress = row['prev_stress_index']
            shorten = row['is_dist_shorten']
            prev_pos = row['prev_finish_pos']
            
            # 条件分岐 (SPEC.md Phase 4 に準拠)
            if pd.notna(days) and days >= 60:
                if 4 <= wd <= 14:
                    label = "OPTIMAL_RECOVERY"
                elif wd <= -4:
                    label = "LAYOFF_WASTING"
            elif pd.notna(stress) and stress >= 2.5 and pd.notna(days) and days <= 28:
                if wd <= -4:
                    label = "REBOUND_DEPLETION (VETO)"
                elif 2 <= wd <= 8:
                    label = "STRESS_RECOVERED"
            elif shorten == 1 and prev_pos >= 6 and -8 <= wd <= -2:
                label = "SHARP_SHOCK"
                
            results.append({
                "horse_id": row['horse_id'],
                "current_weight": row['current_weight'],
                "weight_diff": wd,
                "context_label": label
            })
            
        return pd.DataFrame(results)

