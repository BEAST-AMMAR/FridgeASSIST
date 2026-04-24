import requests
import os
import sys

# Find a test image
data_dir = os.path.join("data", "test", "fresh")
if not os.path.exists(data_dir):
    # Fallback if specific dir structure varies
    data_dir = "data"

image_path = None
for root, dirs, files in os.walk(data_dir):
    for f in files:
        if f.endswith(('.jpg', '.png')):
            image_path = os.path.join(root, f)
            break
    if image_path: break

if not image_path:
    print("No image found to test.")
    sys.exit(1)

print(f"Testing with: {image_path}")
url = "http://localhost:8000/api/iot/upload"
try:
    with open(image_path, 'rb') as f:
        resp = requests.post(url, files={'file': f}, data={'device_id': 'manual_test'})
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.text}")
except Exception as e:
    print(f"Failed: {e}")
