@echo off
cd /d %~dp0\..
start "EPC-Backend" cmd /k "venv\Scripts\python.exe app.py"
timeout /t 2 /nobreak >nul
cd frontend
start "EPC-Frontend" cmd /k "npm run dev"
echo Backend: http://127.0.0.1:5000
echo Frontend: http://127.0.0.1:5173
pause
