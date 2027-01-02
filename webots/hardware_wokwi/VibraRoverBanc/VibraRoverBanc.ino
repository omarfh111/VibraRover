#include <Arduino.h>
#include <Wire.h>
#include <cstring>
#include "hazard_tree.h"

constexpr int FRONT_POT = 4;
constexpr int GROUND_POT = 5;
constexpr int LED_CLEAR = 16;
constexpr int LED_BLOCK = 17;
constexpr int LED_HOLE = 18;
constexpr uint8_t MPU = 0x68;

bool imuReady = false;

bool startImu() {
  Wire.begin(8, 9);
  Wire.beginTransmission(MPU);
  Wire.write(0x6B);
  Wire.write(0);
  if (Wire.endTransmission() != 0) return false;
  Wire.beginTransmission(MPU);
  Wire.write(0x75);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU, static_cast<uint8_t>(1)) != 1) return false;
  return Wire.read() == 0x68;
}

int readMm(int pin, int lo, int hi) {
  return lo + (analogRead(pin) * (hi - lo) + 2047) / 4095;
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  pinMode(LED_CLEAR, OUTPUT);
  pinMode(LED_BLOCK, OUTPUT);
  pinMode(LED_HOLE, OUTPUT);
  imuReady = startImu();
  Serial.println("VibraRover | Banc ESP32-S3 | capteurs de distance emules par potentiometres");
  Serial.println(imuReady ? "MPU-6050 I2C detecte" : "MPU-6050 I2C absent");
}

void loop() {
  const int front = readMm(FRONT_POT, 0, 800);
  const int ground = readMm(GROUND_POT, 50, 350);
  const char* danger = predictHazard(front, ground);
  digitalWrite(LED_CLEAR, std::strcmp(danger, "LIBRE") == 0);
  digitalWrite(LED_BLOCK, std::strcmp(danger, "OBSTACLE") == 0);
  digitalWrite(LED_HOLE, std::strcmp(danger, "TROU") == 0);
  static unsigned lastPrint = 0;
  if (millis() - lastPrint >= 250) {
    lastPrint = millis();
    Serial.printf("avant=%d mm | vers le sol=%d mm | %s\n", front, ground, danger);
  }
  delay(10);
}
