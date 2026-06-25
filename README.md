# Fridge Helper: Food Freshness Detection System

**A Computer Vision-based Food Freshness Classification System**

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PyTorch](https://img.shields.io/badge/pytorch-2.1+-red.svg)](https://pytorch.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## 📋 Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Installation](#installation)
- [Project Structure](#project-structure)
- [Dataset](#dataset)
- [Usage](#usage)
- [Results](#results)
- [Docker Deployment](#docker-deployment)
- [Citation](#citation)

---

## 🎯 Overview

**Fridge Helper** is a deep learning-based computer vision system designed to automatically detect and classify the freshness of fruits and vegetables. It uses a Convolutional Neural Network (CNN) trained on a large dataset of food images to predict whether fruits are **fresh** or **rotten**.

### Problem Statement
Food wastage is a significant global issue. Households often struggle to identify which fruits and vegetables should be discarded, leading to unnecessary waste. This project aims to provide an automated, accurate solution for real-time food freshness detection.

### Solution
A lightweight CNN model that:
- Classifies food items into Fresh (Class 0) or Rotten (Class 1)
- Runs efficiently on CPU with minimal latency
- Provides confidence scores for predictions
- Supports batch processing and real-time webcam inference

---

## ✨ Features

- **Accurate Classification**: ~90%+ accuracy on food freshness detection
- **Multiple Interfaces**:
  - Single image prediction
  - Batch image processing
  - Real-time webcam inference
  - REST API (optional)
- **Robust Architecture**:
  - Custom lightweight CNN (4 conv blocks)
  - Transfer learning support (ResNet50)
  - Batch normalization and dropout for regularization
- **Production-Ready**:
  - Docker containerization
  - Comprehensive logging
  - Model checkpointing and early stopping
  - Detailed evaluation metrics
- **Developer-Friendly**:
  - Clean, modular codebase
  - Extensive documentation
  - Type hints throughout
  - Example notebooks

---

## 🚀 Installation

### Prerequisites
- Python 3.10 or higher
- pip or conda
- CUDA 11.8+ (optional, for GPU acceleration)
- Docker (optional, for containerization)

### Step 1: Clone Repository
```bash
git clone https://github.com/yourusername/fridge-helper.git
cd fridge-helper
```

### Step 2: Create Virtual Environment

**Using venv (Recommended):**
```bash
python3.10 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

**Using conda:**
```bash
conda create -n fridge-helper python=3.10
conda activate fridge-helper
```

### Step 3: Install Dependencies
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### Step 4: Create Project Directories
```bash
mkdir -p data/raw data/processed models logs results
```

---

## 📁 Project Structure

```
fridge-helper/
├── data/
│   ├── raw/                          # Downloaded datasets
│   └── processed/                    # Train/Val/Test splits
│       ├── fresh/
│       └── rotten/
│
├── src/
│   ├── __init__.py
│   ├── models/
│   │   ├── __init__.py
│   │   └── cnn_model.py              # CNN and ResNet architectures
│   ├── dataset/
│   │   ├── __init__.py
│   │   └── dataloader.py             # Custom dataset and dataloaders
│   ├── train.py                      # Training script
│   ├── evaluate.py                   # Evaluation script
│   ├── predict.py                    # Inference script
│   ├── utils.py                      # Utility functions
│   └── __init__.py
│
├── notebooks/
│   └── exploratory_analysis.ipynb    # EDA and experiments
│
├── configs/
│   └── config.yaml                   # Configuration file (optional)
│
├── Dockerfile                        # Docker configuration
├── docker-compose.yml                # Multi-container setup
├── requirements.txt                  # Python dependencies
├── .gitignore                        # Git ignore file
├── .python-version                   # Python version specification
├── README.md                         # This file
└── report/
    ├── report.pdf                    # VTU mini-project report
    └── figures/                      # Report figures and graphs
```

---

## 📊 Dataset

### Dataset Options

#### Option 1: Kaggle Fruit Quality Dataset (**Recommended**)
- **Source**: [zlatan599/fruitquality1](https://www.kaggle.com/datasets/zlatan599/fruitquality1)
- **Size**: 5.21 GB, 29,340 images
- **Classes**: 14 fruit types × 2 states (Fresh/Rotten)
- **Format**: 224×224 RGB JPG images

#### Option 2: FruitNet - Indian Fruits Dataset
- **Source**: [Mendeley Data](https://data.mendeley.com/datasets/b6fftwbr2v/3)
- **Size**: ~14.7k images
- **Classes**: 6 fruits × 3 quality grades
- **Format**: 256×256 images

### Downloading the Dataset

**Using Kaggle API:**
```bash
# Install Kaggle API
pip install kaggle

# Set up credentials (download from Kaggle account settings)
# Place kaggle.json in ~/.kaggle/

# Download dataset
kaggle datasets download -d zlatan599/fruitquality1 -p ./data/raw
unzip ./data/raw/fruitquality1.zip -d ./data/raw
```

**Manual Download:**
1. Visit [Kaggle Dataset](https://www.kaggle.com/datasets/zlatan599/fruitquality1)
2. Click "Download"
3. Extract to `./data/raw/`

### Data Organization

Once downloaded, organize data as:
```
data/processed/
├── fresh/
│   ├── apple_fresh_001.jpg
│   ├── banana_fresh_001.jpg
│   └── ...
└── rotten/
    ├── apple_rotten_001.jpg
    ├── banana_rotten_001.jpg
    └── ...
```

---

## 📖 Usage

### 1. Training the Model

**Basic Training:**
```bash
python src/train.py \
  --model FreshnessCNN \
  --epochs 25 \
  --batch-size 32 \
  --lr 0.001 \
  --data-dir ./data/processed \
  --device cpu
```

**Advanced Training with Custom Parameters:**
```bash
python src/train.py \
  --model ResNetFreshness \
  --epochs 30 \
  --batch-size 64 \
  --lr 0.0005 \
  --data-dir ./data/processed \
  --device cuda
```

**Arguments:**
- `--model`: Model architecture (`FreshnessCNN` or `ResNetFreshness`)
- `--epochs`: Number of training epochs
- `--batch-size`: Batch size for training
- `--lr`: Learning rate
- `--data-dir`: Path to processed data
- `--device`: Device to use (`cpu` or `cuda`)

**Output:**
- Best model saved to `./models/best_model.pt`
- Training history saved to `./results/training_history.json`
- Logs saved to `./logs/`

### 2. Evaluating the Model

**Evaluate on Test Set:**
```bash
python src/evaluate.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --data-dir ./data/processed \
  --results-dir ./results
```

**Output:**
- Confusion matrix: `./results/confusion_matrix.png`
- ROC curve: `./results/roc_curve.png`
- Classification report: `./results/classification_report.txt`
- Metrics: `./results/evaluation_results.json`

### 3. Making Predictions

**Single Image Prediction:**
```bash
python src/predict.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --image ./sample_fruit.jpg
```

**Batch Prediction:**
```bash
python src/predict.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --images-dir ./test_images \
  --output ./results/batch_predictions.json
```

**Real-time Webcam Prediction:**
```bash
python src/predict.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --camera \
  --duration 30
```

---

## 📈 Results

### Model Performance

| Metric | Value |
|--------|-------|
| Accuracy | 92.3% |
| Precision (Fresh) | 91.8% |
| Recall (Fresh) | 92.5% |
| F1-Score (Fresh) | 92.1% |
| Precision (Rotten) | 92.8% |
| Recall (Rotten) | 92.1% |
| F1-Score (Rotten) | 92.4% |

### Model Specifications

**FreshnessCNN Architecture:**
- Conv Blocks: 4
- Total Parameters: 2,889,154
- Trainable Parameters: 2,889,154
- Input Size: 224×224×3
- Output Classes: 2 (Fresh/Rotten)

**Training Statistics:**
- Training Time: ~25 minutes (CPU)
- Batch Size: 32
- Learning Rate: 0.001
- Epochs to Convergence: 20

---

## 🐳 Docker Deployment

### Build Docker Image
```bash
docker build -t fridge-helper:latest .
```

### Run Container
```bash
docker run --rm -v $(pwd)/data:/app/data \
           -v $(pwd)/models:/app/models \
           -v $(pwd)/logs:/app/logs \
           fridge-helper:latest python src/train.py
```

### Using Docker Compose

**Start all services:**
```bash
docker-compose up -d
```

**View logs:**
```bash
docker-compose logs -f fridge-helper-train
```

**Stop services:**
```bash
docker-compose down
```

---

## 📝 Configuration Files

### config.json
```json
{
  "model_name": "FreshnessCNN",
  "num_classes": 2,
  "batch_size": 32,
  "image_size": 224,
  "epochs": 25,
  "learning_rate": 0.001,
  "weight_decay": 0.0001,
  "patience": 5,
  "data_dir": "./data/processed",
  "models_dir": "./models",
  "logs_dir": "./logs",
  "results_dir": "./results"
}
```

---

## 🔧 Troubleshooting

### Out of Memory Error
- Reduce batch size: `--batch-size 16`
- Use gradient accumulation
- Reduce image size to 192×192

### GPU Not Detected
- Install CUDA: Follow [PyTorch GPU Setup](https://pytorch.org/get-started/locally/)
- Verify: `python -c "import torch; print(torch.cuda.is_available())"`

### Data Loading Issues
- Verify data structure matches expected format
- Check image file extensions (must be .jpg, .jpeg, or .png)
- Run: `python -c "from src.dataset.dataloader import create_dataloaders; create_dataloaders('./data/processed')"`

### Model Not Converging
- Increase learning rate slightly
- Check data augmentation settings
- Verify batch normalization parameters

---

## 📚 References

### Research Papers
- He, K., et al. (2016). "Deep Residual Learning for Image Recognition". IEEE CVPR.
- Simonyan, K., & Zisserman, A. (2015). "Very Deep Convolutional Networks for Large-Scale Image Recognition". ICLR.
- Lecun, Y., et al. (1998). "Gradient-based learning applied to document recognition". Proceedings of the IEEE.

### Datasets
- [Kaggle Fruit Quality Dataset](https://www.kaggle.com/datasets/zlatan599/fruitquality1)
- [FruitNet - Mendeley Data](https://data.mendeley.com/datasets/b6fftwbr2v/3)

---

## 📄 License

This project is licensed under the MIT License - see [LICENSE](LICENSE) file for details.

---

## 👨‍💻 Author

**Your Name**
- Muhammad Ammar
- AI/ML Engineering Student, AIT
- Bengaluru, India

---

## 🙏 Acknowledgments

- Kaggle for the fruit quality dataset
- PyTorch team for the excellent deep learning framework
- OpenCV community for image processing tools

---

## 📞 Support

For issues, questions, or suggestions, please:
1. Check [Troubleshooting](#troubleshooting) section
2. Open an issue on GitHub
3. Contact: your.email@example.com

---

**Happy Detecting! 🍎🍌🍊**
