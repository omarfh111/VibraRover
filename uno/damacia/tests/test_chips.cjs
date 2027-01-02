// Test compiled .wasm using Wokwi API callbacks stubbed on the host.
// node tests/test_chips.cjs /path/to/wasm
const fs=require("fs"), path=require("path"), assert=require("assert/strict");
const root=path.resolve(__dirname,".."), wasm=process.argv[2];
const diagram=require(root+"/wokwi/diagram.json");
for(const part of diagram.parts.filter(p=>p.type.startsWith("chip-"))){
 const {pins}=require(root+"/wokwi/"+part.type.slice(5)+".chip.json");
 for(const name of pins.filter(Boolean))assert(diagram.connections.some(c=>c.slice(0,2).includes(part.id+":"+name)),name);
}
let time=1e6;
function chip(name){
 const cfg=require(root+"/wokwi/"+name+".chip.json");
 const mod=new WebAssembly.Module(fs.readFileSync(path.join(wasm,name+".chip.wasm")));
 const obj={pins:{},watches:{},levels:[],pic:null};
 let exp;
 const bytes=()=>Buffer.from(exp.memory.buffer), get=x=>bytes().readUInt32LE(x);
 function cb(p,offset){let arg=get(p),fn=exp.__indirect_function_table.get(get(p+offset));return (...args)=>fn(arg,...args)}
 const env={
  pinInit(p,mode){const n=bytes().toString('ascii',p,bytes().indexOf(0,p));
    assert(cfg.pins.includes(n),n);let idx=obj.levels.length;obj.pins[n]=idx;
    obj.levels.push(+(mode===17||mode===2));return idx},
  pinRead(i){return obj.levels[i]},pinWrite(i,v){obj.levels[i]=v},
  pinWatch(i,p){obj.watches[i]=cb(p,8);return 1},
  framebufferInit(w,h){bytes().writeUInt32LE(cfg.display.width,w);bytes().writeUInt32LE(cfg.display.height,h);return 1},
  bufferWrite(i,off,p,n){assert.equal(n,4*cfg.display.width*cfg.display.height);obj.pic=Buffer.from(bytes().subarray(p,p+n))},
  timerInit(p){obj.tick=cb(p,4);return 1},timerStart(){},getSimNanos(){return time},
  uartInit(p){assert.equal(get(p+12),115200);assert.equal(get(p+4),obj.pins.TX5);obj.rx=cb(p,16);return 1}
 };
 exp=new WebAssembly.Instance(mod,{env,wasi_snapshot_preview1:{random_get:()=>0}}).exports;
 exp._initialize();exp.chipInit();assert(obj.pic);
 obj.read=n=>obj.levels[obj.pins[n]];
 obj.set=(n,v)=>{const i=obj.pins[n];obj.levels[i]=v;obj.watches[i]?.(i,v)};
 return obj;
}
const p=chip("power"), r=chip("relay"), b=chip("bridge"), w=chip("wheel");
assert.equal(p.read("VM"),1);r.set("USB2",p.read("USB2"));r.set("HV",1);
const idle=r.pic;
const lines=fs.readFileSync(path.join(__dirname,'avr.csv'),'ascii').trim().split('\n');
for(const line of lines){
 for(const n of Buffer.from(line+"\r\n"))r.rx(n);
 const i=4*(212*40+180);
 assert.equal(r.pic.subarray(i,i+3).toString('hex'),line.endsWith('ROULE')?'40efae':'ff7359');
}
time+=1100000000;r.tick();assert.deepEqual(r.pic,idle);
for(const pin of ["AIN1","BIN1","PWMA","PWMB","STBY"])b.set(pin,1);
const stopped=w.pic;
function steps(){for(let t=0;t<36;t++){time+=5e6;w.tick()}}
for(const channel of ["A","B"]){assert.equal(b.read(channel+"O1"),1);assert.equal(b.read(channel+"O2"),0)}
w.set("M1",b.read("AO1"));steps();assert(!w.pic.equals(stopped));
b.set('STBY',0);
for(const pin of ["AO1","AO2","BO1","BO2"])assert.equal(b.read(pin),0);
w.set("M1",0);steps();
assert.equal(w.pic.subarray(51*142*4).equals(stopped.subarray(51*142*4)),true);
console.log("PASS power, motor driver, animated wheel, UART monitor on "+lines.length+" frames, UART timeout");
