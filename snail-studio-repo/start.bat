@echo off
title Snail Studio Server
cd /d "%~dp0snail-studio"
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3 from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during setup, then run this again.
  pause
  exit /b 1
)
echo Starting Snail Studio server...
echo Keep this window open while you use the studio. Close it (or Ctrl+C) to stop.
python server.py
pause
