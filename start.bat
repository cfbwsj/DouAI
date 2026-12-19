@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if not defined DOUAI_HOST set "DOUAI_HOST=0.0.0.0"
if not defined DOUAI_PORT set "DOUAI_PORT=8000"
echo DouAI - http://localhost:%DOUAI_PORT%
"%PYTHON%" -B -m uvicorn main:app --host "%DOUAI_HOST%" --port "%DOUAI_PORT%" --no-access-log
if errorlevel 1 pause
