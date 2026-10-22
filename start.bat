@echo off
title Camera Guard
echo Starting Camera Guard. Keep this window open while monitoring.
echo Open http://127.0.0.1:8000 in your browser.
echo Press Ctrl+C to stop.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\windows\run.ps1"
echo.
echo Camera Guard stopped. Check any error messages above.
pause
