@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python -B scripts\regression.py
if errorlevel 1 exit /b 1
.venv\Scripts\python -B -m integration.run7
exit /b %errorlevel%
