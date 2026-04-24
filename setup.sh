#!/bin/bash
# ============================================================================
# setup.sh - Setup script for Fridge Helper project
# ============================================================================

set -e  # Exit on error

echo "=========================================="
echo "Fridge Helper Setup Script"
echo "=========================================="
echo ""

# Check Python version
echo "Checking Python version..."
python_version=$(python3 --version | cut -d' ' -f2 | cut -d'.' -f1,2)
echo "Python version: $python_version"

if [[ "$python_version" < "3.10" ]]; then
    echo "Error: Python 3.10 or higher is required"
    exit 1
fi

# Create virtual environment
echo ""
echo "Creating virtual environment..."
if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "Virtual environment created"
else
    echo "Virtual environment already exists"
fi

# Activate virtual environment
echo ""
echo "Activating virtual environment..."
source venv/bin/activate

# Upgrade pip
echo ""
echo "Upgrading pip..."
pip install --upgrade pip setuptools wheel

# Install dependencies
echo ""
echo "Installing dependencies..."
pip install -r requirements.txt

# Create project directories
echo ""
echo "Creating project directories..."
mkdir -p data/raw
mkdir -p data/processed/fresh
mkdir -p data/processed/rotten
mkdir -p models
mkdir -p logs
mkdir -p results
mkdir -p notebooks

echo "Directories created:"
echo "  - data/raw/            (for downloaded datasets)"
echo "  - data/processed/      (for train/val/test data)"
echo "  - models/              (for trained models)"
echo "  - logs/                (for training logs)"
echo "  - results/             (for evaluation results)"
echo "  - notebooks/           (for Jupyter notebooks)"

# Create __init__.py files
echo ""
echo "Setting up Python packages..."
touch src/__init__.py
touch src/models/__init__.py
touch src/dataset/__init__.py

# Print setup summary
echo ""
echo "=========================================="
echo "Setup Completed Successfully!"
echo "=========================================="
echo ""
echo "Next steps:"
echo "1. Download dataset:"
echo "   pip install kaggle"
echo "   kaggle datasets download -d zlatan599/fruitquality1 -p ./data/raw"
echo "   unzip ./data/raw/fruitquality1.zip -d ./data/raw"
echo ""
echo "2. Organize data:"
echo "   python scripts/organize_data.py"
echo ""
echo "3. Train model:"
echo "   python src/train.py --epochs 25 --batch-size 32"
echo ""
echo "4. Evaluate model:"
echo "   python src/evaluate.py --model ./models/best_model.pt"
echo ""
echo "5. Make predictions:"
echo "   python src/predict.py --model ./models/best_model.pt --image ./sample.jpg"
echo ""
echo "Virtual environment activated. Start coding!"
echo "To deactivate: deactivate"
echo ""

