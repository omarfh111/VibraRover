// Arduino Uno R3 (ATmega328P), VibraRover full wiring diagram.
// Disconnect motor power before uploading. USB Serial Monitor: 9600 baud.
// Starts passive. Send R for one I2C register readout, with no configuration writes.
#include <Wire.h>
#include <util/atomic.h>

#if !defined(ARDUINO_AVR_UNO)
#error Select Arduino Uno R3 in Tools > Board
#endif

volatile uint32_t uartEdges = 0;
volatile uint32_t echoEdges = 0;

void onEspChange() { ++uartEdges; }
ISR(PCINT0_vect) { ++echoEdges; }  // D12 = PB4 = PCINT4

bool readRegisters(byte address, byte reg, byte *data, byte count) {
  Wire.beginTransmission(address);
  Wire.write(reg);  // Select the start register only. No data bytes written.
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(address, count) != count) return false;
  for (byte i = 0; i < count; ++i) data[i] = Wire.read();
  return true;
}

void checkMpu() {
  // Requires external I2C pull-ups at the module's supported logic voltage.
  if (!digitalRead(A4) || !digitalRead(A5)) {
    Serial.println(F("I2C line LOW. Read skipped. Check SDA, SCL and power."));
    return;
  }
  Wire.begin();
  digitalWrite(A4, LOW);  // Disable AVR internal pull-ups
  digitalWrite(A5, LOW);
  Wire.setWireTimeout(25000UL, false);
  for (byte address = 0x68; address <= 0x69; ++address) {
    byte id, power, raw[14];
    Serial.print(F("I2C 0x"));
    Serial.print(address, HEX);
    if (!readRegisters(address, 0x75, &id, 1)) {
      Serial.println(F("  No ID read"));
      continue;
    }
    Serial.print(F("  WHO_AM_I=0x"));
    Serial.print(id, HEX);
    if (id != 0x68) {
      Serial.println(F("  Unexpected ID"));
      continue;
    }
    Serial.println(F("  MPU6050 ID matches"));
    if (!readRegisters(address, 0x6B, &power, 1)) {
      Serial.println(F("Power status unavailable"));
    } else if (power & 0x40) {
      Serial.println(F("Asleep. Left asleep."));
    } else if (readRegisters(address, 0x3B, raw, sizeof(raw))) {
      Serial.print(F("Raw AX AY AZ GX GY GZ:"));
      for (byte i = 0; i < sizeof(raw); i += 2) {
        if (i == 6) continue;  // Temperature
        Serial.print(' ');
        Serial.print((int16_t)(((uint16_t)raw[i] << 8) | raw[i + 1]));
      }
      Serial.println();
    } else {
      Serial.println(F("Motion data unavailable"));
    }
  }
  if (Wire.getWireTimeoutFlag()) Serial.println(F("I2C timeout"));
  Wire.end();
}

void setup() {
  // D2 RX, D4 TX, D11 TRIG, D12 ECHO. All motor inputs remain undriven.
  for (byte pin = 2; pin <= 12; ++pin) pinMode(pin, INPUT);
  Serial.begin(9600);
  attachInterrupt(digitalPinToInterrupt(2), onEspChange, CHANGE);
  PCMSK0 = _BV(PCINT4);
  PCIFR = _BV(PCIF0);
  PCICR |= _BV(PCIE0);
  Serial.println(F("Uno passive monitor. No motor commands, PING or TRIG."));
  Serial.println(F("Send R for one MPU6050 register check on A4/A5."));
  Serial.println(F("Edges indicate activity only. Zero can mean idle."));
}

void loop() {
  if (Serial.available()) {
    int c = Serial.read();
    if (c == 'R' || c == 'r') checkMpu();
  }
  static unsigned long last = 0;
  if (millis() - last < 2000UL) return;
  last = millis();
  uint32_t rx, echo;
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) {
    rx = uartEdges;
    echo = echoEdges;
    uartEdges = echoEdges = 0;
  }
  Serial.print(F("ESP RX D2 edges="));
  Serial.print(rx);
  Serial.print(F(" | ECHO D12 edges="));
  Serial.print(echo);
  Serial.print(F(" | STBY D10="));
  Serial.print(digitalRead(10) ? F("HIGH (check motor power!)") : F("LOW"));
  Serial.print(F(" | SDA A4="));
  Serial.print(digitalRead(A4));
  Serial.print(F(" SCL A5="));
  Serial.println(digitalRead(A5));
}
