import os
import time
import random
import requests
from glob import glob
from pathlib import Path

# Configuration
SERVER_URL = "http://localhost:8000/api/iot/upload"
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
INTERVAL = 15  # Seconds between uploads

def get_images():
    """Find all images in the data directory."""
    patterns = [
        os.path.join(DATA_DIR, "**", "*.jpg"),
        os.path.join(DATA_DIR, "**", "*.png"),
        os.path.join(DATA_DIR, "**", "*.jpeg")
    ]
    images = []
    for pattern in patterns:
        images.extend(glob(pattern, recursive=True))
    return images

def simulate_camera():
    print(f"📷 Starting IoT Camera Simulation...")
    print(f"Target: {SERVER_URL}")
    print(f"Scanning source images in {DATA_DIR}...")
    
    images = get_images()
    if not images:
        print("❌ No images found in data directory! Please download/organize data first.")
        return

    print(f"✅ Found {len(images)} images to cycle through.")
    print("Press Ctrl+C to stop.")

    device_id = f"cam_{random.randint(1000, 9999)}"

    while True:
        try:
            # Pick a random image
            image_path = random.choice(images)
            filename = os.path.basename(image_path)
            
            print(f"\n[IoT {device_id}] Capturing: {filename}")
            
            # Send to Server
            with open(image_path, 'rb') as f:
                start_time = time.time()
                response = requests.post(
                    SERVER_URL,
                    files={'file': f},
                    data={'device_id': device_id}
                )
                duration = time.time() - start_time
            
            if response.status_code == 200:
                result = response.json()
                print(f"   ✓ Upload Success ({duration:.2f}s)")
                print(f"   ✓ Server Analysis: {result.get('prediction')} ({result.get('confidence'):.1%})")
            else:
                print(f"   ❌ Upload Failed: {response.status_code} - {response.text}")

        except requests.exceptions.ConnectionError:
            print("   ⚠️ Server not reachable. Is it running?")
        except Exception as e:
            print(f"   ❌ Error: {e}")

        # Wait
        print(f"   zzZ Sleeping {INTERVAL}s...")
        time.sleep(INTERVAL)

if __name__ == "__main__":
    simulate_camera()
