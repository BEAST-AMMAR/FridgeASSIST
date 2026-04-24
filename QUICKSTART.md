# ============================================================================
# QUICK START GUIDE - Fridge Helper: Food Freshness Detection
# ============================================================================

## ⚡ 5-Minute Quick Start

### Step 1: Environment Setup (2 minutes)

```bash
# Clone repository
git clone https://github.com/yourusername/fridge-helper.git
cd fridge-helper

# Create virtual environment
python3.10 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# Create directories
mkdir -p data/raw data/processed/fresh data/processed/rotten models logs results
```

### Step 2: Download Dataset (1 minute)

#### Option A: Using Kaggle API (Recommended)

```bash
# Install and authenticate Kaggle
pip install kaggle
# Download from https://www.kaggle.com/settings/account
# Extract to ~/.kaggle/kaggle.json

# Download dataset
kaggle datasets download -d zlatan599/fruitquality1 -p ./data/raw
cd ./data/raw && unzip -q fruitquality1.zip && cd ../..
```

#### Option B: Manual Download

1. Visit: https://www.kaggle.com/datasets/zlatan599/fruitquality1
2. Click "Download"
3. Extract to `./data/raw/`

### Step 3: Organize Data (1 minute)

```bash
python organize_data.py \
  --source ./data/raw/uploaded_files \
  --target ./data/processed
```

### Step 4: Train Model (30 seconds setup)

```bash
python src/train.py \
  --model FreshnessCNN \
  --epochs 25 \
  --batch-size 32 \
  --data-dir ./data/processed
```

**Training time:** ~25-30 minutes on CPU, ~5 minutes on GPU

### Step 5: Make Predictions

```bash
# Single image
python src/predict.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --image ./sample_apple.jpg

# Batch prediction
python src/predict.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --images-dir ./test_images

# Real-time from webcam
python src/predict.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --camera
```

---

## 🐳 Docker Quick Start

```bash
# Build image
docker build -t fridge-helper:latest .

# Run training
docker run -v $(pwd)/data:/app/data \
           -v $(pwd)/models:/app/models \
           fridge-helper:latest python src/train.py

# Or use docker-compose
docker-compose up -d
```

---

## 📊 Key Files

| File | Purpose |
|------|---------|
| `src/train.py` | Training script |
| `src/evaluate.py` | Model evaluation |
| `src/predict.py` | Inference/predictions |
| `src/models/cnn_model.py` | Model architectures |
| `src/dataset/dataloader.py` | Data loading |
| `src/utils.py` | Utility functions |
| `requirements.txt` | Dependencies |
| `Dockerfile` | Docker config |

---

## 🎯 Expected Results

After training for 25 epochs:
- **Accuracy**: ~92%
- **Training Time**: 25-30 min (CPU), 5 min (GPU)
- **Model Size**: ~15 MB
- **Inference Time**: <100ms per image

---

## 🔧 Common Commands

### Training
```bash
# Basic
python src/train.py

# With GPU
python src/train.py --device cuda

# Custom hyperparameters
python src/train.py --epochs 50 --lr 0.0005 --batch-size 64
```

### Evaluation
```bash
python src/evaluate.py \
  --model ./models/best_model.pt \
  --config ./models/config.json \
  --data-dir ./data/processed \
  --results-dir ./results
```

### Prediction
```bash
# Batch
python src/predict.py \
  --model ./models/best_model.pt \
  --images-dir ./images \
  --output ./results/predictions.json

# Webcam
python src/predict.py \
  --model ./models/best_model.pt \
  --camera \
  --duration 30
```

---

## 📁 Data Structure After Setup

```
fridge-helper/
├── data/
│   ├── raw/
│   │   └── [downloaded Kaggle dataset]
│   └── processed/
│       ├── fresh/
│       │   └── [fresh fruit images]
│       └── rotten/
│           └── [rotten fruit images]
├── models/
│   ├── best_model.pt          # Best trained model
│   ├── config.json            # Training configuration
│   └── checkpoint_epoch_*.pt  # Epoch checkpoints
├── logs/
│   └── fridge_helper_*.log    # Training logs
└── results/
    ├── training_history.json
    ├── confusion_matrix.png
    ├── roc_curve.png
    ├── classification_report.txt
    └── predictions.json
```

---

## ⚙️ Troubleshooting

### No Data Found Error
```
Error: No images found in ./data/processed
```
**Solution:**
1. Verify data structure:
   ```bash
   ls -la data/processed/fresh/
   ls -la data/processed/rotten/
   ```
2. Run organize_data.py again
3. Check image format (must be .jpg or .png)

### CUDA Out of Memory
```
RuntimeError: CUDA out of memory
```
**Solution:**
```bash
# Reduce batch size
python src/train.py --batch-size 16

# Or use CPU
python src/train.py --device cpu
```

### Module Not Found Error
```
ModuleNotFoundError: No module named 'torch'
```
**Solution:**
```bash
pip install -r requirements.txt
```

---

## 📚 Full Documentation

See [README.md](README.md) for comprehensive documentation.

---

## 🚀 Next Steps

1. **Experiment with hyperparameters**
   - Try different learning rates (0.0001 to 0.01)
   - Adjust batch sizes (16, 32, 64)
   - Change number of epochs

2. **Try transfer learning**
   ```bash
   python src/train.py --model ResNetFreshness --epochs 15
   ```

3. **Deploy the model**
   - Docker deployment
   - REST API (Flask/FastAPI)
   - Mobile app integration

4. **Extend the project**
   - Multi-class classification (different fruits)
   - Multi-stage quality assessment
   - Real-time video processing

---

## 📞 Need Help?

1. Check [README.md](README.md) for detailed documentation
2. Review training logs: `cat logs/fridge_helper_*.log`
3. Check example predictions: `cat results/predictions.json`
4. Open an issue on GitHub

---

**Happy Food Freshness Detection! 🍎🥦🍌**
