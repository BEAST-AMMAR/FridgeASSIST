@echo off
if "%~1"=="" (
    echo Usage: Drag and drop an image file onto this script.
    echo Or run from command line: run_prediction.bat path\to\image.jpg
    pause
    exit /b
)
call venv\Scripts\activate.bat
python src/predict_sklearn.py --image "%~1" --model models/rf_model.pkl
pause
