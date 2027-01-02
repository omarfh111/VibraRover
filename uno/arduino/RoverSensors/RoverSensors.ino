// Uno R3, TB6612FNG, HC-SR04 and MPU6500/6050. No PC inference or ESP32 needed.
// Serial Monitor 115200, Newline. F = forward, J = left, L = right, E = stop.
#include <Wire.h>
#include <avr/wdt.h>
// Set to 1 for the authenticated ESP32 RoverBridge. USB remains the default.
#ifndef ROVER_WIFI
#define ROVER_WIFI 0
#endif
#if ROVER_WIFI
#include <SoftwareSerial.h>
#endif

const byte STBY = 10, PWM_LEFT = 5, PWM_RIGHT = 3;
const byte TRIG = 11, ECHO = 12, MPU = 0x68;
const uint16_t STOP_MM = 25, START_MM = 300, PING_MS = 80;
// Measured no-return pulses on this HC-SR04 last 174-178 ms. Never convert
// those pulses to distance or trigger another ping while they are active.
const uint16_t ECHO_LIMIT_MS = 210, QUIET_MS = 8;
const uint32_t RANGE_WINDOW_US = 26000UL;
const uint16_t FORWARD_MS = 1000, TURN_MS = 400;
const uint16_t HOLD_TIMEOUT_MS = 250;
bool keyboardHold = false;
// The wireless wheel controller runs at full duty unless trimmed down.
const byte DRIVE_PWM = ROVER_WIFI ? 255 : 160;
const byte TRIM_MAX = ROVER_WIFI ? 255 : 200;
const byte REVERSE_LIMIT = 145;  // No rear range sensor.
const byte RIGHT_TURN_BOOST = 40;  // Right arrow (L) drives only the left wheel.
byte leftBase = DRIVE_PWM, rightBase = DRIVE_PWM;
byte appliedLeft = 0, appliedRight = 0;

byte rightTurnPWM() {
  return min(ROVER_WIFI ? 255 : 220, leftBase + RIGHT_TURN_BOOST);
}

bool imuOnline = false, level = false;
uint16_t distanceMM = 0, rawMM = 0, echoUs = 0;
uint16_t previousRange = 0, olderRange = 0;
enum EchoResult : byte { NO_RISE, HIGH_TIMEOUT, BUSY_HIGH, TOO_FAR, TOO_NEAR, VALID };
EchoResult echoResult = NO_RISE;
byte good = 0, manualSamples = 0, pingState = 0;
bool nearLatch = false, stuckEcho = false;
bool draining = false, settling = false;
uint32_t lastTilt, fellAt;
uint32_t pingAt, triggerUs, riseUs, lastMeasurement, started, lastPrint;
char motion = 0;
uint32_t motionStart;
#if ROVER_WIFI
// Tokens 8..15 identify a single opportunity to start. Invalidate on a
// rejected/accepted start or stop so a lost reply cannot restart a wheel.
byte startToken = 8;
void retireStart() { startToken = 8 | ((startToken + 1) & 7); }
bool ramping = false;
#endif
// Stationary calibration: C on level ground, N with the nose lifted 10-20 degrees.
char capture = 0;
bool haveFlat = false, calibrated = false, returnFlat = false;
byte calCount = 0;
float baseX, baseY, baseGX, baseGY, forwardX, forwardY, pitchDeg;
int pwmDelta = 0;

void standby() {
  digitalWrite(STBY, LOW);
#if ROVER_WIFI
  ramping = false;
  if (motion || !level || nearLatch || stuckEcho) retireStart();
#endif
  appliedLeft = appliedRight = 0;
  pwmDelta = 0;
  analogWrite(PWM_LEFT, 0);
  analogWrite(PWM_RIGHT, 0);
  motion = 0;
  keyboardHold = false;
}

bool readMPU(byte reg, byte *out, byte count) {
  Wire.clearWireTimeoutFlag();
  Wire.beginTransmission(MPU);
  Wire.write(reg);
  if (Wire.endTransmission(false) || Wire.requestFrom(MPU, count) != count) return false;
  for (byte i = 0; i < count; ++i) out[i] = Wire.read();
  return !Wire.getWireTimeoutFlag();
}

bool writeMPU(byte reg, byte value) {
  Wire.beginTransmission(MPU);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

int32_t axisValue(const byte *p) {
  return int16_t((uint16_t(p[0]) << 8) | p[1]);
}

void setWheelPower(byte left, byte right) {
#if ROVER_WIFI
  // Reduce the mechanical impulse at launch, then reach full duty in 100 ms.
  if (ramping) {
    const uint32_t elapsed = millis() - motionStart;
    if (elapsed >= 100) ramping = false;
    else {
      const byte limit = 200 + elapsed * 55 / 100;
      left = min(left, limit);
      right = min(right, limit);
    }
  }
#endif
  if (left != appliedLeft) analogWrite(PWM_LEFT, left);
  if (right != appliedRight) analogWrite(PWM_RIGHT, right);
  appliedLeft = left;
  appliedRight = right;
}

void straightPower() {
  if (motion != 'F' && motion != 'B') return;
  const bool reverse = motion == 'B';
  const float grade = reverse ? -pitchDeg : pitchDeg;
  // Ignore +/-3 degrees. Limit assistance to +30, descent reduction to -40.
  int change = calibrated ? int(max(0.0f, fabs(grade) - 3.0f) * 3.0f) : 0;
  if (grade < 0) change = -change;
  const int ceiling = reverse ? REVERSE_LIMIT : (ROVER_WIFI ? 255 : 210);
  int left = min(ceiling, leftBase), right = min(ceiling, rightBase);
  pwmDelta = constrain(change, max(-40, 70 - min(left,right)), min(30, ceiling - max(left,right)));
  setWheelPower(left + pwmDelta, right + pwmDelta);
}

void applyMotion() {
  if (motion == 'F' || motion == 'B') straightPower();
  else setWheelPower(motion == 'L' ? rightTurnPWM() : 0, motion == 'J' ? rightBase : 0);
}

void updatePitch(int x, int y, int z, int gx, int gy) {
  byte &count = calCount;
  static long sx, sy, sgx, sgy;
  static uint32_t previous;
  const uint32_t now = millis();
  const float dt = min(120UL, now - previous) * 0.001f;
  previous = now;
  if (capture) {
    // Average one stationary second. Restart if the chassis moves.
    if (abs(long(gx)) > 1600 || abs(long(gy)) > 1600) { count = 0; return; }
    if (count && (abs(x - sx/count) > 700 || abs(y - sy/count) > 700)) count = 0;
    if (!count) sx = sy = sgx = sgy = 0;
    sx += x; sy += y; sgx += gx; sgy += gy;
    if (++count < 12) return;
    float ax = sx / 12.0f, ay = sy / 12.0f;
    count = 0;
    if (capture == 'C') {
      haveFlat = hypot(ax, ay) < 4000;
      baseX = ax; baseY = ay;
      baseGX = sgx / 12.0f; baseGY = sgy / 12.0f;
    } else {
      float dx = ax - baseX, dy = ay - baseY;
      float length = hypot(dx,dy);
      if (length >= 2000 && length <= 7200) {
        forwardX = dx / length; forwardY = dy / length;
        calibrated = returnFlat = true;
      }
    }
    capture = 0;
    return;
  }
  if (!calibrated) return;
  // Project onto the measured forward axis, including rotated or inverted mounts.
  float along = (x - baseX)*forwardX + (y - baseY)*forwardY;
  float accelPitch = atan2(along, abs(z)) * RAD_TO_DEG;
  if (returnFlat && hypot(x - baseX, y - baseY) < 900) {
    returnFlat = false;
    pitchDeg = 0;
    good = manualSamples = 0;
  }
  float rate = ((gx - baseGX)*forwardY - (gy - baseGY)*forwardX) / 131.0f;
  pitchDeg += (z < 0 ? -rate : rate) * dt;
  // Avoid interpreting acceleration from a standing start as an uphill slope.
  float weight = !motion ? 0.45f : (now-motionStart < 400 ? 0.0f : 0.08f);
  pitchDeg += weight * (accelPitch - pitchDeg);
  pitchDeg = constrain(pitchDeg, -35.0f, 35.0f);
  straightPower();
}

void sampleTilt() {
  level = false;
  if (!imuOnline) {
    byte id;
    imuOnline = readMPU(0x75, &id, 1) && (id == 0x70 || id == 0x68)
                && writeMPU(0x6B, 1) && writeMPU(0x1C, 0) && writeMPU(0x1B, 0)
                // MPU6500 ACCEL_CONFIG2. Filter wheel vibration before sampling.
                && (id != 0x70 || writeMPU(0x1D, ROVER_WIFI ? 5 : 4));
    return;  // Allow the accelerometer to wake before using its readings.
  }
  byte data[14];
  imuOnline = readMPU(0x3B, data, sizeof(data));
  if (!imuOnline) return;
  // Flat mount, Z vertical (either polarity), +/-2 g. Reject large tilt/shock.
  int32_t x = axisValue(data), y = axisValue(data+2), z = axisValue(data+4);
  level = abs(x) < 9000 && abs(y) < 9000 && abs(z) >= 12000 && abs(z) <= 22000;
  if (level) updatePitch(x,y,z,axisValue(data+8),axisValue(data+10));
  else pitchDeg = 0;
}

void measured(uint16_t mm, byte result, uint16_t width) {
  pingState = 0;
  echoResult = EchoResult(result);
  echoUs = width;
  rawMM = distanceMM = mm;
  // Median display only for consecutive clear returns. Never delay a stop,
  // report an old distance on a missed echo, or smooth across the start limit.
  if (mm >= START_MM) {
    if (olderRange) {
      distanceMM = constrain(mm, min(previousRange,olderRange), max(previousRange,olderRange));
    }
    olderRange = previousRange;
    previousRange = mm;
  } else previousRange = olderRange = 0;
  lastMeasurement = millis();
  if (mm && mm <= STOP_MM) nearLatch = true;
  if (!level || stuckEcho || (mm && mm <= STOP_MM)) {
    manualSamples = 0;
    good = 0;
    standby();
  } else if (!mm) {
    // A missing echo is unknown. Only supervised keyboard control may continue.
    good = 0;
    if (!keyboardHold || nearLatch) standby();
    if (manualSamples < 3) ++manualSamples;
  } else if (mm < START_MM) {
    manualSamples = 0;
    good = 0;
  } else {
    if (manualSamples < 3) ++manualSamples;
    if (good < 3) ++good;
    if (good >= 3) nearLatch = false;
  }
}

void sonar() {
  if (!pingState) {
    if (millis() - lastTilt >= PING_MS) {
      lastTilt = millis();
      sampleTilt();
      if (!level) { good = manualSamples = calCount = 0; pitchDeg = 0; standby(); }
    }
    if (draining) {
      if (millis() - pingAt >= ECHO_LIMIT_MS && !stuckEcho) {
        stuckEcho = true;
        measured(0, BUSY_HIGH, 0);
      }
      if (digitalRead(ECHO)) return;
      draining = false;
      settling = true;
      fellAt = millis();
    }
    if (settling && millis() - fellAt < QUIET_MS) return;
    settling = false;
    if (millis() - pingAt < PING_MS) return;
    pingAt = millis();
    // Do not time the tail of a previous echo as a new response.
    stuckEcho = digitalRead(ECHO);
    if (stuckEcho) { draining = true; measured(0, BUSY_HIGH, 0); return; }
    digitalWrite(TRIG, HIGH);
    delayMicroseconds(12);
    digitalWrite(TRIG, LOW);
    triggerUs = micros();
    pingState = 1;
    return;
  }
  uint32_t now = micros();
  if (now - triggerUs >= RANGE_WINDOW_US) {
    draining = digitalRead(ECHO);
    measured(0, pingState == 1 ? NO_RISE : HIGH_TIMEOUT, 0);
    return;
  }
  bool high = digitalRead(ECHO);
  if (pingState == 1 && high) {
    riseUs = now;
    pingState = 2;
  } else if (pingState == 2 && !high) {
    uint16_t width = now - riseUs;
    uint16_t mm = (width * 10UL + 29) / 58;
    if (mm > 4000) measured(0, TOO_FAR, width);
    else measured(mm ? mm : 1, mm < 20 ? TOO_NEAR : VALID, width);
  }
}

bool rangeFresh(bool manual) {
  // Only manual NO ECHO operation can span the module's long recovery.
  // A valid distance still expires at 140 ms. The hold watchdog is independent.
  const uint16_t maxAge = manual && echoResult == HIGH_TIMEOUT ? ECHO_LIMIT_MS + QUIET_MS + 10 : 140;
  return !stuckEcho && millis() - lastMeasurement < maxAge;
}

bool ready(bool manual) {
  return !capture && !returnFlat && level && !nearLatch && rangeFresh(manual) &&
         (manual ? manualSamples >= 3 : good >= 3);
}

bool holdKey(char key) {
  return key == 'U' || key == 'H' || key == 'K' || key == 'B';
}

void command(char key) {
  if (key == 'C' || key == 'N' || key == 'X') {
    if (motion || (key != 'X' && (capture || !level || (key == 'N' && !haveFlat)))) return;
    standby();
    if (key != 'N') haveFlat = false;
    calibrated = returnFlat = false;
    calCount = 0;
    pitchDeg = 0;
    capture = key == 'X' ? 0 : key;
    return;
  }
  // A heartbeat can extend a live keyboard command, never start or resume one.
  if (key == 'T') {
    if (keyboardHold && motion && millis() - started < HOLD_TIMEOUT_MS) started = millis();
    return;
  }
  // Volatile wheel trim. Adjustment commands never start or extend a move.
  if (key >= '0' && key <= '4') {
    if (motion) { standby(); return; }
    if (key == '0') leftBase = rightBase = DRIVE_PWM;
    if (key == '1' && leftBase > 100) leftBase -= 5;
    if (key == '2' && leftBase < TRIM_MAX) leftBase += 5;
    if (key == '3' && rightBase > 100) rightBase -= 5;
    if (key == '4' && rightBase < TRIM_MAX) rightBase += 5;
    return;
  }
  if (motion || !ready(holdKey(key))) return;
  keyboardHold = holdKey(key);
  if (key == 'U') key = 'F';
  if (key == 'H') key = 'J';
  if (key == 'K') key = 'L';
  const bool reverse = key == 'B';
  if (!reverse && key != 'F' && key != 'J' && key != 'L') { standby(); return; }
  motionStart = started = millis();
  motion = key;
  // Set both polarities while STBY is still low. Right motor is inverted.
  digitalWrite(8, !reverse); digitalWrite(9, reverse);
  digitalWrite(6, reverse); digitalWrite(7, !reverse);
#if ROVER_WIFI
  ramping = !reverse;
#endif
  applyMotion();
  digitalWrite(STBY, HIGH);
}

#if ROVER_WIFI
#include "KeyboardBridge.h"
#else
void serialInput() {
  // Only accept a single command on a line. Stop is immediate, even without LF.
  static char key = 0;
  static bool invalid = false;
  static uint32_t received;
  if (key && millis() - received > 250) { key = 0; invalid = true; }
  if (!Serial.available()) return;
  char c = Serial.read();
  if (c >= 'a' && c <= 'z') c -= 'a' - 'A';
  if (c == '\r' || c == '\n') {
    if (!invalid && key) command(key);
    key = 0;
    invalid = false;
  } else if (!key && !invalid && ((c >= '0' && c <= '4') || c == 'C' || c == 'N' || c == 'X')) {
    if (motion) { standby(); invalid = true; return; }
    key = c;
    received = millis();
  } else if (!key && !invalid && c == 'T') {
    command('T');
  } else if (!key && !invalid && (c == 'F' || c == 'J' || c == 'L' || holdKey(c))) {
    key = c;
    received = millis();
    invalid = motion || !ready(holdKey(c));
  } else {
    standby();
    invalid = true;
  }
}

void statusLine() {
  Serial.print(F("SONAR "));
  Serial.print(rawMM); Serial.print(' ');
  Serial.print(echoUs); Serial.print(' ');
  switch (echoResult) {
    case NO_RISE: Serial.println(F("NO_RISE")); break;
    case HIGH_TIMEOUT: Serial.println(F("TIMEOUT")); break;
    case BUSY_HIGH: Serial.println(F("HIGH")); break;
    case TOO_FAR: Serial.println(F("FAR")); break;
    case TOO_NEAR: Serial.println(F("NEAR")); break;
    case VALID: Serial.println(F("OK")); break;
  }
  Serial.print(F("GRADE "));
  if (capture) Serial.print(capture);
  else if (returnFlat) Serial.print('R');
  else Serial.print(calibrated ? 'A' : (haveFlat ? 'U' : 'X'));
  Serial.print(' '); Serial.print(int(round(pitchDeg*10)));
  Serial.print(' '); Serial.println(pwmDelta);
  Serial.print(F("PWM "));
  Serial.print(leftBase); Serial.print(' ');
  Serial.print(rightBase); Serial.print(' ');
  Serial.print(rightTurnPWM()); Serial.print(' ');
  Serial.print(appliedLeft); Serial.print(' ');
  Serial.println(appliedRight);
  Serial.print(F("Front mm="));
  Serial.print(distanceMM);
  Serial.print(' ');
  if (!imuOnline) Serial.println(F("STOP IMU"));
  else if (!level) Serial.println(F("STOP TILT / CHECK Z"));
  else if (capture || returnFlat) Serial.println(F("WAIT CALIBRATION"));
  else if (stuckEcho) Serial.println(F("STOP ECHO STUCK"));
  else if (nearLatch && !distanceMM) Serial.println(F("STOP CLOSE / NO ECHO"));
  else if (nearLatch && rawMM <= STOP_MM) Serial.println(F("STOP TOO CLOSE"));
  else if (nearLatch) Serial.println(F("WAIT CLEARANCE"));
  else if (motion) {
    Serial.print(F("RUN ")); Serial.print(motion);
    if (!distanceMM) Serial.print(F(" NO ECHO"));
    Serial.println();
  }
  else if (ready(false)) Serial.println(F("READY F/J/L"));
  else if (ready(true)) Serial.println(distanceMM ? F("MANUAL READY") : F("MANUAL NO ECHO"));
  else if (!distanceMM) Serial.println(F("WAIT NO ECHO"));
  else {
    Serial.print(F("WAIT 3 readings >= "));
    Serial.print(START_MM);
    Serial.println(F(" mm"));
  }
}

#endif

void setup() {
  digitalWrite(STBY, LOW);
  pinMode(STBY, OUTPUT);
  const byte outputs[] = {3, 5, 6, 7, 8, 9, TRIG};
  for (byte pin : outputs) pinMode(pin, OUTPUT);
  standby();
  digitalWrite(TRIG, LOW);
  pinMode(ECHO, INPUT);
  Serial.begin(115200);
  Serial.print(F("Sonar stop (mm): ")); Serial.println(STOP_MM);
  Wire.begin();
  digitalWrite(A4, LOW); digitalWrite(A5, LOW);
  Wire.setWireTimeout(3000, true);
#if ROVER_WIFI
  bridge.begin(38400);
  Serial.println(F("Sensors only. ESP32 keyboard link on D2/D4."));
#else
  Serial.println(F("Sensors only. Newline: F forward, J left, L right, E stop"));
#endif
  wdt_enable(WDTO_500MS);
}

void loop() {
  wdt_reset();
#if ROVER_WIFI
  // SoftwareSerial masks interrupts. Exchange bytes outside the echo window.
  bridgeService();
  if (!waitingReply) sonar();
#else
  sonar();
#endif
  const uint16_t timeout = keyboardHold ? HOLD_TIMEOUT_MS : (motion == 'F' ? FORWARD_MS : TURN_MS);
  if (motion && (!rangeFresh(keyboardHold) || millis() - started >= timeout)) standby();
#if ROVER_WIFI
  if (motion && ramping && !pingState && !waitingReply) applyMotion();
#endif
#if !ROVER_WIFI
  serialInput();
  if (!pingState && millis() - lastPrint >= 200) {
    lastPrint = millis();
    statusLine();
  }
#endif
}
