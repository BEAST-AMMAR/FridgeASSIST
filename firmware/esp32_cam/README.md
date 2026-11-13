# ESP32-CAM Fridge Monitor Firmware

This directory contains the production-ready Arduino C++ firmware for the **AI-Thinker ESP32-CAM** board to turn any standard refrigerator into an automated, smart AI fridge.

---

## 🛠️ Hardware Requirements

1. **AI-Thinker ESP32-CAM** (with OV2640 camera module).
2. **FTDI USB-to-TTL Serial Adapter** (or ESP32-CAM-MB micro-USB programmer base).
3. **Power Source:** 5V 2A micro-USB cable, power bank, or rechargeable 18650 Li-ion battery.
4. *(Optional)* Magnetic reed switch (door contact sensor) connected to GPIO 13 to trigger captures automatically whenever the fridge door is closed.

---

## 🔌 Pin Connections (FTDI to ESP32-CAM for Flashing)

| FTDI Programmer | ESP32-CAM Pin | Notes |
|---|---|---|
| **VCC (5V)** | **5V** | Do not use 3.3V (causes camera brownouts) |
| **GND** | **GND** | Common ground |
| **TX** | **U0R (GPIO 3)** | Serial RX |
| **RX** | **U0T (GPIO 1)** | Serial TX |
| **GND** | **GPIO 0** | **Connect only during flashing**; disconnect for normal run |

---

## ⚙️ Configuration

Open `esp32_cam.ino` in Arduino IDE or VS Code PlatformIO and configure lines 22–32:

```cpp
const char* WIFI_SSID     = "YOUR_HOME_WIFI";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Replace with your computer or server's local IP address
const char* SERVER_BASE_URL = "http://192.168.1.100:8000";

// Device credentials generated from FridgeASSIST API:
const char* DEVICE_ID     = "your-device-uuid";
const char* DEVICE_SECRET = "your-64-character-hex-secret";
```

### How to Register a New Camera & Get the Secret
Run this in PowerShell / terminal or via curl:
```bash
curl -X POST "http://localhost:8000/api/v1/devices" -d "name=Fridge-Cam-01&household_id=demo-household"
```
The server will return your `id` and `secret`. Copy them into `esp32_cam.ino`.

---

## 🚀 How to Flash with Arduino IDE

1. **Install ESP32 Board Definition:**
   * Go to `File` > `Preferences` > *Additional Board Manager URLs*:
     `https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json`
   * Open `Tools` > `Board` > `Boards Manager...`, search for `esp32` and install version `2.0.14+`.
2. **Select Board Settings:**
   * **Board:** `AI Thinker ESP32-CAM`
   * **CPU Frequency:** `240MHz`
   * **Flash Frequency:** `80MHz`
   * **Flash Mode:** `QIO`
   * **Partition Scheme:** `Huge APP (3MB No OTA/1MB SPIFFS)`
   * **Port:** Select your FTDI COM port.
3. **Flashing:**
   * Connect `GPIO 0` to `GND`.
   * Press the physical `RST` button on the back of the ESP32-CAM.
   * Click **Upload**.
   * Once upload displays `100% (Done uploading)`, disconnect `GPIO 0` from `GND` and press `RST` once more.
4. **Monitor Output:**
   * Open Serial Monitor at **115200 baud**.
   * You will see:
     ```
     [WIFI] Connecting to YOUR_WIFI... Connected!
     [NTP] Synchronizing network clock... Done!
     [CAMERA] Frame captured! Size: 48120 bytes
     [AUTH] Signature computed.
     [HTTP] Transmitting photo to /iot/v1/captures...
     [SUCCESS] Capture accepted by FridgeASSIST Hub!
     [POWER] Entering deep sleep for 1800 seconds...
     ```

---

## 🔒 Security Guarantee
Every photo transmitted is cryptographically signed using **HMAC-SHA256**. The server verifies:
* The pre-shared 256-bit secret.
* An active timestamp window ($\pm 300\text{s}$).
* A single-use sliding nonce to reject replay attacks.
