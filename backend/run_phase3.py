import sys
from pathlib import Path
_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = Path(__file__).resolve().parent
for _d in (str(_ROOT), str(_BACKEND), str(_BACKEND / "src")):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import sys
import os
import duckdb
import pandas as pd

# Path setup to import src modules
sys.path.insert(0, os.path.abspath("backend/src"))

from features.pace_formation import PaceFormationSimulator
from features.weight_context_evaluator import WeightContextEvaluator

def main():
    db_path = str(_BACKEND / "data" / "keiba.duckdb")
    race_id = "202611220501"
    
    print(f"--- Running Phase 3: Pace Formation Simulator ---")
    pace_sim = PaceFormationSimulator(db_path)
    pace_result = pace_sim.simulate(race_id)
    
    print(f"Race Pace Index: {pace_result['pace_index']:.2f}")
    print(f"Pack Dispersion Score (縦長/団子度): {pace_result['dispersion_score']:.2f}")
    
    # DBから更新された特徴量を検証表示
    conn = duckdb.connect(db_path)
    df_features = conn.execute(f"""
        SELECT horse_id, 
               failed_frontrunner_rebound_prob, forward_pos_shock_prob, tactical_hold_shock_prob,
               crowding_prob, c_type_thrive_score, s_type_liberation_upside
        FROM m_features WHERE race_id = '{race_id}' LIMIT 5
    """).df()
    print("\n[Validation] Pace & Formation Shock Features (Sample 5 rows):")
    print(df_features)
    
    print(f"\n--- Running Phase 3: Weight Context Evaluator ---")
    weight_eval = WeightContextEvaluator(db_path)
    df_weights = weight_eval.evaluate(race_id)
    
    print("\n[Validation] Pre-Race Weight Context Evaluation (Sample matching specific labels + NORMAL):")
    # Show some special labels if any, else just head
    special_labels = df_weights[df_weights['context_label'] != 'NORMAL']
    if not special_labels.empty:
        print(special_labels.head(10))
        # Add a couple normal ones for contrast
        normals = df_weights[df_weights['context_label'] == 'NORMAL'].head(3)
        print(normals)
    else:
        print("No special context triggered, showing sample:")
        print(df_weights.head(10))
        
    conn.close()
    print("\nPhase 3 execution completed successfully.")

if __name__ == "__main__":
    # Pandas display options to show all columns beautifully
    pd.set_option('display.max_columns', None)
    pd.set_option('display.width', 1000)
    main()