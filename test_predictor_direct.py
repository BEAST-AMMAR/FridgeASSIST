import sys
import os
from src.predict import FreshnessPredictor

# Find a test image
data_dir = os.path.join("data", "test", "fresh")
if not os.path.exists(data_dir):
    data_dir = "data"
image_path = None
for root, dirs, files in os.walk(data_dir):
    for f in files:
        if f.endswith(('.jpg', '.png')):
            image_path = os.path.join(root, f)
            break
    if image_path: break

if not image_path:
    print("No image found.")
    sys.exit(1)

try:
    predictor = FreshnessPredictor(model_path="models/best_model.pt")
    result = predictor.predict_single(image_path)
    print("KEYS:", result.keys())
    print("OBJECT:", result.get('detected_object'))
    print("ROTTEN %:", result.get('rotten_percent'))
except Exception as e:
    print(f"Error: {e}")
