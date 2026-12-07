#include <Arduino.h>
#include "esp_camera.h"

// Camera connector wiring for ESP32-S3-EYE-compatible carriers.
bool cameraReady = false;

void setup() {
  Serial.begin(4000000);
  delay(800);
  Serial.printf("Flash %u MiB, PSRAM %u MiB\n", ESP.getFlashChipSize() >> 20, ESP.getPsramSize() >> 20);
  camera_config_t c = {};
  c.pin_pwdn = -1;
  c.pin_reset = -1;
  c.pin_xclk = 15;
  c.pin_sccb_sda = 4;
  c.pin_sccb_scl = 5;
  c.pin_d0 = 11;
  c.pin_d1 = 9;
  c.pin_d2 = 8;
  c.pin_d3 = 10;
  c.pin_d4 = 12;
  c.pin_d5 = 18;
  c.pin_d6 = 17;
  c.pin_d7 = 16;
  c.pin_vsync = 6;
  c.pin_href = 7;
  c.pin_pclk = 13;
  c.xclk_freq_hz = 20000000;
  c.ledc_timer = LEDC_TIMER_0;
  c.ledc_channel = LEDC_CHANNEL_0;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_SVGA;
  c.jpeg_quality = 10;
  c.fb_count = 2;
  c.grab_mode = CAMERA_GRAB_LATEST;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("Camera initialization failed: %s (0x%x)\n", esp_err_to_name(err), err);
    return;
  }
  cameraReady = true;
  Serial.printf("Sensor PID 0x%04x. Send p for a frame report.\n", esp_camera_sensor_get()->id.PID);
}

void loop() {
  if (!Serial.available()) { delay(1); return; }
  int command = Serial.read();
  if (command != 'p' && command != 'j') return;
  if (!cameraReady) { Serial.println("Camera offline"); return; }
  camera_fb_t *frame = esp_camera_fb_get();
  if (!frame) { Serial.println("Frame capture failed"); return; }
  Serial.printf("FRAME %u %u %u PID %04x\n", (unsigned)frame->width, (unsigned)frame->height, (unsigned)frame->len, esp_camera_sensor_get()->id.PID);
  if (command == 'j') Serial.write(frame->buf, frame->len);
  esp_camera_fb_return(frame);
}
