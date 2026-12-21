@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set "npm_config_cache=%CD%\.cache\npm"
cd web
call npm.cmd run check
if errorlevel 1 exit /b 1
call npm.cmd run build
if errorlevel 1 exit /b 1
cd ..
.venv\Scripts\python -m pytest -q tests
exit /b %errorlevel%
