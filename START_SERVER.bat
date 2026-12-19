@echo off
REM Quick start Flask server with KBS source

echo ========================================
echo    Starting Flask Stock Prediction App
echo ========================================
echo.

cd /d "%~dp0"

REM Kill existing Python processes
echo Stopping existing Flask processes...
taskkill /F /IM python.exe 2>nul
timeout /t 2 /nobreak >nul

echo.
echo Starting Flask server...
echo Using KBS source (fast: 6.4s vs VCI: 49s)
echo.
echo Server will be available at:
echo    http://localhost:5000
echo.
echo Press Ctrl+C to stop
echo.

REM Start Flask
.venv\Scripts\python.exe stock_prediction_app\app.py

pause
