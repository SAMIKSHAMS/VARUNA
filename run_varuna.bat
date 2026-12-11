@echo off
title Varuna - Optimal Ship Routing System
cd /d "%~dp0Backend"

echo ============================================================
echo   VARUNA - Optimal Ship Routing System
echo ============================================================

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not on PATH.
    pause
    exit /b 1
)

python -c "import fastapi, uvicorn, shapely, requests, numpy, scipy" >nul 2>&1
if errorlevel 1 (
    echo Installing Python dependencies...
    python -m pip install -r requirements.txt
)

rem Optional: allow injected test cyclones (labelled CONTROLLED) for demonstrations
rem set DEMO_CYCLONE_MODE=true
rem Optional: full demo mode - no external calls, synthetic weather labelled DEMO
rem set DEMO_MODE=true

echo Starting backend on http://127.0.0.1:8000  (close this window to stop)
echo The app opens in your browser as soon as the server is ready.
echo.

rem Open the browser once /health responds
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 60;$i++){try{Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/health' -TimeoutSec 1 | Out-Null; Start-Process 'http://127.0.0.1:8000/'; break}catch{Start-Sleep -Milliseconds 500}}"

python main.py
pause
