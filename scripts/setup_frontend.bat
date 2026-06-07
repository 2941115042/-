@echo off
cd /d %~dp0\..\frontend
echo Installing frontend dependencies...
call npm install
echo Done.
pause
