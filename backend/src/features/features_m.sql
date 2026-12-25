WITH raw_history AS (
    SELECT 
        e.race_id,
        e.horse_id,
        r.date,
        r.distance,
        r.surface,
        r.race_class,
        e.bracket_num,
        res.finish_pos,
        res.popularity,
        res.time_diff,
        res.odds,
        LAG(r.date) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_date,
        LAG(r.distance) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_distance,
        LAG(r.surface) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_surface,
        LAG(r.race_class) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_class,
        LAG(res.finish_pos) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_finish_pos,
        LAG(res.popularity) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_popularity,
        LAG(res.time_diff) OVER (PARTITION BY e.horse_id ORDER BY r.date) as prev_time_diff
    FROM race_entries e
    JOIN races r ON e.race_id = r.race_id
    -- Left join allows inclusion of the current race (which might not have results yet)
    LEFT JOIN race_results res ON e.race_id = res.race_id AND e.horse_id = res.horse_id
),
calc_intervals AS (
    SELECT 
        *,
        CAST(date - prev_date AS INTEGER) AS interval_days,
        (distance - prev_distance) AS dist_diff,
        CASE WHEN prev_surface IS NOT NULL AND surface != prev_surface THEN 1 ELSE 0 END AS surface_change,
        -- prev stress index: popularity / finish_pos (e.g. pop 1 / finish 10 = 0.1 -> high stress)
        -- wait, M-law dictates stress is when a horse runs well or is highly favored. 
        -- If popularity = 1 and finish = 1, stress is 1. If pop = 10, finish = 1, stress is 10.
        CASE WHEN prev_finish_pos > 0 THEN CAST(prev_popularity AS FLOAT) / prev_finish_pos ELSE 0.0 END AS prev_stress_index,
        0 AS class_diff -- Placeholder for class diff implementation
    FROM raw_history
),
prep_runs AS (
    SELECT 
        *,
        -- Layoff threshold is 60 days
        CASE WHEN interval_days >= 60 OR interval_days IS NULL THEN 1 ELSE 0 END AS is_layoff
    FROM calc_intervals
),
prep_groups AS (
    SELECT 
        *,
        -- Cumulative sum of layoffs to track the current preparation group (runs_in_current_prep)
        SUM(is_layoff) OVER (PARTITION BY horse_id ORDER BY date) AS prep_group_id
    FROM prep_runs
),
final_features AS (
    SELECT 
        *,
        ROW_NUMBER() OVER (PARTITION BY horse_id ORDER BY date) AS career_runs,
        ROW_NUMBER() OVER (PARTITION BY horse_id, prep_group_id ORDER BY date) AS runs_in_current_prep
    FROM prep_groups
)
SELECT 
    race_id,
    horse_id,
    COALESCE(interval_days, 0) AS interval_days,
    career_runs,
    runs_in_current_prep,
    0 AS is_first_time_condition,
    COALESCE(prev_stress_index, 0.0) AS prev_stress_index,
    CASE WHEN prev_stress_index >= 2.5 THEN 1 ELSE 0 END AS is_rebound_risk,
    -- Unlucky Loss: tight finish time diff but failed to place (finish_pos >= 4)
    CASE WHEN prev_finish_pos >= 4 AND prev_time_diff <= 0.3 THEN 1.0 ELSE 0.0 END AS unlucky_loss_score,
    COALESCE(dist_diff, 0) AS dist_diff,
    CASE WHEN dist_diff < 0 THEN 1 ELSE 0 END AS is_dist_shorten,
    CASE WHEN dist_diff > 0 THEN 1 ELSE 0 END AS is_dist_lengthen,
    surface_change,
    class_diff
FROM final_features