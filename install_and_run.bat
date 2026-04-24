@echo off
echo Installing Web Dependencies...
.\venv\Scripts\pip install fastapi uvicorn python-multipart
if %errorlevel% neq 0 (
    echo.
    echo Installation failed inside the virtual environment.
    echo Please try running this command as Administrator, or check your antivirus.
    echo.
    pause
    exit /b
)
echo.
echo Installation Successful!
echo Starting Server...
call .\run_server.bat
pause
