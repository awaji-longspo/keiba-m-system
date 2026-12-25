# Project Name: Keiba M-Law & Utility-Driven AI System (Master Spec v3.1)

## 1. Core Philosophy & Modeling Iron Rules
Build a full-stack horse racing analytics, forecasting, and tri-mode betting management system fusing **Imairi Masahiro's "M-Law" (Mの法則)** with **Expected Value (EV) Modeling**.

1. **NEVER use current race `odds` or `popularity` as ML input features**: Predict true probability ($P_{true}$) purely from M-Law dynamics, horse capability, and race pace/formation.
2. **Post-Inference Expected Value**: Calculate $EV = P_{true} \times \text{Current Odds}$ strictly *after* ML inference.
3. **Optimize for ROI & Calibration, NOT AUC**: Tune models using LogLoss and simulated ROI on $EV > 1.25$ selections.
4. **Quantify "Strong in Defeat" (負けて強し)**: Reward horses that suffered high pace burdens, wide trips, or unlucky losses without losing mental freshness.

## 2. M-Law Feature Engineering (`m_features`)
- **Freshness (鮮度)**: `interval_days`, `career_runs`, `runs_in_current_prep` (post-60-day rest counter), `is_first_time_condition`.
- **Stress & Rebound (疲労・バウンド)**: `prev_stress_index` (`prev_popularity / prev_finish_pos`), `prev_pace_burden`, `is_rebound_risk`, `unlucky_loss_score`.
- **Shock Triggers (ショック)**: `dist_diff`, `is_dist_shorten`, `is_dist_lengthen`, `surface_change`, `class_diff`.
- **C / S / L / M Personality Profiling (`m_personality_scores`)**: Continuous scores (0.0–1.0) using Bayesian smoothing (blending Sire/Broodmare-Sire priors when `career_runs < 5`):
  - `score_c` (Concentration): Strong in distance shortening, inner gates (1-3), tight finishes (`time_diff <= 0.2s`).
  - `score_s` (Struggle/Initiative): Strong in outer gates (6-8), front-running (4th corner <= 3), class-up, fresh layoffs (`>= 60d`).
  - `score_l` (Length/Stamina): Strong in distance lengthening, long-straight tracks (Tokyo, Niigata, Hanshin-outer).
  - `score_m` (Mass/Stability): Low variance, consistent performance relative to market.

## 3. Pace, Formation, Position-Shock & Crowding Simulation (`pace_formation.py`)
1. **Position Shock Probability Estimators (0.0 to 1.0)**:
   - `failed_frontrunner_rebound_prob` (逃げられなかった逃げ馬の反撃): Proven front-runner forced into mid/back pack (`pos > 50%`) last race, now drawn inside (`brackets 1-3`) or facing weak early pace.
   - `forward_pos_shock_prob` (差し→先行の位置取りショック): Habitual back-runner (`1st-corner pos > 70%`) stepping up in distance (`dist_diff > 0`), drawn inside, or getting a proactive jockey switch.
   - `tactical_hold_shock_prob` (先行→短縮差しの位置取りショック): Front-runner (`1st-corner pos <= 3`) dropping in distance (`is_dist_shorten == 1`), shifting to a patient mid-pack stalking/closing role.
2. **Dynamic Early Speed Score (ESS) & Crowding (`crowding_prob`)**:
   - Adjust baseline ESS using Position Shock probabilities (elevate ESS for `failed_frontrunner_rebound_prob` / `forward_pos_shock_prob`; lower ESS for `tactical_hold_shock_prob`).
   - Recalculate `predicted_pace_index`, `pack_dispersion_score` (縦長 vs 団子), and individual `crowding_prob` (0.0–1.0).
3. **Personality × Crowding/Shock Interaction Terms**:
   - `c_type_thrive_score = score_c * crowding_prob`
   - `s_type_suffocation_risk = score_s * crowding_prob`
   - `s_type_liberation_upside = score_s * (1.0 - crowding_prob) * is_inner_draw`
   - `l_type_flow_score = score_l * (1.0 - crowding_prob)`
   - `s_type_front_rebound = score_s * failed_frontrunner_rebound_prob`
   - `c_type_shorten_stalk = score_c * tactical_hold_shock_prob`

## 4. Pre-Race Weight vs. Rotation Context (`weight_context_evaluator.py`)
Evaluate real-time horse weight (`WH` / `0B11`, ~50 mins before post time) conditioned on rotation:
- Fresh Layoff (`>= 60d`) + `+4 to +14kg` -> `OPTIMAL_RECOVERY` (Boost). `<= -4kg` -> `LAYOFF_WASTING` (Penalize).
- Post-Stress (`prev_stress_index >= 2.5` & `<= 28d`) + `<= -4kg` -> `REBOUND_DEPLETION` (Hard Skip / Veto). `+2 to +8kg` -> `STRESS_RECOVERED` (Override penalty).
- Shock Shortening (`is_dist_shorten == 1` & `prev_finish_pos >= 6`) + `-2 to -8kg` -> `SHARP_SHOCK` (Boost EV).

## 5. Capital Management & Tri-Mode Lifecycle
- **Staking**: Fractional Kelly Criterion ($\alpha = 0.25$) with daily stop-loss caps.
- **Strictly Isolated 3 Modes**:
  1. `BACKTEST`: Multi-year historical walk-forward validation (`backtest_runs`, `backtest_trades`).
  2. `PAPER_TRADE`: Weekend real-time forward testing with virtual bankroll (`paper_trade_logs`).
  3. `LIVE_TRADE`: Real-money execution supporting `SEMI_AUTO` (mobile 1-tap approval) & `FULL_AUTO`, protected by a global Kill-Switch (`live_trade_logs`).

## 6. Mobile-First Web UI Specification (Next.js 14 PWA)
- Dark mode (`#0F172A`), mobile-first 3-tab bottom navigation (`ホーム`, `レース一覧`, `分析ラボ`), persistent header with Mode Switcher (`[BACKTEST: 青]` / `[PAPER: 黄]` / `[LIVE: 赤]`) and global Emergency Kill-Switch.
- Race detail cards displaying predicted pace (`[ハイペース・縦長]` / `[スロー・団子]`), 1st-corner position shift (`予想1角: 1番手 (前走9番手から一変)`), crowding probability bar, C/S/L/M scores, weight context badge, and 1-tap bet approval button.
