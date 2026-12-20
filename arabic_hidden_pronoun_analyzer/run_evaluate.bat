@echo off
chcp 65001 >nul
cd /d "%~dp0"
call setup_windows.bat nopause || (pause & exit /b 1)
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" evaluate.py
pause
