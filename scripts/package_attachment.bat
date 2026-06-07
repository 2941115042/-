@echo off
chcp 65001 >nul
cd /d %~dp0\..
echo Packaging attachment zip to D:\项目附件 ...
venv\Scripts\python.exe scripts\package_attachment.py
if errorlevel 1 pause
else echo Done.
pause
