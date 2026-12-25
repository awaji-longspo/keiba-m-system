import duckdb
import pandas as pd
import lightgbm as lgb
from sklearn.calibration import CalibratedClassifierCV
import warnings
import time

# Suppress lightgbm/sklearn warnings for cleaner output
warnings.filterwarnings("ignore")

class KeibaMLawModel:
    def __init__(self, db_path: str):
        self.db_path = db_path
        # 鉄の掟: オッズ・人気は絶対に含めない。Mの法則とレース展開のみ。
        self.features = [
            'interval_days', 'career_runs', 'runs_in_current_prep',
            'prev_stress_index', 'is_rebound_risk', 'unlucky_loss_score',
            'dist_diff', 'is_dist_shorten', 'is_dist_lengthen',
            'score_c', 'score_s', 'score_l', 'score_m',
            'failed_frontrunner_rebound_prob', 'forward_pos_shock_prob',
            'tactical_hold_shock_prob', 'crowding_prob',
            'c_type_thrive_score', 's_type_suffocation_risk',
            's_type_liberation_upside', 'l_type_flow_score',
            's_type_front_rebound', 'c_type_shorten_stalk'
        ]
        self.model = None

    def _get_conn(self, read_only=True):
        for i in range(10):
            try:
                return duckdb.connect(self.db_path, read_only=read_only)
            except duckdb.IOException as e:
                if i < 9:
                    time.sleep(0.5)
                else:
                    raise e
                    
    def fetch_training_data(self) -> pd.DataFrame:
        query = f"""
            SELECT 
                f.*, 
                p.score_c, p.score_s, p.score_l, p.score_m, 
                r.finish_pos
            FROM m_features f
            JOIN race_results r ON f.race_id = r.race_id AND f.horse_id = r.horse_id
            LEFT JOIN m_personality_scores p ON f.horse_id = p.horse_id
            WHERE f.race_id NOT IN (SELECT race_id FROM races WHERE date = current_date())
        """
        conn = self._get_conn()
        df = conn.execute(query).df()
        conn.close()
        return df

    def train(self):
        df = self.fetch_training_data()
        if df.empty or len(df) < 20:
            raise ValueError("Insufficient training data. Please seed more historical data.")

        # 欠損値埋め
        df.fillna(0, inplace=True)
        
        # ターゲット変数: 1着(Win)かどうか
        X = df[self.features]
        y = (df['finish_pos'] == 1).astype(int)

        # LightGBM Baseline Model (LogLoss最適化)
        base_estimator = lgb.LGBMClassifier(
            n_estimators=50, 
            learning_rate=0.1, 
            min_child_samples=5,
            objective='binary',
            random_state=42
        )
        
        # 確率のキャリブレーション (Sigmoid) -> P_true の精度向上
        self.model = CalibratedClassifierCV(estimator=base_estimator, method='sigmoid', cv=2)
        self.model.fit(X, y)

    def predict(self, race_id: str) -> pd.DataFrame:
        if self.model is None:
            raise RuntimeError("Model is not trained yet.")

        query = f"""
            SELECT 
                f.horse_id, f.*, 
                p.score_c, p.score_s, p.score_l, p.score_m
            FROM m_features f
            LEFT JOIN m_personality_scores p ON f.horse_id = p.horse_id
            WHERE f.race_id = '{race_id}'
        """
        conn = self._get_conn()
        df = conn.execute(query).df()
        conn.close()

        if df.empty:
            return pd.DataFrame()

        df.fillna(0, inplace=True)
        X = df[self.features]
        
        # キャリブレーション済みモデルによる True Probability の推論
        probs = self.model.predict_proba(X)[:, 1] # Class 1 (Win) prob
        df['p_true'] = probs
        
        return df[['horse_id', 'p_true']]
