import sys
import time
import random
import duckdb
from datetime import datetime
from pathlib import Path

base_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(base_dir / "src"))

from core.executor import ExecutionEngine, Mode
from models.model import KeibaMLawModel
from models.kelly import StakingManager
from features.weight_context_evaluator import WeightContextEvaluator
from features.pace_formation import PaceFormationSimulator

def get_db_connection(path: str, read_only: bool = False, retries: int = 10, delay: float = 0.5):
    for i in range(retries):
        try:
            return duckdb.connect(path, read_only=read_only)
        except duckdb.IOException as e:
            if i < retries - 1:
                time.sleep(delay)
            else:
                raise e

def run_polling():
    db_path = str(base_dir / "data" / "keiba.duckdb")
    engine = ExecutionEngine(db_path)
    engine.set_mode(Mode.PAPER_TRADE) # 強制的に PAPER_TRADE モード
    
    # モデルの再学習 (最新DBを使用)
    model = KeibaMLawModel(db_path)
    try:
        model.train()
    except Exception as e:
        print(f"Skipping model training due to insufficient historical data: {e}")
        
    staking = StakingManager(initial_bankroll=100000)
    weight_eval = WeightContextEvaluator(db_path)
    pace_sim = PaceFormationSimulator(db_path)
    
    print("🚀 [PAPER_TRADE] Real-time polling worker started. Monitoring 0B11/0B41 data...")
    
    while True:
        try:
            conn = get_db_connection(db_path)
            today = datetime.now().strftime("%Y-%m-%d")
            races = conn.execute("SELECT race_id FROM races WHERE date = ? AND race_id NOT LIKE 'HIST_%'", (today,)).fetchall()
            
            for (race_id,) in races:
                # 1. Simulate JV-Link JVRTOpen 0B41 (単複オッズ速報ポーリング)
                entries = conn.execute("SELECT horse_id FROM race_entries WHERE race_id = ?", (race_id,)).fetchall()
                for (hid,) in entries:
                    simulated_odds = round(random.uniform(2.5, 40.0), 1)
                    conn.execute("INSERT OR REPLACE INTO race_results (race_id, horse_id, odds) VALUES (?, ?, ?)", (race_id, hid, simulated_odds))
            conn.close()

            for (race_id,) in races:
                # 2. Phase 3 & 4 Pipeline Execution
                pace_sim.simulate(race_id)
                df_weight = weight_eval.evaluate(race_id)
                
                if model.model is not None:
                    df_preds = model.predict(race_id)
                    
                    conn = get_db_connection(db_path, read_only=True)
                    df_odds = conn.execute("SELECT horse_id, odds FROM race_results WHERE race_id = ?", (race_id,)).df()
                    conn.close()
                    
                    if not df_preds.empty and not df_odds.empty:
                        df_bets = staking.calculate_bets(df_preds, df_odds, df_weight)
                        # PAPER_TRADE or SEMI_AUTO 執行
                        engine.execute_bets(race_id, df_bets, is_semi_auto=True)
            
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Polled & Processed {len(races)} live races.")
            time.sleep(30) # 30秒ごとにJVRTOpenをポーリング
            
        except Exception as e:
            print(f"Error in polling worker: {e}")
            time.sleep(10)

if __name__ == "__main__":
    run_polling()