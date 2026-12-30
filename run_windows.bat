@echo off
cd /d %~dp0
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10+ from python.org
  echo and tick "Add python.exe to PATH", then run this again.
  pause
  exit /b 1
)
python main.py
pause
