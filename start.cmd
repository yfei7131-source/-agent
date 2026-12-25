@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe goto setup
if exist web\dist\index.html goto run
:setup
call install.cmd
if errorlevel 1 exit /b 1
:run
echo Omega Manufacturing - http://127.0.0.1:8765/
.venv\Scripts\python -m uvicorn mfg.api:app --host 127.0.0.1 --port 8765 --no-access-log --no-proxy-headers
