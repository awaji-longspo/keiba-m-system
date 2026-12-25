@echo off
cd /d C:\Users\awaji\keiba-m-system\backend
py -3.14 -X utf8 pipeline_runner.py auto_eve > logs\daily_eve_latest.log 2>&1
