#include <Arduino.h>
#include <Wire.h>
#include <util/atomic.h>
#include "vibra_features.h"
#include "model.h"
#include "obstacle_model.h"
#include "hole_model.h"

constexpr uint8_t ECHO=2, TRIG=4, PWMA=5, PWMB=6;
constexpr uint8_t AIN1=7, AIN2=8, BIN1=9, BIN2=10, STBY=12, LED=LED_BUILTIN;
constexpr uint8_t MPU=0x68, SLOW=95, NORMAL=155;
constexpr uint8_t GROUND=0x29;
constexpr uint16_t STOP_MM=200, RESUME_MM=230;
constexpr uint16_t FALLBACK_SLOW_MM=350, FALLBACK_ROUGH_RAW=160;
constexpr uint16_t GROUND_STOP_MM=135, GROUND_RESUME_MM=100;  // Simulation values, not a physical calibration.
constexpr uint32_t SAMPLE_US=10000UL, TRIG_US=60000UL, ECHO_TIMEOUT_US=30000UL;

enum Status : uint8_t { IMU_FAULT, ECHO_FAULT, OBSTACLE, GROUND_FAULT, HOLE, DRIVE };
vr::Windows windows;
uint8_t terrain=vr::AUTRE, pwm=0, forcePwm=0;
bool rawLog=false, imuReady=false, rangeValid=false, blocked=true;
bool terrainModelOn=true, obstacleModelOn=true, terrainFromModel=false, obstacleSlow=false;
bool echoLog=false, groundLog=false;
uint16_t distanceHistory[5];
uint8_t rangeHead=0, rangeCount=0;
uint16_t rangeMm=0, inferUs=0, sampleToPwmUs=0;
uint32_t sampleAt=0, lastSample=0, reportAt=0, imuTryAt=0;
bool holeModelOn=true, groundStarted=false, groundValid=false;
bool groundBlocked=false, groundStopByModel=false;
uint16_t groundMm=0, groundHistory[3];
uint8_t groundHead=0, groundCount=0, groundClearCount=0;
uint32_t groundAt=0;

enum EchoState : uint8_t { IDLE, RISE, FALL, DONE };
volatile uint8_t echoState=IDLE;
volatile uint32_t echoRise=0, echoWidth=0;
bool pingSent=false;
uint32_t pingAt=0;

bool writeDeviceReg(uint8_t address, uint8_t reg, uint8_t value) {
  Wire.clearWireTimeoutFlag();
  Wire.beginTransmission(address);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission()==0 && !Wire.getWireTimeoutFlag();
}

bool readDeviceRegs(uint8_t address, uint8_t reg, uint8_t *data, uint8_t n) {
  Wire.clearWireTimeoutFlag();
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false)!=0 || Wire.requestFrom(address,n)!=n) return false;
  for (uint8_t i=0;i<n;i++) data[i]=(uint8_t)Wire.read();
  return !Wire.getWireTimeoutFlag();
}

bool startImu() {
  uint8_t id;
  // +/-2 g, DLPF=3 (1 kHz internal), sample divider 9 -> 100 Hz.
  return writeDeviceReg(MPU,0x6b,0x01) && readDeviceRegs(MPU,0x75,&id,1) && id==0x68 &&
         writeDeviceReg(MPU,0x1a,0x03) && writeDeviceReg(MPU,0x19,9) && writeDeviceReg(MPU,0x1c,0);
}

bool readImu(int16_t sample[3]) {
  uint8_t bytes[6];
  if (!readDeviceRegs(MPU,0x3b,bytes,6)) return false;
  for (uint8_t i=0;i<3;i++) sample[i]=(int16_t)(((uint16_t)bytes[2*i]<<8)|bytes[2*i+1]);
  return true;
}

void groundService(uint32_t now) {
  if ((int32_t)(now-groundAt)<0) return;
  groundAt=now+25000UL;
  // This register subset is for the logical Wokwi chip, not physical VL53L0X initialization.
  if (!groundStarted) {
    uint8_t id=0;
    groundStarted=readDeviceRegs(GROUND,0xc0,&id,1) && id==0xee &&
                  writeDeviceReg(GROUND,0x00,0x02);
  }
  uint8_t status=0, range[2];
  groundValid=groundStarted && readDeviceRegs(GROUND,0x13,&status,1) && (status&7) &&
              readDeviceRegs(GROUND,0x1e,range,2);
  if (groundValid) {
    groundMm=(uint16_t(range[0])<<8)|range[1];
    groundValid=groundMm>=30 && groundMm<=900;
  }
  if (!groundValid) {
    groundStarted=false;
    groundMm=groundHead=groundCount=groundClearCount=0;
    groundBlocked=true;
    groundStopByModel=false;
    groundAt=now+125000UL;
  } else {
    groundHistory[groundHead]=groundMm;
    groundHead=(groundHead+1)%3;
    if (groundCount<3) ++groundCount;
    const bool modelReady=holeModelOn && groundCount==3;
    const bool predicted=modelReady && hole::possible(groundMm,
                              (int16_t)groundMm-(int16_t)groundHistory[groundHead]);
    // Raw distance always overrides a false-negative or disabled model.
    if (groundMm>=GROUND_STOP_MM || predicted) {
      groundStopByModel=groundMm<GROUND_STOP_MM;
      groundBlocked=true;
      groundClearCount=0;
    } else if (groundMm<=GROUND_RESUME_MM) {
      if (groundClearCount<3) ++groundClearCount;
      if (groundClearCount==3) groundBlocked=groundStopByModel=false;
    } else {
      groundClearCount=0;
    }
  }
  if (groundLog && Serial.availableForWrite()>=29) {
    Serial.print(F("G,")); Serial.print(now);
    Serial.write(','); Serial.print(groundMm);
    Serial.write(','); Serial.println(groundValid ? 1 : 0);
  }
}

void onEcho() {
  const uint32_t t=micros();
  if (digitalRead(ECHO)) {
    if (echoState==RISE) { echoRise=t; echoState=FALL; }
  } else if (echoState==FALL) {
    echoWidth=t-echoRise;
    echoState=DONE;
  }
}

void updateObstacleHint() {
  obstacleSlow=obstacleModelOn && rangeValid && rangeCount==5 &&
    obstacle::shouldSlow(rangeMm,(int16_t)distanceHistory[rangeHead]-(int16_t)rangeMm);
}

void keepRange(uint32_t now) {
  if (!rangeValid) {
    rangeHead=rangeCount=0;
  } else {
    distanceHistory[rangeHead]=rangeMm;
    rangeHead=(rangeHead+1)%5;
    if (rangeCount<5) ++rangeCount;
  }
  updateObstacleHint();
  if (echoLog && Serial.availableForWrite()>=29) {
    Serial.print(F("D,")); Serial.print(now);
    Serial.write(','); Serial.print(rangeMm);
    Serial.write(','); Serial.println(rangeValid ? 1 : 0);
  }
}

void rangeService(uint32_t now) {
  uint32_t pulse=0;
  bool updated=false;
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
    if (echoState==DONE) {
      pulse=echoWidth;
      updated=true;
      echoState=IDLE;
    } else if (echoState!=IDLE && now-pingAt>=ECHO_TIMEOUT_US) {
      updated=true;
      echoState=IDLE;
    }
  }
  if (updated) {
    rangeValid=pulse>=95 && pulse<=24000UL;
    // Divide without rounding up at the stop boundary (20 cm = 1160 us).
    rangeMm=rangeValid ? (uint16_t)(pulse*10UL/58UL) : 0;
    // micros() on Uno has 4 us resolution. Give the 20 cm boundary one tick.
    if (!rangeValid || pulse<=STOP_MM*58UL/10UL+4UL) blocked=true;
    else if (rangeMm>=RESUME_MM) blocked=false;
    keepRange(now);
  }
  if (!pingSent || now-pingAt>=TRIG_US) {
    pingSent=true;
    pingAt=now;
    if (digitalRead(ECHO)) {
      rangeValid=false;
      rangeMm=0;
      blocked=true;
      keepRange(now);
    } else {
      ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { echoState=RISE; }
      digitalWrite(TRIG,HIGH);
      delayMicroseconds(12);
      digitalWrite(TRIG,LOW);
    }
  }
}

void setDrive(uint8_t next) {
  if (pwm==next) return;
  if (!next) digitalWrite(STBY,LOW);
  analogWrite(PWMA,next);
  analogWrite(PWMB,next);
  if (next) digitalWrite(STBY,HIGH);
  pwm=next;
}

void statusName(uint8_t s) {
  switch (s) {
    case IMU_FAULT: Serial.print(F("IMU")); break;
    case ECHO_FAULT: Serial.print(F("ECHO")); break;
    case OBSTACLE: Serial.print(F("OBSTACLE")); break;
    case GROUND_FAULT: Serial.print(F("SOL_PERDU")); break;
    case HOLE: Serial.print(F("TROU")); break;
    default: Serial.print(F("ROULE")); break;
  }
}

void terrainName(uint8_t c) {
  switch (c) {
    case vr::LISSE: Serial.print(F("LISSE")); break;
    case vr::RUGUEUX: Serial.print(F("RUGUEUX")); break;
    case vr::SOUPLE: Serial.print(F("SOUPLE")); break;
    default: Serial.print(F("AUTRE")); break;
  }
}

void printStatus(uint32_t now, uint8_t state, bool slowing) {
  // Keep room in the AVR's 64-byte serial ring. Never queue raw and status lines together.
  if (Serial.availableForWrite()<60) return;
  Serial.print(F("S,"));
  Serial.print(now);
  Serial.write(',');
  terrainName(terrain);
  Serial.write(','); Serial.print(pwm);
  Serial.write(','); Serial.print(rangeMm);
  Serial.write(','); Serial.print(inferUs);
  Serial.write(','); Serial.print(sampleToPwmUs);
  Serial.write(',');
  if (state==DRIVE && slowing) Serial.print(F("RALENTI"));
  else statusName(state);
  Serial.write(','); Serial.write(!imuReady ? '-' : terrainFromModel ? 'M' : 'C');
  Serial.write(','); Serial.write(!rangeValid ? '-' : !blocked && obstacleModelOn && rangeCount==5 ? 'M' : 'C');
  Serial.write(','); Serial.print(groundMm);
  Serial.write(','); Serial.write(!groundValid ? '-' :
                      groundBlocked ? (groundStopByModel ? 'M' : 'C') :
                      holeModelOn && groundCount==3 ? 'M' : 'C');
  Serial.println();
}

void printRaw(uint32_t now, const int16_t sample[3],uint8_t applied) {
  if (Serial.availableForWrite()<42) return;
  Serial.print(F("R,")); Serial.print(now);
  for (uint8_t i=0;i<3;i++) { Serial.write(','); Serial.print(sample[i]); }
  Serial.write(','); Serial.println(applied);
}

void serialCommands() {
  if (!Serial.available()) return;
  switch (Serial.read()) {
    case 'r': rawLog=!rawLog; echoLog=groundLog=false; break;
    case 'e': echoLog=!echoLog; rawLog=groundLog=false; break;
    case 'g': groundLog=!groundLog; rawLog=echoLog=false; break;
    case '1': forcePwm=SLOW; break;
    case '2': forcePwm=NORMAL; break;
    case 'a': forcePwm=0; break;
    case 't': terrainModelOn=!terrainModelOn; terrainFromModel=false; terrain=vr::AUTRE; break;
    case 'o': obstacleModelOn=!obstacleModelOn; updateObstacleHint(); break;
    case 'h': holeModelOn=!holeModelOn; break;
    case '0':
      terrainModelOn=obstacleModelOn=holeModelOn=terrainFromModel=false;
      obstacleSlow=false;
      terrain=vr::AUTRE;
      forcePwm=0;
      break;
    case 'm':
      terrainModelOn=obstacleModelOn=holeModelOn=true;
      updateObstacleHint();
      forcePwm=0;
      break;
  }
}

void setup() {
  const uint8_t outputs[]={TRIG,PWMA,PWMB,AIN1,AIN2,BIN1,BIN2,STBY,LED};
  for (uint8_t i=0;i<sizeof(outputs);i++) {
    pinMode(outputs[i],OUTPUT);
    digitalWrite(outputs[i],LOW);
  }
  digitalWrite(AIN1,HIGH);
  digitalWrite(BIN1,HIGH);
  pinMode(ECHO,INPUT);
  attachInterrupt(digitalPinToInterrupt(ECHO),onEcho,CHANGE);
  Serial.begin(115200);
  Serial.println(F("VibraRover | Arduino Uno | " VR_MODEL_VERSION));
  Serial.println(F("S,t_us,sol,pwm,avant_mm,infer_us,ech_to_pwm_us,etat,src_sol,src_obs,sol_mm,src_trou"));
  Serial.println(F("M=modele C=capteur | 0=secours m=modeles t=sol o=obstacle h=trou"));
  Wire.begin();
  Wire.setClock(400000UL);
  Wire.setWireTimeout(2400UL,true);
  imuReady=startImu();
  windows.reset();
  sampleAt=imuTryAt=groundAt=micros();
}

void loop() {
  serialCommands();
  uint32_t now=micros();
  rangeService(now);
  groundService(now);

  if (!imuReady && now-imuTryAt>=250000UL) {
    imuTryAt=now;
    imuReady=startImu();
    windows.reset();
    terrain=vr::AUTRE;
    terrainFromModel=false;
  }
  // Hazard handling is updated even between IMU samples and always overrides PWM.
  uint8_t state=!imuReady ? IMU_FAULT : !groundValid ? GROUND_FAULT : groundBlocked ? HOLE :
                !rangeValid ? ECHO_FAULT : blocked ? OBSTACLE : DRIVE;
  if (state!=DRIVE) {
    setDrive(0);
    windows.reset();
    terrain=vr::AUTRE;
    terrainFromModel=false;
  }
  bool completed=false;
  if ((int32_t)(now-sampleAt)>=0) {
    if (lastSample && now-lastSample>15000UL) {
      windows.reset();
      terrain=vr::AUTRE;
      terrainFromModel=false;
      sampleAt=now;
    }
    sampleAt+=SAMPLE_US;
    if ((int32_t)(now-sampleAt)>=0) sampleAt=now+SAMPLE_US;
    lastSample=now;
    if (imuReady) {
      int16_t sample[3];
      const uint8_t applied=pwm;
      if (!readImu(sample)) {
        imuReady=false;
        state=IMU_FAULT;
        imuTryAt=now;
        windows.reset();
        terrain=vr::AUTRE;
        terrainFromModel=false;
        setDrive(0);
      } else if (state==DRIVE) {
        uint16_t f[vr::INPUTS];
        if (applied && windows.push(sample,applied,f)) {
          terrainFromModel=terrainModelOn;
          if (terrainFromModel) {
            const uint32_t start=micros();
            terrain=vr::predict(f);
            inferUs=(uint16_t)(micros()-start);
          } else {
            // IMU fallback: coarse roughness flag, no claim to 4-class recognition.
            terrain=f[5]>=FALLBACK_ROUGH_RAW ? vr::RUGUEUX : vr::AUTRE;
            inferUs=0;
          }
          completed=true;
        }
        if (rawLog && applied) printRaw(now,sample,applied);
      }
    }
  }
  const bool obstacleCaution=(obstacleModelOn && rangeCount==5) ? obstacleSlow : rangeMm<=FALLBACK_SLOW_MM;
  if (state==DRIVE) {
    const uint8_t desired=forcePwm ? forcePwm : terrainFromModel && terrain==vr::LISSE ? NORMAL : SLOW;
    setDrive(obstacleCaution && desired>SLOW ? SLOW : desired);
  } else setDrive(0);
  digitalWrite(LED,state==DRIVE && terrain==vr::RUGUEUX);
  if (completed) sampleToPwmUs=(uint16_t)(micros()-now);
  if (completed || now-reportAt>=250000UL) {
    if ((!rawLog && !echoLog && !groundLog) || state!=DRIVE) printStatus(now,state,obstacleCaution);
    reportAt=now;
  }
}
