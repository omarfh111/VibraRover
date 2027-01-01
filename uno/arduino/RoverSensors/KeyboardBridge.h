#pragma once
// RoverBridge transports an 11-byte report and returns one 5-byte reply.
// The high nibble of byte 7 distinguishes keyboard reports from RoverDrive.
SoftwareSerial bridge(2, 4);
byte sequenceNumber = 0;
byte linkCheck = 0;
bool waitingReply = false;
uint32_t reportAt = 0;

byte keyboardCRC(const byte *p, byte n) {
  byte crc = 0;
  while (n--) {
    crc ^= *p++;
    for (byte i=0; i<8; ++i) crc = (crc & 128) ? (crc << 1) ^ 7 : crc << 1;
  }
  return crc;
}

byte keyboardStatus() {
  if (!imuOnline) return 1;
  if (!level) return 2;
  if (capture || returnFlat) return 3;
  if (stuckEcho) return 4;
  if (nearLatch) return !distanceMM ? 5 : (rawMM <= STOP_MM ? 6 : 7);
  if (motion) return motion == 'F' ? 8 : motion == 'B' ? 9 : motion == 'J' ? 10 : 11;
  if (ready(false)) return 12;
  if (ready(true)) return distanceMM ? 13 : 14;
  return distanceMM ? 7 : 0;
}

void keyboardReport() {
  const byte seq = ++sequenceNumber;
  // The raw sonar result is already in the type-2 report.
  const uint16_t range = distanceMM | (uint16_t(startToken) << 12);
  byte msg[] = {0xA5, seq, lowByte(range), highByte(range), leftBase, rightBase,
                rightTurnPWM(), byte(0xC0 | keyboardStatus()), appliedLeft, appliedRight, 0};
  // Always include state and distance. Alternate PWM, slope and raw echo details.
  if (seq % 3 == 1) {
    const int pitch = round(pitchDeg * 10);
    msg[4] = capture ? capture : returnFlat ? 'R' : calibrated ? 'A' : haveFlat ? 'U' : 'X';
    msg[5] = lowByte(pitch); msg[6] = highByte(pitch);
    msg[8] = byte(pwmDelta); msg[9] = linkCheck;
  } else if (seq % 3 == 2) {
    msg[4] = lowByte(rawMM); msg[5] = highByte(rawMM);
    msg[6] = lowByte(echoUs); msg[8] = highByte(echoUs); msg[9] = echoResult;
  }
  msg[10] = keyboardCRC(msg,10);
  bridge.write(msg,sizeof(msg));
  reportAt = millis();
  waitingReply = true;
}

void bridgeService() {
  static byte rx[5], n = 0;
  while (bridge.available()) {
    byte b = bridge.read();
    if (!waitingReply || millis()-reportAt > 15 || (!n && b != 0x5A)) continue;
    rx[n++] = b;
    if (n < 5) continue;
    n = 0;
    if (rx[1] != sequenceNumber || rx[4] != keyboardCRC(rx,4)) continue;
    waitingReply = false;
    // 0/0 means no signed packet arrived. Never reuse a previous direction.
    // Only the explicit hold heartbeat can extend a move, for at most 250 ms.
    if (!rx[2] && !rx[3]) continue;
    const char key = rx[3];
    if (rx[2] >= 8 && rx[2] <= 15 && holdKey(key)) {
      if (rx[2] == startToken && !motion) {
        retireStart();
        command(key);
      }
    }
    else if (rx[2] == 1 && key == '?') ++linkCheck;
    else if (rx[2] != 1 || key == 'E') standby();
    else if (holdKey(key) || key == 'T' || key == 'C' || key == 'N' ||
             key == 'X' || (key >= '0' && key <= '4')) command(key);
    else standby();
  }
  if (waitingReply && millis()-reportAt > 15) {
    n = 0;
    waitingReply = false;
    standby();
  }
  if (!pingState && !waitingReply && millis()-reportAt >= 50) keyboardReport();
}
