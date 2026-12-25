CREATE TABLE IF NOT EXISTS races (
    race_id VARCHAR PRIMARY KEY,
    date DATE,
    course VARCHAR,
    distance INTEGER,
    surface VARCHAR,
    race_class VARCHAR,
    pace_index DOUBLE,
    pack_dispersion_score DOUBLE
);

CREATE TABLE IF NOT EXISTS race_entries (
    race_id VARCHAR,
    horse_id VARCHAR,
    bracket_num INTEGER,
    horse_num INTEGER,
    jockey_id VARCHAR,
    weight FLOAT,
    PRIMARY KEY (race_id, horse_id)
);

CREATE TABLE IF NOT EXISTS race_results (
    race_id VARCHAR,
    horse_id VARCHAR,
    finish_pos INTEGER,
    finish_time FLOAT,
    odds FLOAT,
    popularity INTEGER,
    time_diff FLOAT,
    PRIMARY KEY (race_id, horse_id)
);

CREATE TABLE IF NOT EXISTS m_features (
    race_id VARCHAR,
    horse_id VARCHAR,
    interval_days INTEGER,
    career_runs INTEGER,
    runs_in_current_prep INTEGER,
    is_first_time_condition INTEGER,
    prev_stress_index FLOAT,
    prev_pace_burden FLOAT,
    is_rebound_risk INTEGER,
    unlucky_loss_score FLOAT,
    dist_diff INTEGER,
    is_dist_shorten INTEGER,
    is_dist_lengthen INTEGER,
    surface_change INTEGER,
    class_diff INTEGER,
    failed_frontrunner_rebound_prob FLOAT,
    forward_pos_shock_prob FLOAT,
    tactical_hold_shock_prob FLOAT,
    crowding_prob FLOAT,
    PRIMARY KEY (race_id, horse_id)
);

CREATE TABLE IF NOT EXISTS m_personality_scores (
    horse_id VARCHAR PRIMARY KEY,
    score_c FLOAT,
    score_s FLOAT,
    score_l FLOAT,
    score_m FLOAT,
    updated_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS backtest_runs (
    run_id VARCHAR PRIMARY KEY,
    timestamp TIMESTAMP,
    settings JSON,
    total_races INTEGER,
    roi FLOAT,
    log_loss FLOAT
);

CREATE TABLE IF NOT EXISTS backtest_trades (
    trade_id VARCHAR PRIMARY KEY,
    run_id VARCHAR,
    race_id VARCHAR,
    horse_id VARCHAR,
    expected_value FLOAT,
    bet_amount FLOAT,
    pnl FLOAT
);

CREATE TABLE IF NOT EXISTS paper_trade_logs (
    log_id VARCHAR PRIMARY KEY,
    timestamp TIMESTAMP,
    race_id VARCHAR,
    horse_id VARCHAR,
    expected_value FLOAT,
    virtual_bet FLOAT,
    virtual_pnl FLOAT
);

CREATE TABLE IF NOT EXISTS live_trade_logs (
    log_id VARCHAR PRIMARY KEY,
    timestamp TIMESTAMP,
    race_id VARCHAR,
    horse_id VARCHAR,
    expected_value FLOAT,
    actual_bet FLOAT,
    actual_pnl FLOAT,
    status VARCHAR
);