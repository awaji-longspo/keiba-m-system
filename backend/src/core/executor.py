import uuid
from datetime import datetime
import duckdb
import pandas as pd
from typing import Dict, Any
import time

class Mode:
    BACKTEST = "BACKTEST"
    PAPER_TRADE = "PAPER_TRADE"
    LIVE_TRADE = "LIVE_TRADE"

class ExecutionEngine:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.current_mode = Mode.PAPER_TRADE
        self.kill_switch = False
        self.pending_approvals: Dict[str, Any] = {}

    def _get_conn(self, read_only=False, retries=10, delay=0.5):
        for i in range(retries):
            try:
                return duckdb.connect(self.db_path, read_only=read_only)
            except duckdb.IOException as e:
                if i < retries - 1:
                    time.sleep(delay)
                else:
                    raise e

    def set_mode(self, mode: str):
        if mode in [Mode.BACKTEST, Mode.PAPER_TRADE, Mode.LIVE_TRADE]:
            self.current_mode = mode

    def toggle_kill_switch(self, state: bool):
        self.kill_switch = state

    def execute_bets(self, race_id: str, df_bets: pd.DataFrame, is_semi_auto: bool = True):
        """
        計算された買い目テーブルを受け取り、モードに応じてPAPER/LIVEテーブルへ記録、
        またはSEMI_AUTOの承認待ちキューに格納する。
        """
        if self.kill_switch:
            return {"status": "HALTED_BY_KILL_SWITCH", "bets": []}

        if self.current_mode == Mode.BACKTEST:
            return {"status": "IGNORED_IN_BACKTEST_MODE", "bets": []}

        conn = self._get_conn()
        now = datetime.now()
        processed = []

        for _, row in df_bets.iterrows():
            if row['bet_amount'] <= 0:
                continue

            bet_id = str(uuid.uuid4())
            bet_data = {
                "bet_id": bet_id,
                "race_id": race_id,
                "horse_id": row['horse_id'],
                "ev": row['ev'],
                "amount": row['bet_amount'],
                "timestamp": now.isoformat()
            }

            if self.current_mode == Mode.PAPER_TRADE:
                # ペーパートレードは即時執行（仮想）
                conn.execute("""
                    INSERT INTO paper_trade_logs (log_id, timestamp, race_id, horse_id, expected_value, virtual_bet, virtual_pnl)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (bet_id, now, race_id, row['horse_id'], row['ev'], row['bet_amount'], 0.0))
                bet_data['status'] = "PAPER_EXECUTED"
                processed.append(bet_data)

            elif self.current_mode == Mode.LIVE_TRADE:
                if is_semi_auto:
                    # ワンタップ承認待ち
                    self.pending_approvals[bet_id] = bet_data
                    bet_data['status'] = "PENDING_APPROVAL"
                    processed.append(bet_data)
                else:
                    # 完全自動執行
                    conn.execute("""
                        INSERT INTO live_trade_logs (log_id, timestamp, race_id, horse_id, expected_value, actual_bet, actual_pnl, status)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (bet_id, now, race_id, row['horse_id'], row['ev'], row['bet_amount'], 0.0, "EXECUTED"))
                    bet_data['status'] = "LIVE_EXECUTED"
                    processed.append(bet_data)

        conn.close()
        return {"status": "PROCESSED", "bets": processed}

    def approve_bet(self, bet_id: str):
        if self.kill_switch:
            raise RuntimeError("Kill switch is ACTIVE. Cannot approve.")
            
        if bet_id not in self.pending_approvals:
            raise ValueError("Bet ID not found in pending approvals.")

        bet = self.pending_approvals.pop(bet_id)
        now = datetime.now()
        
        conn = self._get_conn()
        conn.execute("""
            INSERT INTO live_trade_logs (log_id, timestamp, race_id, horse_id, expected_value, actual_bet, actual_pnl, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (bet['bet_id'], now, bet['race_id'], bet['horse_id'], bet['ev'], bet['amount'], 0.0, "SEMI_AUTO_APPROVED"))
        conn.close()
        
        return {"status": "APPROVED", "bet_id": bet_id}
