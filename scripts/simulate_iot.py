"""
FridgeASSIST 2.0 - Authenticated IoT Device Simulator
Simulates ESP32-CAM captures with cryptographic HMAC-SHA256 machine authentication (FA-05, T2).
"""

import os
import sys
import time
import glob
import random
import secrets
import argparse
import requests
from typing import Optional, Dict, Tuple, List
from pathlib import Path

# Add project root to sys.path
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from src.services.device_gateway import DeviceGateway

DEFAULT_SERVER_URL = "http://localhost:8000"
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def prepare_authenticated_headers(
    device_id: str,
    secret: str,
    payload_bytes: bytes,
    timestamp: Optional[int] = None,
    nonce: Optional[str] = None
) -> Dict[str, str]:
    """
    Constructs cryptographically authenticated request headers matching the FridgeASSIST IoT Gateway protocol.
    """
    ts = str(int(time.time())) if timestamp is None else str(int(timestamp))
    nc = secrets.token_hex(16) if nonce is None else nonce
    sig = DeviceGateway.compute_signature(
        device_id=device_id,
        timestamp_str=ts,
        nonce=nc,
        payload_bytes=payload_bytes,
        secret=secret
    )
    return {
        "X-Device-Id": device_id,
        "X-Timestamp": ts,
        "X-Nonce": nc,
        "X-Signature": sig
    }


def register_simulated_device(server_base_url: str, device_name: str = "ESP32-CAM-Sim") -> Tuple[str, str]:
    """Auto-registers device with the server to retrieve a valid device ID and HMAC secret."""
    endpoint = f"{server_base_url.rstrip('/')}/api/v1/devices"
    resp = requests.post(endpoint, data={"name": device_name, "household_id": "demo-household"})
    if resp.status_code != 200:
        raise RuntimeError(f"Device auto-registration failed: {resp.status_code} - {resp.text}")
    data = resp.json()
    return data["id"], data["secret"]


def get_image_candidates(data_dir: str = DATA_DIR) -> List[str]:
    """Finds candidate images in data/ directory for simulation."""
    patterns = [
        os.path.join(data_dir, "**", "*.jpg"),
        os.path.join(data_dir, "**", "*.png"),
        os.path.join(data_dir, "**", "*.jpeg")
    ]
    images = []
    for pattern in patterns:
        images.extend(glob.glob(pattern, recursive=True))
    return images


def send_capture(
    server_base_url: str,
    device_id: str,
    secret: str,
    image_bytes: bytes,
    filename: str = "capture.jpg"
) -> requests.Response:
    """Sends a single authenticated image capture to the IoT Gateway."""
    endpoint = f"{server_base_url.rstrip('/')}/iot/v1/captures"
    headers = prepare_authenticated_headers(device_id, secret, image_bytes)

    files = {"file": (filename, image_bytes, "image/jpeg")}
    return requests.post(endpoint, files=files, headers=headers, timeout=10)


def run_simulator():
    parser = argparse.ArgumentParser(description="FridgeASSIST 2.0 Authenticated IoT Simulator")
    parser.add_argument("--server", default=DEFAULT_SERVER_URL, help="Base server URL (default: http://localhost:8000)")
    parser.add_argument("--device-id", default=None, help="Device ID (auto-registers if omitted)")
    parser.add_argument("--secret", default=None, help="HMAC secret (auto-registers if omitted)")
    parser.add_argument("--interval", type=int, default=15, help="Interval in seconds between captures")
    parser.add_argument("--single-shot", action="store_true", help="Send a single capture and exit")
    parser.add_argument("--data-dir", default=DATA_DIR, help="Directory to search for images")
    args = parser.parse_args()

    print("==================================================")
    print(" FridgeASSIST 2.0 - Authenticated IoT Camera Sim ")
    print("==================================================")

    # 1. Device Enrollment
    device_id = args.device_id
    secret = args.secret

    if not device_id or not secret:
        print(f"Connecting to {args.server} to auto-enroll device...")
        try:
            device_id, secret = register_simulated_device(args.server)
            print(f"[OK] Registered Device ID: {device_id}")
            print(f"[OK] Pre-Shared Secret: {secret[:8]}...{secret[-4:]}")
        except Exception as e:
            print(f"[ERROR] Failed to enroll device: {e}")
            sys.exit(1)

    # 2. Candidate images
    images = get_image_candidates(args.data_dir)
    if not images:
        print(f"[WARN] No images found in {args.data_dir}. Generating minimal sample JPEG...")
        # Create minimal 1x1 test image bytes if directory is empty
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (100, 100), color="green").save(buf, format="JPEG")
        sample_bytes = buf.getvalue()
        images = [None]  # marker
    else:
        sample_bytes = None
        print(f"[OK] Found {len(images)} candidate images to cycle through.")

    # 3. Capture Loop
    print(f"\nTarget Endpoint: {args.server}/iot/v1/captures")
    print(f"Machine Identity: {device_id}")
    print("Beginning secure captures (Press Ctrl+C to stop)...")

    while True:
        try:
            if sample_bytes:
                img_bytes = sample_bytes
                filename = "simulated_camera.jpg"
            else:
                img_path = random.choice(images)
                filename = os.path.basename(img_path)
                with open(img_path, "rb") as f:
                    img_bytes = f.read()

            print(f"\n[IoT {device_id[:12]}] Capturing & signing: {filename} ({len(img_bytes)} bytes)")
            start = time.time()
            resp = send_capture(args.server, device_id, secret, img_bytes, filename)
            latency = (time.time() - start) * 1000

            if resp.status_code == 200:
                data = resp.json()
                print(f"   [OK] HMAC Gateway Verified ({latency:.1f}ms)")
                print(f"   [OK] Perception: {data.get('visual_status')} | Confidence: {data.get('confidence_word')} ({data.get('confidence'):.1%})")
                print(f"   [OK] Action: {data.get('recommendation')}")
            else:
                print(f"   [ERROR] Rejected by Gateway: {resp.status_code} - {resp.text}")

        except requests.exceptions.ConnectionError:
            print("   [WARN] Server not reachable. Is the backend running on port 8000?")
        except Exception as e:
            print(f"   [ERROR] Error: {e}")

        if args.single_shot:
            print("\nSingle-shot completed. Exiting.")
            break

        print(f"   Sleeping {args.interval}s...")
        time.sleep(args.interval)


if __name__ == "__main__":
    run_simulator()
