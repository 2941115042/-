@echo off
cd /d %~dp0\..
if not exist venv\Scripts\python.exe (
  echo Create venv first: python -m venv venv
  pause
  exit /b 1
)
call venv\Scripts\activate
pip install -r requirements.txt
echo Backend dependencies installed.
pause
