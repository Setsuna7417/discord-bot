@echo off
title Discord Bot
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

where py >nul 2>nul && (set PY=py) || (set PY=python)

:loop
echo [%date% %time%] Starting bot...
%PY% main.py
echo [%date% %time%] Bot stopped. Restarting in 15 seconds... (close this window to quit)
timeout /t 15 /nobreak >nul
goto loop
