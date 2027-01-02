// ESP32 Dev Module. USB setup at 115200, UART2 to the level shifter.
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Preferences.h>
#include <mbedtls/md.h>
#include <esp_random.h>

Preferences prefs;
WiFiUDP udp;
uint8_t secret[16], challenge[8], report[11];
uint32_t reportAt;
bool availableReport = false, online = false;
uint8_t leftCmd = 0, rightCmd = 0;
const uint16_t PORT = 4210;

uint8_t crc8(const uint8_t *p, uint8_t n) {
  uint8_t crc = 0;
  while (n--) {
    crc ^= *p++;
    for (byte i=0; i<8; ++i) crc = (crc & 128) ? (crc << 1) ^ 7 : crc << 1;
  }
  return crc;
}

bool signPacket(const uint8_t *data, size_t len, uint8_t *tag) {
  const auto *md = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  return md && !mbedtls_md_hmac(md, secret, sizeof(secret), data, len, tag);
}

String usbLine() {
  String s;
  for (;;) {
    if (!Serial.available()) { delay(10); continue; }
    char c = Serial.read();
    if (c == '\n') return s;
    if (c != '\r' && s.length() < 64) s += c;
  }
}

void setup() {
  Serial.begin(115200);
  Serial2.begin(38400, SERIAL_8N1, 16, 17);
  delay(800);
  prefs.begin("vibra", false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  if (!prefs.isKey("ssid") || prefs.getBytesLength("key") != sizeof(secret)) {
    Serial.println("Serial Monitor: Newline. Send 2.4 GHz Wi-Fi name:");
    String name = usbLine();
    Serial.println("Send Wi-Fi password (private):");
    String pass = usbLine();
    if (!name.length() || name.length()>32 || pass.length()<8) {
      Serial.println("Use a protected Wi-Fi network. Reset and retry.");
      while (true) delay(1000);
    }
    esp_fill_random(secret, sizeof(secret));
    prefs.putBytes("key", secret, sizeof(secret));
    prefs.putString("pass", pass);
    prefs.putString("ssid", name);
  }
  if (prefs.getBytes("key", secret, sizeof(secret)) != sizeof(secret)) {
    Serial.println("Storage error. No commands enabled.");
    while (true) delay(1000);
  }
  Serial.print("Private pairing key: ");
  for (byte b : secret) Serial.printf("%02x", b);
  Serial.println("\nSend RESETWIFI with Newline to change network and key.");
  WiFi.begin(prefs.getString("ssid").c_str(), prefs.getString("pass").c_str());
  WiFi.setAutoReconnect(true);
  Serial.println("Connecting...");
}

// Uno initiates each exchange. Reply once, even if the PC is offline.
// Never reuse a drive command for a second report.
void uartService() {
  static byte frame[11], n = 0;
  static uint32_t lastByte = 0;
  while (Serial2.available()) {
    if (millis() - lastByte > 15) n = 0;
    lastByte = millis();
    byte b = Serial2.read();
    if (!n && b != 0xA5) continue;
    frame[n++] = b;
    if (n < sizeof(frame)) continue;
    n = 0;
    if (crc8(frame, 10) != frame[10]) continue;
    bool fresh = availableReport && online && millis()-reportAt < 120 &&
                 frame[1] == byte(report[1]+1);
    if (!fresh) leftCmd = rightCmd = 0;
    byte reply[] = {0x5A, frame[1], leftCmd, rightCmd, 0};
    reply[4] = crc8(reply, 4);
    Serial2.write(reply, sizeof(reply));
    leftCmd = rightCmd = 0;
    memcpy(report, frame, sizeof(report));
    esp_fill_random(challenge, sizeof(challenge));
    reportAt = millis();
    availableReport = true;
  }
}

void networkService() {
  int len = udp.parsePacket();
  if (!len) return;
  byte buf[59];
  int n = udp.read(buf, sizeof(buf));
  udp.clear();
  if (!availableReport || millis()-reportAt >= 110 || len != n) return;
  if (n == 8) {
    // Echo the PC nonce, then the per-sample challenge and raw Uno report.
    memcpy(buf+8, challenge, 8);
    memcpy(buf+16, report, 11);
    if (signPacket(buf, 27, buf+27) && udp.beginPacket(udp.remoteIP(), udp.remotePort())) {
      udp.write(buf, 59);
      udp.endPacket();
    }
  } else if (n == 42 && !memcmp(buf, challenge, 8)) {
    byte mac[32];
    if (!signPacket(buf, 10, mac)) return;
    byte diff = 0;
    for (byte i=0; i<32; ++i) diff |= mac[i] ^ buf[10+i];
    if (diff || buf[8]>120 || buf[9]>120) return;
    leftCmd = buf[8];
    rightCmd = buf[9];
    // Retire the challenge so a duplicate cannot restore previous PWM.
    esp_fill_random(challenge, sizeof(challenge));
  }
}

void loop() {
  uartService();
  if (Serial.available() && usbLine()=="RESETWIFI") {
    prefs.clear();
    WiFi.disconnect(true, true);
    ESP.restart();
  }
  if (WiFi.status() != WL_CONNECTED) {
    if (online) udp.stop();
    online = availableReport = false;
    leftCmd = rightCmd = 0;
  } else if (!online) {
    online = udp.begin(PORT);
    if (online) {
      Serial.print("ESP32 IP: ");
      Serial.println(WiFi.localIP());
    }
  } else {
    networkService();
  }
  delay(1);
}
