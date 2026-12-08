@echo off
cd /d "%~dp0"
if exist "D:\anaconda3\python.exe" (
    "D:\anaconda3\python.exe" main.py
) else (
    python main.py
)
pause
