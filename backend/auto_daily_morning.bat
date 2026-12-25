@echo off
cd /d C:\Users\awaji\keiba-m-system\backend
py -3.14 -X utf8 pipeline_runner.py auto_morning > logs\daily_morning_latest.log 2>&1

py -3.14 -X utf8 generate_lab_stats.py >> logs\daily_morning_latest.log 2>&1
copy /Y "C:\Users\awaji\keiba-m-system\frontend\public\data\lab_stats.json" "C:\Users\awaji\keiba-m-system\.gh-pages-deploy\data\lab_stats.json" >> logs\daily_morning_latest.log 2>&1
