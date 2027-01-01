@echo off
cd /d C:\Users\awaji\keiba-m-system\backend
py -3.14 -X utf8 pipeline_runner.py auto_morning > logs\daily_morning_latest.log 2>&1

REM ev_m_v2 シャドウ並走: 1) 確定結果の精算 -- 2) 並走記録 -- 3) サマリー公開
py -3.14 -X utf8 ev_m_v2.py settle >> logs\daily_morning_latest.log 2>&1
py -3.14 -X utf8 ev_m_v2.py record >> logs\daily_morning_latest.log 2>&1

REM 未精算日があれば 0B12 取得 -- 12桁 race_payouts 反映 -- 本精算
py -3.14 -X utf8 backfill_and_settle_shadow.py >> logs\daily_morning_latest.log 2>&1
py -3.14 -X utf8 generate_lab_stats.py >> logs\daily_morning_latest.log 2>&1
py -3.14 -X utf8 -c "import site_publisher; site_publisher.push_data_to_gh_pages(rebuild=False)" >> logs\daily_morning_latest.log 2>&1

