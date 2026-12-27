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
const raw = fs.readFileSync(path.join(__dirname,'../modeles/golden_raw.csv'),'utf8')
  .trim().split(/\r?\n/).slice(1).map(l=>l.split(','));
const dataset = Object.fromEntries(['LISSE','RUGUEUX','SOUPLE','AUTRE'].map(c=>
  [c,raw.filter(x=>x[0].includes('_'+c+'_')).map(x=>x.slice(2,5).map(Number))]));
let surface = 'LISSE', imu = true, distance = 600, addr, reg=0, accel=null;
let groundDistance=75, groundSensorPresent=true, groundMeasurementValid=true, groundRunning=false, groundSnapshot=0;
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
      if(addr===0x68 && reg===0x3b) {
        const d=dataset[surface];
        accel=d[sampleIndex++%d.length];
      }
    }
    cpu.addClockEvent(()=>twi.completeConnect((addr===0x68 && imu) || (addr===0x29 && groundSensorPresent)),withImuDelay);
  },
  writeByte(value) {
    if(nextReg) { reg=value; nextReg=false; }
    else if(addr===0x29 && reg===0x00) groundRunning=value!==0;
    cpu.addClockEvent(()=>twi.completeWrite(true),withImuDelay);
  },
  readByte() {
    let val=0;
    if(addr===0x68 && reg===0x75) val=0x68;
    if(addr===0x29 && reg===0xc0) val=0xee;
    if(addr===0x29 && reg===0x13) val=groundRunning && groundMeasurementValid ? 7 : 0;
    if(addr===0x29 && reg===0x1e) {
      if(!regOffset) groundSnapshot=groundDistance;
      val=regOffset ? groundSnapshot & 255 : groundSnapshot >> 8;
    }
    if(addr===0x68 && reg===0x3b) {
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
function command(s,ms=300) { uart.writeByte(s.charCodeAt(0)); run(ms); }
function duty() { return cpu.data[avr.timer0Config.OCRB]; }
assert.deepEqual(state().slice(8,10),['M','M']);
assert.equal(duty(),155);

// While already driving on LISSE, the second model may slow without stopping.
distance=300;
run(360);
assert.deepEqual(state().slice(2,4),['LISSE','95']);
assert.equal(state()[7],'RALENTI');
assert.deepEqual(state().slice(8,10),['M','M']);
assert.ok(drive());
distance=750;
run(440);
assert.equal(duty(),155);

// A rapid approach is caught by history before the distance-only 35 cm rule.
distance=500;
run(110);
assert.equal(duty(),95);
distance=750;
run(440);
assert.equal(duty(),155);

command('o');
assert.deepEqual(state().slice(8,10),['M','C']);
distance=500;
run(130);
assert.equal(duty(),155); // >35 cm; no anticipatory inference in fallback
distance=300;
run(380);
assert.equal(duty(),95);
assert.equal(state()[7],'RALENTI');
distance=200;
run(380);
assert.equal(state()[7],'OBSTACLE');
assert.ok(!drive());

command('0');
assert.deepEqual(state().slice(8,10),['C','C']);
assert.ok(!drive());
distance=750;
run(850);
assert.equal(duty(),95);
assert.deepEqual(state().slice(8,10),['C','C']);
switchSurface('RUGUEUX');
run(1020);
assert.equal(state()[2],'RUGUEUX');
assert.equal(portB.pinState(5),avr.PinState.High);
assert.equal(duty(),95);
distance=null;
run(320);
assert.equal(state()[7],'ECHO');
assert.ok(!drive());
distance=750;
run(700);
assert.ok(drive());
imu=false;
run(350);
assert.equal(state()[7],'IMU');
assert.ok(!drive());
imu=true;
switchSurface('LISSE');
command('m',1200);
assert.deepEqual(state().slice(8,10),['M','M']);
assert.equal(duty(),155);
distance=200;
run(320);
assert.ok(!drive());
assert.equal(state()[7],'OBSTACLE');
assert.equal(state()[9],'C');

// Model-only early stop (115 mm is below the 135 mm raw safety threshold).
distance=750; groundDistance=75; command('m',1000);
assert.equal(state()[10],'75');
assert.equal(state()[11],'M');
assert.ok(drive());
const modelHoleStart=cpu.cycles;
groundDistance=115;
run(300);
assert.equal(state()[7],'TROU');
assert.equal(state()[11],'M');
assert.ok(!drive());
const modelHoleDelay=Math.round((stops.at(-1)-modelHoleStart)/16);
assert.ok(modelHoleDelay>0 && modelHoleDelay<=30000);
groundDistance=75;
run(700);
assert.ok(drive());
command('h');
groundDistance=115;
run(350);
assert.ok(drive());
assert.equal(state()[11],'C');

const directHoleStart=cpu.cycles;
groundDistance=250;
run(310);
assert.ok(!drive());
assert.equal(state()[7],'TROU');
assert.equal(state()[11],'C');
const directHoleDelay=Math.round((stops.at(-1)-directHoleStart)/16);
assert.ok(directHoleDelay>0 && directHoleDelay<=30000);
groundDistance=110;
run(300);
assert.ok(!drive(),'Do not restart with the ground still outside the safe return band');
groundDistance=75;
run(790);
assert.ok(drive());
groundMeasurementValid=false;
run(380);
assert.equal(state()[7],'SOL_PERDU');
assert.ok(!drive());
groundMeasurementValid=true;
run(750);
assert.ok(drive());
groundSensorPresent=false;
run(370);
assert.equal(state()[7],'SOL_PERDU');
assert.ok(!drive());
groundSensorPresent=true;
command('m',900);
assert.ok(drive());
// Explicit all-model disable and hole+obstacle priority.
command('0');
groundDistance=250; distance=180;
run(340);
assert.equal(state()[7],'TROU');
assert.equal(state()[11],'C');
assert.ok(!drive());
groundDistance=75;
run(380);
assert.equal(state()[7],'OBSTACLE');
assert.ok(!drive());

const rows=output.filter(s=>/^S,\d/.test(s)).map(s=>s.split(','));
const infer=rows.map(r=>+r[5]).filter(Boolean).sort((a,b)=>a-b);
assert.ok(infer.length>8);
const p95 = infer[Math.ceil(infer.length*.95)-1];
assert.ok(p95>0 && p95<=5000);
assert.ok(stopLatencies.every(x=>x>=0 && x<=80000));
const summary={
  simulated_AVR8js:true,
  timings_not_hardware_measurements:true,
  simulated_20cm_stops:stopLatencies.length,
  three_models_and_sensor_fallback_verified:true,
  hole_model_triggered_at_115mm_in_synthetic_demo:true,
  hole_sensor_only_triggered_at_250mm:true,
  hole_sensor_loss_stops:true,
  synthetic_hole_model_stop_delay_us:modelHoleDelay,
  synthetic_hole_raw_stop_delay_us:directHoleDelay,
  relative_approach_detected_by_model_at_50_cm:true,
  max_simulated_echo_change_to_standby_us:Math.max(...stopLatencies),
  synthetic_demo_transition_to_pwm_us:transitions,
  simulated_inference_p95_us:p95,
  sampled_stack_max_bytes:0x8ff-stackMin,
  raw_log_samples_at_100hz:logged.length,
  range_measurements_triggered:triggers
};
console.log(JSON.stringify(summary,null,2));
