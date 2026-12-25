import duckdb
import pandas as pd
import numpy as np

class PaceFormationSimulator:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def simulate(self, race_id: str):
        conn = duckdb.connect(self.db_path)
        
        # Mの法則の交互作用特徴量カラムが存在しない場合は追加
        interaction_cols = [
            "c_type_thrive_score", "s_type_suffocation_risk",
            "s_type_liberation_upside", "l_type_flow_score",
            "s_type_front_rebound", "c_type_shorten_stalk"
        ]
        for col in interaction_cols:
            try:
                conn.execute(f"ALTER TABLE m_features ADD COLUMN {col} FLOAT")
            except Exception:
                pass # すでに存在する場合は無視
                
        # 必要なデータを結合して取得
        query = f"""
            SELECT 
                e.horse_id, 
                e.bracket_num,
                f.dist_diff,
                f.is_dist_shorten,
                p.score_c, p.score_s, p.score_l, p.score_m,
                -- 過去の着順（擬似的に前走の位置取りとして利用）
                (SELECT finish_pos FROM race_results rr
                 JOIN races r ON rr.race_id = r.race_id
                 WHERE rr.horse_id = e.horse_id AND r.date < (SELECT date FROM races WHERE race_id = '{race_id}')
                 ORDER BY r.date DESC LIMIT 1) as prev_finish_pos
            FROM race_entries e
            JOIN m_features f ON e.race_id = f.race_id AND e.horse_id = f.horse_id
            LEFT JOIN m_personality_scores p ON e.horse_id = p.horse_id
            WHERE e.race_id = '{race_id}'
        """
        df = conn.execute(query).df()
        
        # 前走データがない場合は中央値で埋める
        df['prev_finish_pos'] = df['prev_finish_pos'].fillna(9)
        
        # 1. Position Shock Probability Estimators (0.0 - 1.0)
        # 逃げられなかった逃げ馬の反撃: Sタイプ気性で前走凡退（後方に沈んだ）、かつ今回内枠(1-3)
        df['failed_frontrunner_rebound_prob'] = np.where(
            (df['score_s'] > 0.4) & (df['prev_finish_pos'] > 6) & (df['bracket_num'] <= 3),
            np.clip(df['score_s'] * 1.5, 0.0, 1.0), 0.0
        )
        
        # 差し→先行の位置取りショック: 普段後方（前走二桁着順など）、距離延長、内枠
        df['forward_pos_shock_prob'] = np.where(
            (df['prev_finish_pos'] >= 9) & (df['dist_diff'] > 0) & (df['bracket_num'] <= 3),
            0.8, 0.0
        )
        
        # 先行→短縮差しの位置取りショック: 前走好走（先行）、距離短縮
        df['tactical_hold_shock_prob'] = np.where(
            (df['prev_finish_pos'] <= 5) & (df['is_dist_shorten'] == 1),
            np.clip(df['score_c'] * 1.2, 0.0, 1.0), 0.0
        )
        
        # 2. Dynamic Early Speed Score (ESS) & Crowding
        # Baseline ESS: 着順が良いほど前に行けたと仮定 + Sタイプの主張力
        df['baseline_ess'] = 10.0 - df['prev_finish_pos'] + (df['score_s'] * 5.0)
        
        # ESSのアジャスト
        df['adjusted_ess'] = df['baseline_ess'] + \
                             (df['failed_frontrunner_rebound_prob'] * 4.0) + \
                             (df['forward_pos_shock_prob'] * 3.0) - \
                             (df['tactical_hold_shock_prob'] * 3.0)
                             
        # レース全体のペースと馬群バラけ度
        predicted_pace_index = df['adjusted_ess'].sum() / len(df)
        pack_dispersion_score = df['adjusted_ess'].std() # 分散大 = 縦長、分散小 = 団子
        if pd.isna(pack_dispersion_score) or pack_dispersion_score == 0: 
            pack_dispersion_score = 1.0
            
        # 揉まれ確率 (団子ペースほど高く、内枠ほど高い)
        base_crowding = np.clip(1.0 - (pack_dispersion_score / 8.0), 0.1, 1.0)
        df['crowding_prob'] = base_crowding * np.where(df['bracket_num'] <= 4, 1.2, 0.8)
        df['crowding_prob'] = np.clip(df['crowding_prob'], 0.0, 1.0)
        
        # 3. Personality × Crowding/Shock Interaction Terms
        df['c_type_thrive_score'] = df['score_c'] * df['crowding_prob']
        df['s_type_suffocation_risk'] = df['score_s'] * df['crowding_prob']
        df['s_type_liberation_upside'] = df['score_s'] * (1.0 - df['crowding_prob']) * (df['bracket_num'] <= 3).astype(int)
        df['l_type_flow_score'] = df['score_l'] * (1.0 - df['crowding_prob'])
        df['s_type_front_rebound'] = df['score_s'] * df['failed_frontrunner_rebound_prob']
        df['c_type_shorten_stalk'] = df['score_c'] * df['tactical_hold_shock_prob']
        
        # レース情報の更新 (races)
        conn.execute(
            f"UPDATE races SET pace_index = ?, pack_dispersion_score = ? WHERE race_id = ?",
            (float(predicted_pace_index), float(pack_dispersion_score), race_id)
        )
        
        # 各馬の特徴量更新 (m_features)
        for _, row in df.iterrows():
            conn.execute(f"""
                UPDATE m_features SET
                    failed_frontrunner_rebound_prob = ?,
                    forward_pos_shock_prob = ?,
                    tactical_hold_shock_prob = ?,
                    crowding_prob = ?,
                    c_type_thrive_score = ?,
                    s_type_suffocation_risk = ?,
                    s_type_liberation_upside = ?,
                    l_type_flow_score = ?,
                    s_type_front_rebound = ?,
                    c_type_shorten_stalk = ?
                WHERE race_id = ? AND horse_id = ?
            """, (
                row['failed_frontrunner_rebound_prob'], row['forward_pos_shock_prob'],
                row['tactical_hold_shock_prob'], row['crowding_prob'],
                row['c_type_thrive_score'], row['s_type_suffocation_risk'],
                row['s_type_liberation_upside'], row['l_type_flow_score'],
                row['s_type_front_rebound'], row['c_type_shorten_stalk'],
                race_id, row['horse_id']
            ))
            
        conn.close()
        
        return {
            "pace_index": predicted_pace_index,
            "dispersion_score": pack_dispersion_score,
            "df": df
        }

