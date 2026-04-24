@echo off
cd /d "%~dp0"
echo Starting Fridge Helper Server...
.\venv\Scripts\python.exe src/main.py
if %errorlevel% neq 0 (
    echo.
    echo Server crashed. Please check the error above.
    pause
)
pause
