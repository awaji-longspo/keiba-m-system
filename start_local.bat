@echo off
start "Keiba Backend (8000)" cmd /k "cd /d C:\Users\awaji\keiba-m-system\backend && py -3.14 -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000"
timeout /t 2 /nobreak >nul
start "Keiba Frontend (3000)" cmd /k "cd /d C:\Users\awaji\keiba-m-system\frontend && npm run dev"
timeout /t 3 /nobreak >nul
start http://localhost:3000
