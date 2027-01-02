/* Runs a compiled Uno .hex against modelled I2C accelerometer and ECHO input.
 * Usage: npm install avr8js@0.21.0; node test_avr_sim.cjs firmware.hex */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const avr = require(process.env.VR_AVR8JS || 'avr8js');
const hex = fs.readFileSync(process.argv[2], 'ascii');
const flash = new Uint8Array(32768);
for (const line of hex.trim().split(/\r?\n/)) {
  if (line.slice(7,9) !== '00') continue;
  flash.set(Buffer.from(line.slice(9,-2),'hex'), parseInt(line.slice(3,7),16));
}
const cpu = new avr.CPU(new Uint16Array(flash.buffer), 2048);
const portB = new avr.AVRIOPort(cpu,avr.portBConfig);
const portC = new avr.AVRIOPort(cpu,avr.portCConfig);
const portD = new avr.AVRIOPort(cpu,avr.portDConfig);
new avr.AVRTimer(cpu,avr.timer0Config);
new avr.AVRTimer(cpu,avr.timer1Config);
new avr.AVRTimer(cpu,avr.timer2Config);
const uart = new avr.AVRUSART(cpu,avr.usart0Config,16000000);
const twi = new avr.AVRTWI(cpu,avr.twiConfig,16000000);
let serial = '', output = [];
uart.onByteTransmit = n => {
  if(n===10) { output.push(serial.replace(/\r/g,'')); serial=''; }
  else serial+=String.fromCharCode(n);
};
const raw = fs.readFileSync(path.join(__dirname,'../../modeles/golden_raw.csv'),'utf8')
  .trim().split(/\r?\n/).slice(1).map(l=>l.split(','));
const dataset = Object.fromEntries(['LISSE','RUGUEUX','SOUPLE','AUTRE'].map(c=>
  [c,raw.filter(x=>x[0].includes('_'+c+'_')).map(x=>x.slice(2,5).map(Number))]));
let surface = 'LISSE', imu = true, distance = 600, addr, reg=0, accel=null;
let nextReg = true, regOffset=0, sampleIndex=0;
let withImuDelay=18*16;
twi.eventHandler = {
  start: () => twi.completeStart(),
  stop: () => twi.completeStop(),
  connectToSlave(address,write) {
    addr=address;
    if(write) nextReg=true;
    else {
      regOffset=0;
      if(reg===0x3b) {
        const d=dataset[surface];
        accel=d[sampleIndex++%d.length];
      }
    }
    cpu.addClockEvent(()=>twi.completeConnect(imu && addr===0x68),withImuDelay);
  },
  writeByte(value) {
    if(nextReg) { reg=value; nextReg=false; }
    cpu.addClockEvent(()=>twi.completeWrite(true),withImuDelay);
  },
  readByte() {
    let val=0;
    if(reg===0x75) val=0x68;
    if(reg===0x3b) {
      const v=accel[regOffset >> 1] & 0xffff;
      val=(regOffset&1)?v&255:v>>8;
    }
    regOffset++;
    cpu.addClockEvent(()=>twi.completeRead(val),withImuDelay);
  },
};
let rise=0, stops=[], triggers=0;
portD.addListener((v,old)=>{
  if ((v&16) && !(old&16)) rise=cpu.cycles;
  if (!(v&16) && (old&16) && cpu.cycles-rise>=10*16) {
    triggers++;
    if(distance!==null) {
      const cycles=Math.round(distance/10*58*16);
      cpu.addClockEvent(()=>{
        portD.setPin(2,true);
        cpu.addClockEvent(()=>portD.setPin(2,false),cycles);
      },160*16);
    }
  }
});
portB.addListener((v,old)=>{if (!(v&16) && (old&16)) stops.push(cpu.cycles)});
const drive=()=>portB.pinState(4)===avr.PinState.High;
let stackMin=0x8ff;
function run(ms) {
  const end=cpu.cycles+ms*16000;
  while(cpu.cycles<end) {
    avr.avrInstruction(cpu);
    cpu.tick();
    if(cpu.SP<stackMin) stackMin=cpu.SP;
  }
}
function state(){return output.filter(s=>/^S,\d/.test(s)).at(-1).split(',')}
function switchSurface(s) { surface=s; sampleIndex=0; }
run(875);
assert.ok(drive());
assert.deepEqual(state().slice(2,4),['LISSE','155']);
assert.ok(output.some(l=>l.includes('Arduino Uno')));
const transitions=[];
for(let i=0;i<2;i++) {
  const rt=cpu.cycles/16;
  switchSurface('RUGUEUX');
  run(800);
  let row=output.filter(s=>/^S,\d/.test(s)).map(s=>s.split(',')).find(r=>+r[1]>=rt && r[2]==='RUGUEUX' && r[3]==='95');
  assert.ok(row && +row[1]-rt<=800000, output.slice(-6).join('\n'));
  transitions.push(Math.round(+row[1]-rt+ +row[6]));
  assert.equal(portB.pinState(5),avr.PinState.High);
  switchSurface('LISSE');
  run(820);
  assert.deepEqual(state().slice(2,4),['LISSE','155']);
}
distance=600;
run(80);
let stopLatencies=[];
for(let i=0;i<10;i++) {
  const before=cpu.cycles;
  distance=200;
  run(95);
  assert.ok(!drive(),'Motor must stop at 20 cm');
  stopLatencies.push(Math.round((stops.at(-1)-before)/16));
  run(50);
  distance=600;
  run(105);
  assert.ok(drive());
}
distance=215;
run(300);
assert.ok(drive(),'21.5 cm is above the stop threshold before a stop');
distance=null;
run(300);
assert.ok(!drive());
assert.equal(state()[7],'ECHO');
distance=600;
run(300);
assert.ok(drive());
imu=false;
run(270);
assert.ok(!drive());
assert.equal(state()[7],'IMU');
imu=true;
run(480);
assert.ok(drive());
uart.writeByte('r'.charCodeAt(0));
run(15);
uart.writeByte('1'.charCodeAt(0));
run(360);
const logged = output.filter(s=>/^R,\d/.test(s)).map(s=>s.split(',').slice(1).map(Number));
assert.ok(logged.length>=32);
const rawTimes = logged.map(r=>r[0]);
assert.ok(rawTimes.slice(1).every((t,i)=>t-rawTimes[i]>=9500 && t-rawTimes[i]<=10500));
assert.ok(logged.slice(-10).every(l=>l[4]===95));
uart.writeByte('r'.charCodeAt(0));
run(15);
uart.writeByte('a'.charCodeAt(0));
run(320);
distance=200; run(310); assert.equal(state()[7],"OBSTACLE"); assert.ok(!drive());
distance=215; run(310); assert.ok(!drive());
distance=240; run(310); assert.ok(drive());
const demo=process.argv.includes('--wokwi');
function input(c,ms=320){uart.writeByte(c.charCodeAt(0));run(ms)}
function pwm(){return cpu.data[avr.timer0Config.OCRB]}
function model(){return output.filter(s=>/^M,/.test(s)).at(-1)}
distance=750; run(800); assert.equal(pwm(),155);
distance=500; run(135); assert.equal(pwm(),95,'Early approach via five readings');
run(480);assert.equal(pwm(),155);
distance=300; run(400);assert.equal(pwm(),95);assert.match(model(),/APPROCHE/);
input('2');assert.equal(pwm(),95);
input('a');distance=600;run(780);assert.equal(pwm(),155);
input('h');
if (demo) {
  assert.equal(state()[7],'TROU');assert.ok(!drive());assert.match(model(),/SIM_SOL=115/);
  input('g',820);assert.ok(drive());assert.equal(pwm(),155);
  input('c');input('v');assert.equal(pwm(),95);assert.match(model(),/SIM_FUS=RALENTIR/);
  distance=280;run(410);assert.equal(state()[7],'VERIF');assert.ok(!drive());
  distance=190;run(390);assert.equal(state()[7],'OBSTACLE');assert.ok(!drive());
  input('c');assert.ok(!drive());
  distance=600;run(850);assert.equal(pwm(),155);
  input('j');assert.equal(state()[7],'VERIF');assert.ok(!drive());
  input('g',800);assert.ok(drive());assert.equal(pwm(),95);
  input('k');assert.equal(pwm(),95);input('n');assert.equal(pwm(),155);
  input('c');assert.equal(pwm(),155);
} else {
  assert.equal(pwm(),155);input('j');assert.equal(pwm(),155);assert.doesNotMatch(model(),/SIM/);
}
if(process.argv[3]) fs.writeFileSync(process.argv[3]+'.uart',output.join('\n')+'\n');
if(process.argv[3]) fs.writeFileSync(process.argv[3],output.filter(s=>/^S,\d/.test(s)).join("\n")+"\n");
const rows=output.filter(s=>/^S,\d/.test(s)).map(s=>s.split(','));
const infer=rows.map(r=>+r[5]).filter(Boolean).sort((a,b)=>a-b);
assert.ok(infer.length>8);
const p95 = infer[Math.ceil(infer.length*.95)-1];
assert.ok(p95>0 && p95<=5000);
assert.ok(stopLatencies.every(x=>x>=0 && x<=80000));
const summary={
  simulated_AVR8js:true, wokwi_input_tests:demo, approach_750_to_500_mm:true,
  timings_not_hardware_measurements:true,
  simulated_20cm_stops:stopLatencies.length,
  max_simulated_echo_change_to_standby_us:Math.max(...stopLatencies),
  synthetic_demo_transition_to_pwm_us:transitions,
  simulated_inference_p95_us:p95,
  sampled_stack_max_bytes:0x8ff-stackMin,
  raw_log_samples_at_100hz:logged.length,
  range_measurements_triggered:triggers
};
console.log(JSON.stringify(summary,null,2));
