@echo off
cd /d "%~dp0"
echo Installing FridgeASSIST 2.0 Dependencies...

if exist .\.venv\Scripts\pip.exe (
    .\.venv\Scripts\pip.exe install -r requirements.txt
) else if exist .\venv\Scripts\pip.exe (
    .\venv\Scripts\pip.exe install -r requirements.txt
) else (
    pip install -r requirements.txt
)

if %errorlevel% neq 0 (
    echo.
    echo Installation failed. Please check error output above.
    pause
    exit /b
)

echo.
echo Installation Successful!
echo Starting Server...
call .\run_server.bat
