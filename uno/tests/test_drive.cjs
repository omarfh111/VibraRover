// node test_drive.cjs RoverDrive.ino.hex, avr8js 0.21.0
// Simulate the real D2/D4 UART at wire speed, MPU6500 and D11/D12 sonar.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const avr = require(process.env.VR_AVR8JS || 'avr8js');
const flash = new Uint8Array(32768);
for (const line of fs.readFileSync(process.argv[2], 'ascii').trim().split(/\r?\n/)) {
  if (line.slice(7,9) === '00') flash.set(Buffer.from(line.slice(9,-2),'hex'),parseInt(line.slice(3,7),16));
}
const cpu = new avr.CPU(new Uint16Array(flash.buffer),2048);
const b = new avr.AVRIOPort(cpu,avr.portBConfig);
new avr.AVRIOPort(cpu,avr.portCConfig);
const d = new avr.AVRIOPort(cpu,avr.portDConfig);
for (const cfg of [avr.timer0Config,avr.timer1Config,avr.timer2Config]) new avr.AVRTimer(cpu,cfg);
const usb = new avr.AVRUSART(cpu,avr.usart0Config,16000000);
const twi = new avr.AVRTWI(cpu,avr.twiConfig,16000000);
const later = (ticks,fn)=>cpu.addClockEvent(fn,Math.round(ticks));
const tof=process.argv.includes('--tof');
const sensors=process.argv.includes('--sensors');
const wifi=process.argv.includes('--wifi');
let reg, next, imu=true, front=600, command=0, drop=false, ground=75;
const regs = new Uint8Array(256);
const imuRegs = new Uint8Array(256);
let zHigh = sensors ? 0x40 : 0;
let yRaw = 0;
twi.eventHandler = {
  start:()=>twi.completeStart(), stop:()=>twi.completeStop(),
  connectToSlave(addr,write) {
    this.address=addr;
    if(write) next=true;
    later(300,()=>twi.completeConnect((imu && addr===0x68) || (tof && addr===0x29)));
  },
  writeByte(v) {
    if(next) { reg=v; next=false; }
    else if(this.address===0x29) regs[reg++]=v;
    else if(this.address===0x68) imuRegs[reg++]=v;
    later(300,()=>twi.completeWrite(true));
  },
  readByte() {
    const status={192:238, 131:1, 146:133, 19:7, 20:88, 30:ground>>8, 31:ground&255};
    const value=this.address===0x29 ? (status[reg] ?? regs[reg]) :
        (reg===0x75 ? 0x70 : reg===0x3f ? zHigh :
         reg===0x3d ? (yRaw>>8)&255 : reg===0x3e ? yRaw&255 : 0);
    reg++;
    later(300,()=>twi.completeRead(value));
  },
};
const pingTimes=[];
b.addListener((v,old)=>{
  if (sensors && !(v&8) && (old&8)) pingTimes.push(cpu.cycles/16000);
  if (!(v&8) && (old&8) && front) {
    later(2600,()=>{
      b.setPin(4,true);
      later(front*5.8*16,()=>b.setPin(4,false));
    });
  }
});
function crc(bytes) {
  let x=0;
  for(const n of bytes) {
    x^=n;
    for(let k=0;k<8;k++) x=((x<<1)^((x&128)?7:0))&255;
  }
  return x;
}
const bit=16000000/38400;
d.setPin(2,true);
let busy=false, frame=[], reports=0, last, commandType=1;
d.addListener((v,old)=>{
  if(busy || (v&16) || !(old&16)) return;
  busy=true;
  let data=0;
  for(let k=0;k<8;k++) later((1.5+k)*bit,()=>{
    if(d.pinState(4)===avr.PinState.High) data|=1<<k;
  });
  later(9.45*bit,()=>{
    busy=false;
    frame.push(data);
    if(frame.length<11) return;
    last=frame; frame=[]; reports++;
    assert.equal(last[0],165);
    assert.equal(crc(last.slice(0,10)),last[10]);
    if(drop) return;
    const reply=[90,last[1],wifi && command ? commandType : command,command];
    if(wifi) command=0;
    reply.push(crc(reply));
    let t=17000;
    for(const n of reply) {
      for(const level of [false,...Array.from({length:8},(_,i)=>!!(n&(1<<i))),true]) {
        later(t,()=>d.setPin(2,level));
        t+=bit;
      }
    }
  });
});
function run(ms,enabled) {
  const end=cpu.cycles+ms*16000;
  while(cpu.cycles<end) { avr.avrInstruction(cpu); cpu.tick(); }
  assert.equal(b.pinState(2)===avr.PinState.High,enabled,
               JSON.stringify({ms,front,command,imu,drop,reports,last,ground}));
}
if (wifi) {
  run(800,false);
  assert.equal(last[7],0xcc);
  assert.equal(imuRegs[0x1d],5);
  assert.ok(Math.abs(last[2]+256*(last[3]&15)-600)<12);
  function key(c, type=1) { command=c.charCodeAt(0); commandType=type; }
  // analogWrite(255) uses a digital HIGH rather than a timer compare value.
  function full(left,right) {
    assert.equal(d.pinState(5),left ? avr.PinState.High : avr.PinState.Low);
    assert.equal(d.pinState(3),right ? avr.PinState.High : avr.PinState.Low);
  }
  key('2'); run(100,false);
  key('4'); run(100,false);
  const token=last[3]>>4;
  assert.ok(token>=8);
  key('U',token); run(90,true);
  key('U',token); run(90,true);
  full(true,true);
  for(let i=0;i<6;i++){ key('T'); run(90,true); }
  assert.equal(last[7],0xc8);
  run(300,false);
  full(false,false);
  key('U',token); run(100,false);
  key('T'); run(110,false);
  key('B'); run(100,true);
  assert.equal(cpu.data[0x48],145);
  assert.equal(cpu.data[0xb4],145);
  key('E'); run(100,false);
  key('H'); run(190,true);
  full(false,true);
  front=22; run(140,false);
  key('K'); run(100,false);
  front=700; run(450,false);
  key('K'); run(190,true);
  full(true,false);
  drop=true; run(130,false);
  drop=false; run(160,false);
  key('1'); run(100,false);
  key('3'); run(100,false);
  key('U'); run(190,true);
  assert.equal(cpu.data[0x48],250);
  assert.equal(cpu.data[0xb4],250);
  key('E'); run(100,false);
  key('0'); run(100,false);
  key('U'); run(190,true);
  full(true,true);
  zHigh=30; run(160,false);
  full(false,false);
  console.log('Full duty forward, both turns, reverse limit, trim, reset and tilt stop PASS');
  console.log('Wireless UART, heartbeat expiry, stop, obstacle and disconnect PASS');
  process.exit(0);
}
if (sensors) {
  front=3000;
  const lines=[];
  usb.onLineTransmit=line=>lines.push(line.trim());
  function send(line) {
    for (const [i, c] of Array.from(line).entries())
      later(1000+i*16000,()=>usb.writeByte(c.charCodeAt(0)));
  }
  function wheels(left,right) {
    // Timer0B (D5) and Timer2B (D3) compare output enable bits.
    assert.equal(!!(cpu.data[0x44]&32),left > 0);
    assert.equal(!!(cpu.data[0xb0]&32),right > 0);
    if (left) assert.equal(cpu.data[0x48],left);   // OCR0B
    if (right) assert.equal(cpu.data[0xb4],right); // OCR2B
  }
  run(650,false);
  assert.ok(lines.some(s=>s.includes('READY F/J/L')),JSON.stringify(lines));
  front=500; run(450,false);
  const pulse=lines.filter(s=>s.startsWith('SONAR ')).at(-1).split(' ');
  assert.equal(pulse[3],'OK');
  assert.ok(Math.abs(Number(pulse[1])-500)<8 && Math.abs(Number(pulse[2])-2900)<45);
  front=0; run(330,false);
  assert.ok(lines.includes('SONAR 0 0 NO_RISE'));
  b.setPin(4,true); run(400,false);
  assert.ok(lines.includes('SONAR 0 0 HIGH'));
  send('U\n'); run(90,false);
  b.setPin(4,false); front=3000; run(400,false);
  send('1\n4\n'); run(220,false);
  assert.ok(lines.includes('PWM 155 165 195 0 0'));
  send('F\n'); run(220,true); wheels(155,165);
  assert.ok(lines.includes('PWM 155 165 195 155 165'));
  send('2\n'); run(20,false); wheels(0,0);
  send('L\n'); run(90,true); wheels(195,0);
  send('E\n'); run(20,false);
  send('2\n3\n'.repeat(15)); run(280,false);
  assert.ok(lines.includes('PWM 200 100 220 0 0'));
  send('0\n'); run(240,false);
  assert.equal(lines.filter(s=>s.startsWith('PWM ')).at(-1),'PWM 160 160 200 0 0');
  for (const [key,left,right] of [['B',145,145],['U',160,160],['H',0,160],['K',200,0]]) {
    send(key+'\n'); run(80,true);
    assert.equal(cpu.data[0x25]&3,key==='B' ? 2 : 1); // PB1:0 = D9,D8
    assert.equal(cpu.data[0x2b]&192,key==='B' ? 64 : 128); // PD7:6 = D7,D6
    for (let i=0;i<15;i++) { send('T\n'); run(80,true); wheels(left,right); }
    send('E\n'); run(10,false); wheels(0,0);
    send('T\n'); run(90,false);
  }
  send('U\n'); run(80,true);
  send('T\n'); run(230,true); run(30,false);
  send('T\n'); run(80,false);
  send('K\n'); run(80,true);
  front=0; send('T\n'); run(130,true);
  send('T\n'); run(160,true);
  assert.ok(lines.includes('Front mm=0 RUN L NO ECHO'));
  send('E\n'); run(230,false);
  assert.ok(lines.includes('Front mm=0 MANUAL NO ECHO'));
  send('F\n'); run(100,false);
  send('U\n'); run(100,true);
  front=22; send('T\n'); run(110,false);
  front=0; run(400,false);
  send('U\n'); run(100,false);
  front=700; run(400,false);
  send('T\n'); run(90,false); // Recovery requires a new key press.
  send('J\n'); run(130,true); wheels(0,160);
  run(300,false); wheels(0,0);
  send('l\r\n'); run(130,true); wheels(200,0);
  run(300,false); wheels(0,0);
  send('L\n'); run(130,true); wheels(200,0);
  send('E\n'); run(10,false);
  send('F\n'); run(180,true); wheels(160,160);
  send('F\n'); run(845,false);
  send('F\n'); run(90,true);
  front=22; run(120,false);
  send('F\n'); run(120,false);
  front=270; run(400,false);
  send('F\n'); run(120,false);
  front=310; run(400,false);
  send('F\n'); run(100,true);
  front=0; run(130,false);
  front=3000; run(400,false);
  send('J\n'); run(80,true);
  zHigh=0; run(110,false);
  zHigh=0x40; run(400,false);
  send('L\n'); run(80,true);
  imu=false; run(110,false);
  imu=true; run(460,false);
  send('C\n'); run(1200,false);
  assert.ok(lines.includes('GRADE U 0 0'));
  yRaw=-4200; zHigh=62; // forward is -Y on this simulated rover
  send('N\n'); run(1200,false);
  send('U\n'); run(100,false);
  assert.ok(lines.some(s=>s.startsWith('GRADE R ')));
  yRaw=0; zHigh=64; run(500,false);
  send('U\n'); run(100,true); wheels(160,160);
  send('E\n'); run(100,false);
  yRaw=-4200; zHigh=62; run(800,false); wheels(0,0);
  send('U\n'); run(100,true); wheels(190,190);
  yRaw=4200;
  for (let i=0;i<35;i++) { send('T\n'); run(90,true); }
  assert.ok(cpu.data[0x48]<145 && cpu.data[0x48]>=120);
  send('E\n'); run(100,false); wheels(0,0);
  send('K\n'); run(100,true); wheels(200,0);
  send('E\n'); run(100,false);
  send('X\n'); run(100,false);
  send('U\n'); run(100,true); wheels(160,160);
  send('E\n'); run(100,false);
  // Reproduce the long no-return pulses measured on the physical module.
  front=31000; // 179.8 ms high
  const begin=lines.length;
  pingTimes.length=0;
  send('U\n'); run(80,true);
  for(let i=0;i<9;i++) { send('T\n'); run(80,true); }
  const recovery=lines.slice(begin);
  assert.ok(recovery.includes('Front mm=0 RUN F NO ECHO'));
  assert.ok(!recovery.includes('SONAR 0 0 HIGH'));
  assert.ok(pingTimes.length>=4);
  for(let i=1;i<pingTimes.length;i++) assert.ok(pingTimes[i]-pingTimes[i-1]>=185);
  front=22;
  for(let i=0;i<4;i++) sendLaterHeartbeat(i);
  function sendLaterHeartbeat(i) {
    later(1000+i*80*16000,()=>usb.writeByte(84));
    later(17000+i*80*16000,()=>usb.writeByte(10));
  }
  run(330,false);
  front=700; run(450,false);
  send('U\n'); run(80,true);
  front=60000; // 348 ms: longer than the hard fault limit
  for(let i=0;i<4;i++) sendLaterHeartbeat(i);
  run(310,false); wheels(0,0);
  front=700; run(650,false);
  assert.ok(lines.at(-1).includes('READY'));
  console.log('Long pulse recovery, trigger spacing, obstacle, stuck high and restart interlock PASS');
  console.log('Flat, nose-up calibration, idle, uphill, downhill, turn and disable PASS');
  console.log('RoverSensors motion, timeout, stop, obstacle, echo, tilt and IMU checks PASS');
  process.exit(0);
}
run(730,false);
assert.ok(Math.abs(last[2]+256*last[3]-600)<12);
if (process.argv.includes('--long-echo')) {
  // A pulse spanning two more trigger slots must never be interpreted as
  // a shorter range when its falling edge finally arrives.
  front=0;
  run(160,false);
  b.setPin(4,true);
  // t=890 ms, next scheduled ping ~960 ms. Fall 15 ms after that slot.
  later(85000*16,()=>b.setPin(4,false));
  run(120,false);
  assert.equal(last[2]+256*last[3],0,'stale falling edge counted as a fresh range');
  front=600;
  run(400,false);
  assert.ok(Math.abs(last[2]+256*last[3]-600)<12);
  assert.ok(last[7]&8);
  console.log('Long echo and recovery PASS');
  process.exit(0);
}
assert.equal(last[6],0);
assert.equal(last[4]+256*last[5],tof ? 75 : 65535);
command=105; run(200,true);
assert.equal(b.pinState(0),avr.PinState.High);
assert.equal(b.pinState(1),avr.PinState.Low);
assert.equal(d.pinState(6),avr.PinState.Low);
assert.equal(d.pinState(7),avr.PinState.High);
if(tof) {
  ground=115; run(120,false); // below the 135 mm hard stop, tests hole model
  assert.ok(last[7]&4);
  ground=75; command=0; run(350,false);
  command=105; run(200,true);
}
front=32; run(130,true); // Above the cutoff, even though closer than the restart threshold.
front=22; run(130,false);
assert.ok(last[2]+256*last[3] > 0 && last[2]+256*last[3] <= 25);
front=270; command=0; run(350,false);
assert.equal(last[7]&8,0); // Three echoes below 300 mm cannot release the stop.
front=600; command=105; run(350,false); // nonzero commands alone cannot clear latch
command=0; run(100,false);
command=100; run(150,true);
drop=true; run(160,false);
drop=false; command=0; run(120,false);
command=110; run(160,true);
front=0; run(150,false);
front=600; command=0; run(400,false);
command=100; run(160,true);
imu=false; run(100,false);
console.log('RoverDrive emulator PASS');
