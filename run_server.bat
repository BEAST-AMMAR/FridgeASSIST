@echo off
cd /d "%~dp0"
echo Starting FridgeASSIST 2.0 Hub...

if exist .\.venv\Scripts\python.exe (
    .\.venv\Scripts\python.exe src/main.py
) else if exist .\venv\Scripts\python.exe (
    .\venv\Scripts\python.exe src/main.py
) else (
    python src/main.py
)

if %errorlevel% neq 0 (
    echo.
    echo Server stopped with error.
    pause
)
