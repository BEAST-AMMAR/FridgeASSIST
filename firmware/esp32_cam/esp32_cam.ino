/**
 * ============================================================================
 * FridgeASSIST 2.0 — ESP32-CAM Autonomous Refrigerator Monitor Firmware
 * Target Hardware: AI-Thinker ESP32-CAM (OV2640 Sensor + PSRAM)
 * ============================================================================
 * Features:
 * - Autonomous periodic or door-switch wake-up.
 * - Captures high-resolution JPEG snapshot of fridge interior.
 * - Cryptographic HMAC-SHA256 request authentication using mbedtls.
 * - Sends headers: X-Device-Id, X-Timestamp, X-Nonce, X-Signature.
 * - Transmits to /iot/v1/captures for zero-friction autonomous inventory logging.
 * - Low-power deep sleep between capture cycles.
 * ============================================================================
 */

#include "esp_camera.h"
#include <WiFi.h>
#include <HTTPClient.h>
#include <time.h>
#include "mbedtls/md.h"

// ============================================================================
// Network & Server Configuration (Update for your network)
// ============================================================================
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Server Base URL (e.g., http://192.168.1.100:8000)
const char* SERVER_BASE_URL = "http://192.168.1.100:8000";

// Pre-Shared Device Identity (Obtained from /api/v1/devices or admin registration)
const char* DEVICE_ID     = "8d533e2d-a074-4b74-821a-d5fb72bafff6";
const char* DEVICE_SECRET = "b4f2c9e7a1d3f58204689cbed07142a35689ef0123456789abcdef0123456789";

// Interval in seconds between automatic captures (e.g., 1800s = 30 minutes)
const uint64_t SLEEP_INTERVAL_SECONDS = 1800;

// NTP Time Server
const char* NTP_SERVER = "pool.ntp.org";
const long  GMT_OFFSET_SEC = 0;
const int   DAYLIGHT_OFFSET_SEC = 0;

// ============================================================================
// Camera Pin Mapping (AI-Thinker Model)
// ============================================================================
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22
#define FLASH_LED_PIN      4  // Onboard bright flash LED

// ============================================================================
// Cryptographic Helper Functions
// ============================================================================

// Compute SHA-256 hash of byte buffer -> hex string
String computeSHA256(const uint8_t* data, size_t len) {
    byte shaResult[32];
    mbedtls_md_context_t ctx;
    mbedtls_md_type_t md_type = MBEDTLS_MD_SHA256;

    mbedtls_md_init(&ctx);
    mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(md_type), 0);
    mbedtls_md_starts(&ctx);
    mbedtls_md_update(&ctx, data, len);
    mbedtls_md_finish(&ctx, shaResult);
    mbedtls_md_free(&ctx);

    String hashStr = "";
    for (int i = 0; i < 32; i++) {
        if (shaResult[i] < 16) hashStr += "0";
        hashStr += String(shaResult[i], HEX);
    }
    return hashStr;
}

// Compute HMAC-SHA256 signature
String computeHMACSHA256(const String& key, const String& message) {
    byte hmacResult[32];
    mbedtls_md_context_t ctx;
    mbedtls_md_type_t md_type = MBEDTLS_MD_SHA256;

    mbedtls_md_init(&ctx);
    mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(md_type), 1);
    mbedtls_md_hmac_starts(&ctx, (const unsigned char*)key.c_str(), key.length());
    mbedtls_md_hmac_update(&ctx, (const unsigned char*)message.c_str(), message.length());
    mbedtls_md_hmac_finish(&ctx, hmacResult);
    mbedtls_md_free(&ctx);

    String hmacStr = "";
    for (int i = 0; i < 32; i++) {
        if (hmacResult[i] < 16) hmacStr += "0";
        hmacStr += String(hmacResult[i], HEX);
    }
    return hmacStr;
}

// Generate random 16-byte hex nonce
String generateNonce() {
    String nonce = "";
    for (int i = 0; i < 16; i++) {
        byte b = esp_random() % 256;
        if (b < 16) nonce += "0";
        nonce += String(b, HEX);
    }
    return nonce;
}

// Get current UTC epoch timestamp
unsigned long getEpochTime() {
    time_t now;
    struct tm timeinfo;
    if (!getLocalTime(&timeinfo)) {
        return 0;
    }
    time(&now);
    return now;
}

// ============================================================================
// Camera Setup
// ============================================================================
bool initCamera() {
    camera_config_t config;
    config.ledc_channel = LEDC_CHANNEL_0;
    config.ledc_timer   = LEDC_TIMER_0;
    config.pin_d0       = Y2_GPIO_NUM;
    config.pin_d1       = Y3_GPIO_NUM;
    config.pin_d2       = Y4_GPIO_NUM;
    config.pin_d3       = Y5_GPIO_NUM;
    config.pin_d4       = Y6_GPIO_NUM;
    config.pin_d5       = Y7_GPIO_NUM;
    config.pin_d6       = Y8_GPIO_NUM;
    config.pin_d7       = Y9_GPIO_NUM;
    config.pin_xclk     = XCLK_GPIO_NUM;
    config.pin_pclk     = PCLK_GPIO_NUM;
    config.pin_vsync    = VSYNC_GPIO_NUM;
    config.pin_href     = HREF_GPIO_NUM;
    config.pin_sscb_sda = SIOD_GPIO_NUM;
    config.pin_sscb_scl = SIOC_GPIO_NUM;
    config.pin_pwdn     = PWDN_GPIO_NUM;
    config.pin_reset    = RESET_GPIO_NUM;
    config.xclk_freq_hz = 20000000;
    config.pixel_format = PIXFORMAT_JPEG;

    // Use SVGA (800x600) for balance between inference accuracy and transmission speed
    config.frame_size   = FRAMESIZE_SVGA;
    config.jpeg_quality = 12; // 10-63 (lower = higher quality)
    config.fb_count     = 2;

    esp_err_t err = esp_camera_init(&config);
    if (err != ESP_OK) {
        Serial.printf("[ERROR] Camera init failed with error 0x%x\n", err);
        return false;
    }

    sensor_t* s = esp_camera_sensor_get();
    if (s != NULL) {
        s->set_whitebal(s, 1);       // Auto white balance
        s->set_exposure_ctrl(s, 1);  // Auto exposure
    }
    return true;
}

// ============================================
// Connect to Wi-Fi & Sync Clock
// ============================================
bool connectWiFiAndSyncTime() {
    Serial.printf("[WIFI] Connecting to %s", WIFI_SSID);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    int attempts = 0;
    while (WiFi.status() != WL_CONNECTED && attempts < 25) {
        delay(500);
        Serial.print(".");
        attempts++;
    }

    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("\n[ERROR] Wi-Fi connection timed out.");
        return false;
    }

    Serial.printf("\n[SUCCESS] Wi-Fi Connected! IP: %s\n", WiFi.localIP().toString().c_str());

    // Sync NTP Time
    configTime(GMT_OFFSET_SEC, DAYLIGHT_OFFSET_SEC, NTP_SERVER);
    Serial.print("[NTP] Synchronizing network clock...");
    time_t now = 0;
    attempts = 0;
    while (now < 100000 && attempts < 20) {
        delay(500);
        time(&now);
        Serial.print(".");
        attempts++;
    }
    Serial.printf(" Done! Epoch: %lu\n", (unsigned long)now);
    return true;
}

// ============================================================================
// Main Execution Workflow (Run Once per Wake Cycle)
// ============================================================================
void setup() {
    Serial.begin(115200);
    delay(1000);
    Serial.println("\n=========================================");
    Serial.println("  FridgeASSIST 2.0 — ESP32-CAM Monitor  ");
    Serial.println("=========================================");

    // 1. Initialize Camera
    if (!initCamera()) {
        Serial.println("[FATAL] Camera initialization failed. Sleeping...");
        esp_deep_sleep(10 * 1000000ULL);
        return;
    }

    // 2. Connect Wi-Fi and Sync Clock
    if (!connectWiFiAndSyncTime()) {
        Serial.println("[FATAL] Network failed. Sleeping...");
        esp_deep_sleep(30 * 1000000ULL);
        return;
    }

    // 3. Briefly trigger illumination & capture frame
    pinMode(FLASH_LED_PIN, OUTPUT);
    digitalWrite(FLASH_LED_PIN, HIGH);
    delay(150); // Sensor stabilization
    camera_fb_t* fb = esp_camera_fb_get();
    digitalWrite(FLASH_LED_PIN, LOW);

    if (!fb) {
        Serial.println("[ERROR] Camera frame buffer capture failed.");
        esp_deep_sleep(10 * 1000000ULL);
        return;
    }
    Serial.printf("[CAMERA] Frame captured! Size: %u bytes\n", fb->len);

    // 4. Construct Cryptographic HMAC Authentication Headers
    unsigned long timestamp = getEpochTime();
    String nonce = generateNonce();
    String bodyHash = computeSHA256(fb->buf, fb->len);

    // Signature payload canonical string: device_id|timestamp|nonce|sha256(body)
    String canonicalMsg = String(DEVICE_ID) + "|" + String(timestamp) + "|" + nonce + "|" + bodyHash;
    String signature = computeHMACSHA256(DEVICE_SECRET, canonicalMsg);

    Serial.printf("[AUTH] Timestamp: %lu | Nonce: %s\n", timestamp, nonce.c_str());
    Serial.printf("[AUTH] Digest: %s\n", bodyHash.c_str());
    Serial.printf("[AUTH] Signature: %s\n", signature.c_str());

    // 5. Transmit Snapshot to Secure Gateway Endpoint
    HTTPClient http;
    String targetUrl = String(SERVER_BASE_URL) + "/iot/v1/captures";
    http.begin(targetUrl);

    // Attach HMAC-SHA256 cryptographic headers
    http.addHeader("X-Device-Id", DEVICE_ID);
    http.addHeader("X-Timestamp", String(timestamp));
    http.addHeader("X-Nonce", nonce);
    http.addHeader("X-Signature", signature);
    http.addHeader("Content-Type", "image/jpeg");

    Serial.println("[HTTP] Transmitting photo to /iot/v1/captures...");
    int httpResponseCode = http.POST(fb->buf, fb->len);

    if (httpResponseCode == 200 || httpResponseCode == 202) {
        String response = http.getString();
        Serial.println("[SUCCESS] Capture accepted by FridgeASSIST Hub!");
        Serial.printf("[HUB RESPONSE] %s\n", response.c_str());
    } else {
        Serial.printf("[ERROR] HTTP Transmission failed. Code: %d\n", httpResponseCode);
        String errResp = http.getString();
        Serial.printf("[HUB ERROR] %s\n", errResp.c_str());
    }

    http.end();
    esp_camera_fb_return(fb);

    // 6. Enter Deep Sleep (Saves Battery between intervals)
    Serial.printf("[POWER] Entering deep sleep for %llu seconds...\n", SLEEP_INTERVAL_SECONDS);
    esp_sleep_enable_timer_wakeup(SLEEP_INTERVAL_SECONDS * 1000000ULL);
    esp_deep_sleep_start();
}

void loop() {
    // Execution will never reach loop() because ESP32 enters deep sleep in setup()
}
