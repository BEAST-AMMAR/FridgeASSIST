@echo off
cd /d "%~dp0"
echo Running IoT Device Simulator...

if exist .\.venv\Scripts\python.exe (
    .\.venv\Scripts\python.exe scripts/simulate_iot.py
) else if exist .\venv\Scripts\python.exe (
    .\venv\Scripts\python.exe scripts/simulate_iot.py
) else (
    python scripts/simulate_iot.py
)

pause
