@echo off
setlocal
cd /d "%~dp0"
set "UV_CACHE_DIR=%CD%\.cache\uv"
set "npm_config_cache=%CD%\.cache\npm"
set UV_PYTHON_DOWNLOADS=never
where uv.exe >nul 2>nul
if errorlevel 1 goto pip
if not exist .venv\Scripts\python.exe uv venv --python 3.12 .venv
if errorlevel 1 exit /b 1
uv pip install --python .venv\Scripts\python.exe -r requirements.lock
if errorlevel 1 exit /b 1
goto frontend
:pip
if not exist .venv\Scripts\python.exe python -m venv .venv
if errorlevel 1 exit /b 1
.venv\Scripts\python -m pip install --cache-dir .cache\pip -r requirements.lock
if errorlevel 1 exit /b 1
:frontend
cd web
call npm.cmd ci --no-fund --no-audit
if errorlevel 1 exit /b 1
call npm.cmd run check
if errorlevel 1 exit /b 1
call npm.cmd run build
exit /b %errorlevel%
