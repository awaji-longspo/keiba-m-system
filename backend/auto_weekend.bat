@echo off
cd /d C:\Users\awaji\keiba-m-system\backend
py -3.14 pipeline_runner.py weekend > logs\weekend_latest.log 2>&1
