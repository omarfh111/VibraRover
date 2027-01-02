// VibraRover Damacia | ESP32 DevKitC / ESP32-WROOM-32E
// RX2 only. Do not connect a 5 V signal to GPIO16. See ../README.md.
#define WOKWI_TEST 1
#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <Preferences.h>
#include <esp_system.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>

// Empty SSID creates a private AP. For LAN mode set BOTH values locally.
const char* const LAN_SSID = "";
const char* const LAN_KEY = "";
#include "Telemetry.h"
WebServer server(80);
portMUX_TYPE guard=portMUX_INITIALIZER_UNLOCKED;
Rover::Record latest={};
void readUno(void*) {
  Rover::Reader parser;
  Rover::Frame f={};
  for (;;) {
    while (Serial2.available()) {
      if (!parser.push(Serial2.read(),f)) {
        // Pair a hint to the original S frame without extending its lifetime.
        if (parser.companion) {
          portENTER_CRITICAL(&guard);
          if (latest.set && latest.f.us==parser.modelTime) latest.f.approach=parser.hint;
          portEXIT_CRITICAL(&guard);
        }
        continue;
      }
      portENTER_CRITICAL(&guard);
      latest.f=f; latest.arrival=millis(); ++latest.seq; latest.set=true;
      portEXIT_CRITICAL(&guard);
    }
    vTaskDelay(1);
  }
}
void snapshot(char *out, size_t len) {
  portENTER_CRITICAL(&guard);
  if (latest.set && uint32_t(millis()-latest.arrival)>1000) latest.set=false;
  Rover::Record copy=latest;
  portEXIT_CRITICAL(&guard);
  Rover::render(copy,millis(),out,len,WOKWI_TEST);
}
void statusPage() {
  char out[256]; snapshot(out,sizeof(out));
  server.sendHeader("Cache-Control","no-store");
  server.send(200,"application/json",out);
}
void setup() {
  Serial.begin(115200);
  Serial2.setRxBufferSize(1024);
  Serial2.begin(115200,SERIAL_8N1,16,17); // TX2 physically disconnected
  if (xTaskCreate(readUno,"uno",4096,nullptr,2,nullptr)!=pdPASS) {
    Serial.println("UART task failed"); return;
  }
#if WOKWI_TEST
  Serial.println("DEMO WOKWI | simulated Uno on TX1 GPIO25 -> RX2 GPIO16");
  Serial1.begin(115200,SERIAL_8N1,26,25);
  WiFi.mode(WIFI_STA);
  WiFi.begin("Wokwi-GUEST","",6);
#else
  if (*LAN_SSID) {
    WiFi.mode(WIFI_STA); WiFi.setAutoReconnect(true);
    WiFi.begin(LAN_SSID, LAN_KEY);
    Serial.println("Wi-Fi LAN 2.4 GHz...");
  } else {
    Preferences prefs;
    if (!prefs.begin("vibrarover",false)) { Serial.println("NVS error"); return; }
    String key=prefs.getString("apkey","");
    WiFi.mode(WIFI_AP);
    if (key.length()!=16) {
      char randomKey[17];
      snprintf(randomKey,sizeof(randomKey),"%08lx%08lx",(unsigned long)esp_random(),(unsigned long)esp_random());
      key=randomKey;
      if (!prefs.putString("apkey",key)) { Serial.println("NVS write failed"); prefs.end(); return; }
    }
    prefs.end();
    char name[32];
    snprintf(name,sizeof(name),"VibraRover-%06lX",(unsigned long)(ESP.getEfuseMac()&0xffffff));
    if (!WiFi.softAP(name,key.c_str())) { Serial.println("AP error"); return; }
    Serial.printf("Wi-Fi: %s   Cle: %s\n",name,key.c_str());
    Serial.print("http://"); Serial.println(WiFi.softAPIP());
  }
#endif
  server.on("/",HTTP_GET,[](){server.send_P(200,"text/html; charset=utf-8",PANEL);});
  server.on("/status",HTTP_GET,statusPage);
  server.begin();
}
void loop() {
  static uint32_t lastLog=0;
  static bool linked=false;
  uint32_t now=millis();
#if WOKWI_TEST
  static uint32_t lastDemo=0;
  static unsigned tick=0;
  if (now-lastDemo>=250) {
    lastDemo=now;
    const char *samples[]={
      "LISSE,155,600,36,524,ROULE","RUGUEUX,95,460,36,544,ROULE",
      "AUTRE,0,180,36,524,OBSTACLE","AUTRE,0,215,36,524,OBSTACLE",
      "SOUPLE,95,350,36,544,ROULE","AUTRE,0,0,36,524,ECHO"
    };
    unsigned phase=(tick++/8)%7;
    if (phase<6) Serial1.printf("S,%lu,%s\r\n",(unsigned long)micros(),samples[phase]);
  }
#endif
  server.handleClient();
  if (WiFi.getMode()==WIFI_STA) {
    bool connected=WiFi.status()==WL_CONNECTED;
    if (connected && !linked) { Serial.print("http://"); Serial.println(WiFi.localIP()); }
    if (!connected && linked) Serial.println("Wi-Fi perdu");
    linked=connected;
  }
  if (now-lastLog>=500) {
    lastLog=now; char out[256]; snapshot(out,sizeof(out)); Serial.println(out);
  }
  delay(2);
}
