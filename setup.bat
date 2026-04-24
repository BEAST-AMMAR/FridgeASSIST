@echo off
echo ==========================================
echo Fridge Helper Setup Script (Windows)
echo ==========================================

echo Checking Python version...
python --version
if %errorlevel% neq 0 (
    echo Error: Python is not found or not in PATH.
    echo Please run the 'python_installer.exe' found in this folder.
    echo During installation, make sure to check "Add Python to PATH".
    pause
    exit /b 1
)

echo.
echo Creating virtual environment...
if not exist "venv" (
    python -m venv venv
    echo Virtual environment created.
) else (
    echo Virtual environment already exists.
)

echo.
echo Activating virtual environment...
call venv\Scripts\activate

echo.
echo Upgrading pip...
python -m pip install --upgrade pip

echo.
echo Installing dependencies...
pip install -r requirements.txt

echo.
echo Creating project directories...
if not exist "data\raw" mkdir "data\raw"
if not exist "data\processed\fresh" mkdir "data\processed\fresh"
if not exist "data\processed\rotten" mkdir "data\processed\rotten"
if not exist "models" mkdir "models"
if not exist "logs" mkdir "logs"
if not exist "results" mkdir "results"
if not exist "notebooks" mkdir "notebooks"

echo.
echo ==========================================
echo Setup Completed Successfully!
echo ==========================================
echo.
echo Next steps:
echo 1. Download dataset (if not done):
echo    kaggle datasets download -d zlatan599/fruitquality1 -p ./data/raw
echo.
echo 2. Organize data:
echo    python scripts/organize_data.py --source ./data/raw
echo.
echo 3. Train model:
echo    python src/train.py
echo.
pause
