@echo off
chcp 65001 >nul
cd /d "%~dp0"
call setup_windows.bat nopause || (pause & exit /b 1)
set PYTHONIOENCODING=utf-8
start "" http://127.0.0.1:5000
".venv\Scripts\python.exe" app.py
pause
