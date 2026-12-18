@echo off
title Discord Bot
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

where py >nul 2>nul && (set PY=py) || (set PY=python)

rem Use a private virtual environment so global packages are not touched
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PY% -m venv .venv
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt

:loop
echo [%date% %time%] Starting bot...
".venv\Scripts\python.exe" main.py
echo [%date% %time%] Bot stopped. Restarting in 15 seconds... (close this window to quit)
timeout /t 15 /nobreak >nul
goto loop
