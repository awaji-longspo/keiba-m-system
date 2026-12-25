import uuid
from datetime import datetime
import duckdb
import pandas as pd

class BacktestRunner:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def run_validation(self, df_predictions: pd.DataFrame, df_odds: pd.DataFrame, df_weight: pd.DataFrame, staking_manager):
        """
        過去のデータに対するウォークフォワード検証を想定したランナー。
        （本実装では渡された推論結果を一括で処理してDBに保存します）
        """
        run_id = f"BT_RUN_{uuid.uuid4().hex[:8]}"
        now = datetime.now()
        
        # Kelly基準で買い目を算出
        df_bets = staking_manager.calculate_bets(df_predictions, df_odds, df_weight)
        
        conn = duckdb.connect(self.db_path)
        
        total_pnl = 0.0
        total_races = len(df_bets['horse_id'].unique()) # 簡易的にユニーク馬数をレース数とみなす
        
        for _, row in df_bets.iterrows():
            if row['bet_amount'] > 0:
                trade_id = f"TR_{uuid.uuid4().hex[:8]}"
                # モックとして、勝率(P_true)に基づいてランダムにPnLを擬似生成
                # 本来は実際の race_results (着順) と照合して PnL を計算する
                import random
                is_win = random.random() < row['p_true']
                pnl = (row['bet_amount'] * row['odds']) - row['bet_amount'] if is_win else -row['bet_amount']
                total_pnl += pnl
                
                conn.execute("""
                    INSERT INTO backtest_trades (trade_id, run_id, race_id, horse_id, expected_value, bet_amount, pnl)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (trade_id, run_id, 'MOCK_RACE', row['horse_id'], row['ev'], row['bet_amount'], pnl))

        # ROI / LogLoss (Mocked for demonstration)
        roi = total_pnl / max(df_bets['bet_amount'].sum(), 1.0) * 100
        log_loss = 0.45 
        
        conn.execute("""
            INSERT INTO backtest_runs (run_id, timestamp, settings, total_races, roi, log_loss)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (run_id, now, '{"alpha": 0.25}', total_races, roi, log_loss))
        
        conn.close()
        return {"run_id": run_id, "roi": roi, "total_pnl": total_pnl}
