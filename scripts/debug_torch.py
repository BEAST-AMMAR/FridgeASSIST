
import torch
import torchvision
import torchvision.transforms as transforms
from PIL import Image
import sys

print(f"Python: {sys.version}")
print(f"PyTorch: {torch.__version__}")
print(f"Torchvision: {torchvision.__version__}")

try:
    print("Testing Tensor creation...")
    x = torch.rand(1, 3, 224, 224)
    print("Tensor created.")

    print("Testing CNN layer...")
    conv = torch.nn.Conv2d(3, 16, 3)
    y = conv(x)
    print("CNN forward pass successful.")
    
    print("Testing Transforms...")
    t = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
    ])
    img = Image.new('RGB', (300, 300))
    x_t = t(img)
    print("Transforms successful.")

except Exception as e:
    print(f"CRASHED: {e}")
