import torch
import sys
print(f"Python: {sys.version}")
print(f"PyTorch: {torch.__version__}")
try:
    x = torch.rand(5, 3)
    print("Tensor creation success:")
    print(x)
except Exception as e:
    print(f"Tensor creation failed: {e}")

try:
    print("Attempting to load model best_model.pt...")
    model = torch.load('models/best_model.pt', map_location='cpu')
    print("Model load success!")
except Exception as e:
    print(f"Model load failed: {e}")
