@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=D:\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" build_exe.py %*
if "%~1"=="--check" exit /b %errorlevel%
pause
