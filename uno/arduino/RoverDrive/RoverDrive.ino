// VibraRover physical Uno R3. Open this entire folder in the Arduino IDE.
#include <Wire.h>
#include <SoftwareSerial.h>
#include <util/atomic.h>
#include <avr/wdt.h>
#include "model.h"
#include "vibra_features.h"
#include "obstacle_model.h"
#include "hole_model.h"

// Enable only with a mounted, calibrated VL53L0X and the Pololu library.
#ifndef USE_GROUND
#define USE_GROUND 0
#endif
#if USE_GROUND
#include <VL53L0X.h>
VL53L0X tof;
#endif

const byte STBY=10, LEFT_PWM=5, RIGHT_PWM=3, TRIG=11, ECHO=12, MPU=0x68;
const uint16_t STOP_MM=25, START_MM=300;
SoftwareSerial bridge(2, 4);
vr::Windows windows;
byte terrain=255, appliedL=0, appliedR=0, seq=0, clearCount=0;
uint16_t front=0, ground=65535, history[5]={};
byte historyCount=0;
bool imuOK=false, approach=true, groundStop=USE_GROUND, requireZero=true;
uint32_t sampleAt, lastReply, lastReport, retryAt, lastRange;
bool waiting=false;

// Timer1 is independent of D3 and D5 PWM. Sample PB4 (D12) at 32 us
// only during the echo window. SoftwareSerial owns all PCINT vectors.
volatile byte echoState=0;
volatile uint16_t riseTicks, widthTicks;
ISR(TIMER1_COMPA_vect) {
  if (PINB & _BV(PB4)) {
    if (echoState==1) { riseTicks=TCNT1; echoState=2; }
  } else if (echoState==2) {
    widthTicks=uint16_t(TCNT1-riseTicks);
    echoState=3;
    TIMSK1=0;
  }
  OCR1A+=64;
}

void stopDrive() {
  digitalWrite(STBY, LOW);
  analogWrite(LEFT_PWM, 0);
  analogWrite(RIGHT_PWM, 0);
  appliedL=appliedR=0;
}

bool sensorsReady() {
  return imuOK && terrain<4 && clearCount>=3 && !groundStop && millis()-lastRange<140;
}

void drive(byte l, byte r) {
  if (!l && !r) { stopDrive(); requireZero=false; return; }
  if (requireZero || !sensorsReady() || l>120 || r>120) {
    stopDrive();
    requireZero=true;
    return;
  }
  byte cap=(approach || terrain!=vr::LISSE) ? 95 : 120;
  appliedL=min(l,cap);
  appliedR=min(r,cap);
  analogWrite(LEFT_PWM,appliedL);
  analogWrite(RIGHT_PWM,appliedR);
  digitalWrite(STBY,HIGH);
}

bool readImu(byte reg, byte *data, byte count) {
  Wire.clearWireTimeoutFlag();
  Wire.beginTransmission(MPU);
  Wire.write(reg);
  if (Wire.endTransmission(false) || Wire.requestFrom(MPU,count)!=count) return false;
  for (byte i=0;i<count;++i) data[i]=Wire.read();
  return !Wire.getWireTimeoutFlag();
}

bool setImu(byte reg, byte value) {
  Wire.beginTransmission(MPU);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission()==0;
}

bool initImu() {
  byte id;
  if (!readImu(0x75,&id,1) || (id!=0x70 && id!=0x68)) return false;
  // Wake, +/-2 g, 100 Hz. MPU6500 has a separate accelerometer filter.
  return setImu(0x6B,1) && setImu(0x1C,0) && setImu(0x1A,3)
    && (id!=0x70 || setImu(0x1D,3)) && setImu(0x19,9);
}

void sampleImu() {
  if (!imuOK) {
    if ((int32_t)(millis()-retryAt)<0) return;
    retryAt=millis()+1000;
    imuOK=initImu();
    return;
  }
  byte data[6];
  if (!readImu(0x3B,data,6)) {
    imuOK=false; terrain=255; windows.reset(); return;
  }
  int16_t xyz[3];
  for (byte i=0;i<3;i++) xyz[i]=int16_t((uint16_t(data[2*i])<<8)|data[2*i+1]);
  uint16_t f[7];
  if (windows.push(xyz,(appliedL+appliedR)/2,f)) terrain=vr::predict(f);
}

#if USE_GROUND
bool groundStarted=false;
uint32_t lastGround=0;
void sampleGround() {
  static uint16_t old[2];
  static byte count=0;
  if (groundStarted && millis()-lastGround<150 && !(tof.readReg(0x13)&7)) return;
  if (groundStarted && (tof.readReg(0x13)&7)) {
    byte status=(tof.readReg(0x14)>>3)&15;
    uint16_t mm=tof.readRangeContinuousMillimeters();
    if (!tof.timeoutOccurred() && status==11 && mm>=30 && mm<=900) {
      lastGround=millis();
      ground=mm;
      groundStop=mm>=135 || count<2 || hole::possible(mm,int16_t(mm)-int16_t(old[0]));
      old[0]=old[1]; old[1]=mm;
      if (count<2) count++;
      return;
    }
  }
  count=0; ground=0; groundStop=true;
}
#endif

void finishPing();
uint16_t echoBusyCount=0;

void startPing() {
  // A module still HIGH from the previous ping has no new rising edge.
  // Never time just the tail of that pulse as a valid distance.
  if (digitalRead(ECHO)==HIGH) {
    ++echoBusyCount;
    TIMSK1=0;
    echoState=0;
    finishPing();
    return;
  }
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
    echoState=1;
    OCR1A=TCNT1+64;
    TIFR1=_BV(OCF1A);
    TIMSK1=_BV(OCIE1A);
  }
  digitalWrite(TRIG,HIGH); delayMicroseconds(10); digitalWrite(TRIG,LOW);
}

void finishPing() {
  TIMSK1=0;
  uint16_t ticks=echoState==3 ? widthTicks : 0;
  echoState=0;
  uint16_t mm=(uint32_t(ticks)*10+58)/116;
  front=(mm>=20 && mm<=4000) ? mm : 0;
  lastRange=millis();
  if (front<=STOP_MM) {
    clearCount=historyCount=0; approach=true;
    stopDrive(); requireZero=true;
    return;
  }
  if (front>=START_MM && clearCount<3) ++clearCount;
  else if (front<START_MM && clearCount<3) clearCount=0;
  for (byte i=0;i<4;++i) history[i]=history[i+1];
  history[4]=front;
  if (historyCount<5) historyCount++;
  approach=historyCount<5 || obstacle::shouldSlow(front,int16_t(history[0])-int16_t(front));
}

byte crc8(const byte *p, byte n) {
  byte crc=0;
  while (n--) {
    crc ^= *p++;
    for (byte i=0;i<8;i++) crc=(crc&128) ? (crc<<1)^7 : crc<<1;
  }
  return crc;
}

void report() {
  byte flags=imuOK | (approach<<1) | (groundStop<<2) | (sensorsReady()<<3) | (requireZero<<4);
  byte msg[]={0xA5,++seq,byte(front),byte(front>>8),byte(ground),byte(ground>>8),
              terrain,flags,appliedL,appliedR,0};
  msg[10]=crc8(msg,10);
  bridge.write(msg,sizeof(msg));
  lastReport=millis();
  waiting=true;
  if (!(seq%12)) {
    Serial.print(F("mm=")); Serial.print(front);
    Serial.print(F(" terrain=")); Serial.print(terrain);
    Serial.print(F(" PWM=")); Serial.print(appliedL); Serial.write('/');
    Serial.print(appliedR); Serial.print(F(" busy=")); Serial.print(echoBusyCount);
    Serial.print(F(" link="));
    Serial.println(millis()-lastReply<180 ? F("OK") : F("WAIT"));
  }
}

void receiveReply() {
  static byte msg[5], n=0;
  while (bridge.available()) {
    byte b=bridge.read();
    if (!waiting || millis()-lastReport>35) { n=0; continue; }
    if (!n && b!=0x5A) continue;
    msg[n++]=b;
    if (n<5) continue;
    n=0;
    if (msg[1]!=seq || crc8(msg,4)!=msg[4]) continue;
    waiting=false;
    lastReply=millis();
    drive(msg[2],msg[3]);
  }
  if (waiting && millis()-lastReport>35) {
    n=0; waiting=false; stopDrive(); requireZero=true;
  }
}

void setup() {
  digitalWrite(STBY,LOW); pinMode(STBY,OUTPUT);
  const byte pins[]={3,5,6,7,8,9,11};
  for (byte pin : pins) pinMode(pin,OUTPUT);
  stopDrive();
  // Confirmed mapping: B left normal, A right inverted. Forward only.
  digitalWrite(8,HIGH); digitalWrite(9,LOW);
  digitalWrite(6,LOW); digitalWrite(7,HIGH);
  pinMode(ECHO,INPUT);
  TCCR1A=0; TCCR1B=_BV(CS11); TIMSK1=0;
  Serial.begin(115200);
  bridge.begin(38400);
  Wire.begin();
  digitalWrite(A4,LOW); digitalWrite(A5,LOW);
  Wire.setWireTimeout(3000,true);
  windows.reset();
#if USE_GROUND
  ground=0;
  tof.setTimeout(10);
  groundStarted=tof.init();
  if (groundStarted) tof.startContinuous(60);
#endif
  Serial.print(F("Sonar stop (mm): ")); Serial.println(STOP_MM);
  Serial.println(F("RoverDrive standby. Terrain 0/1/2/3; 255 warming."));
  sampleAt=micros();
  wdt_enable(WDTO_500MS);
}

void loop() {
  static byte phase=0;
  wdt_reset();
  receiveReply();
  uint32_t now=micros();
  if ((int32_t)(now-sampleAt)>=0) {
    if (now-sampleAt>8000) {
      stopDrive(); requireZero=true; terrain=255; windows.reset();
      sampleAt=now; phase=0; clearCount=0; TIMSK1=0; echoState=0;
    }
    sampleAt+=10000;
    sampleImu();
    if (phase==0) startPing();
    if (phase==3) { if (echoState) finishPing(); report(); }
#if USE_GROUND
    if (phase==6) sampleGround();
#endif
    phase=(phase+1)%8;
  }
  if (echoState==3) finishPing();
  if (!sensorsReady() || millis()-lastReply>160) {
    stopDrive(); requireZero=true;
  }
}
