import pandas as pd

class StakingManager:
    def __init__(self, initial_bankroll: float, max_drawdown_pct: float = 0.2, kelly_fraction: float = 0.25):
        self.initial_bankroll = initial_bankroll
        self.current_bankroll = initial_bankroll
        self.max_drawdown_pct = max_drawdown_pct
        self.kelly_fraction = kelly_fraction
        
    def calculate_bets(self, df_predictions: pd.DataFrame, df_odds: pd.DataFrame, df_weight: pd.DataFrame) -> pd.DataFrame:
        """
        P_true と現在オッズから期待値を算出し、Kelly基準に則って買い目を算出する。
        """
        # データの結合
        df = df_predictions.merge(df_odds, on='horse_id').merge(df_weight, on='horse_id')
        
        # Iron Rule 2: Post-Inference Expected Value calculation
        df['ev'] = df['p_true'] * df['odds']
        
        # Calculate Kelly Criterion ( f = (bp - q) / b )
        # b = odds - 1 (decimal odds profit), p = probability, q = 1 - p
        df['b'] = df['odds'] - 1.0
        df['b'] = df['b'].replace(0, 0.01) # Zero division avoidance
        
        df['kelly_f'] = ((df['b'] * df['p_true']) - (1.0 - df['p_true'])) / df['b']
        df['kelly_f'] = df['kelly_f'].clip(lower=0.0) # 負の値は0（ベットしない）
        
        # Fractional Kelly (alpha = 0.25)
        df['fractional_kelly'] = df['kelly_f'] * self.kelly_fraction
        
        # Daily Stop-Loss Cap (最大ドローダウン制御)
        min_allowed_bankroll = self.initial_bankroll * (1.0 - self.max_drawdown_pct)
        if self.current_bankroll < min_allowed_bankroll:
            df['bet_amount'] = 0.0
            df['status'] = "STOP_LOSS_HALT"
            return self._format_result(df)

        def determine_bet(row):
            # Iron Rule: 臨戦過程（馬体重など）による見送り判定
            if "VETO" in row['context_label']:
                return 0.0, "VETO_BY_WEIGHT_CONTEXT"
            # Iron Rule: 期待値 1.25 以上のものに最適化
            if row['ev'] <= 1.25:
                return 0.0, "LOW_EV_SKIP"
            if row['fractional_kelly'] <= 0:
                return 0.0, "NEGATIVE_KELLY_SKIP"
                
            bet = self.current_bankroll * row['fractional_kelly']
            # 馬券は100円単位
            bet_rounded = round(bet / 100) * 100
            
            if bet_rounded < 100:
                return 0.0, "INSUFFICIENT_KELLY_EDGE"
                
            return bet_rounded, "APPROVED"

        # ベット金額の適用
        results = df.apply(determine_bet, axis=1, result_type='expand')
        df['bet_amount'] = results[0]
        df['status'] = results[1]
        
        return self._format_result(df)

    def _format_result(self, df: pd.DataFrame) -> pd.DataFrame:
        cols = ['horse_id', 'odds', 'p_true', 'ev', 'context_label', 'fractional_kelly', 'bet_amount', 'status']
        return df[cols].sort_values('ev', ascending=False).reset_index(drop=True)
