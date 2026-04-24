@echo off
echo Starting Training...
if not exist "venv\Scripts\activate.bat" (
    echo Virtual environment not found. Please run setup.bat first.
    pause
    exit /b
)
call venv\Scripts\activate.bat
python src/train_sklearn.py
pause
