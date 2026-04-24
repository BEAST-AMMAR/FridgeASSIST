@echo off
cd /d "%~dp0"
echo Starting IoT Camera Simulation...
.\venv\Scripts\python.exe scripts/simulate_iot.py
pause
