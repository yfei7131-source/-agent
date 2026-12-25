@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe goto setup
if exist web\node_modules\.bin\tsc.cmd goto test
:setup
call install.cmd
if errorlevel 1 exit /b 1
:test
.venv\Scripts\python.exe -B scripts\regression.py
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -B scripts\qualification.py
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -B -m integration
exit /b %errorlevel%
