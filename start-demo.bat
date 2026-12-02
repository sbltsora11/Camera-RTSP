@echo off
cd /d "%~dp0"
title Camera Guard Demo
echo Open http://127.0.0.1:8001 in your browser.
echo Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m camera_guard --config config/config.yaml --demo
echo.
echo Camera Guard Demo stopped. Check any error messages above.
pause
