@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "NOPAUSE=%~1"
echo ================================================
echo   Arabic Hidden Pronoun Analyzer - first-time setup
echo ================================================

if exist ".venv\.installed" (
    echo Already installed. Nothing to do.
    goto done
)

set "PYVER="
py -3.12 --version >nul 2>nul && set "PYVER=-3.12"
if not defined PYVER py -3.11 --version >nul 2>nul && set "PYVER=-3.11"
if not defined PYVER py -3.13 --version >nul 2>nul && set "PYVER=-3.13"
if not defined PYVER py -3.14 --version >nul 2>nul && set "PYVER=-3.14"
if not defined PYVER (
    echo.
    echo [ERROR] Python is not installed.
    echo Install Python 3.12 from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH", then press Run again.
    if not "%NOPAUSE%"=="nopause" pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment .venv with Python %PYVER% ...
    py %PYVER% -m venv .venv
    if errorlevel 1 goto fail
)

echo Installing packages - first time takes a few minutes ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install --no-deps camel-tools==1.6.0
if errorlevel 1 goto fail
echo ok> ".venv\.installed"

:done
echo.
echo ================================================
echo   READY.
echo ================================================
if not "%NOPAUSE%"=="nopause" pause
exit /b 0

:fail
echo [ERROR] Installation failed. Check your internet connection and try again.
if not "%NOPAUSE%"=="nopause" pause
exit /b 1
