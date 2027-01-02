#include "wokwi-api.h"
#define W 212
#define H 100
// RGBA framebuffer, little endian target.
static uint32_t px[H][W];
static buffer_t screen;
static void box(int x,int y,int w,int h,uint32_t rgb) {
  const uint32_t c=0xff000000u | ((rgb&255)<<16) | (rgb&0xff00) | (rgb>>16);
  for(int j=y;j<y+h;j++)for(int i=x;i<x+w;i++)px[j][i]=c;
}
static void draw(void) { buffer_write(screen,0,px,sizeof px); }
// One logical UART input models the translator and the WROOM RX2 pin.
// This is a local status display only. The second sketch tests Wi-Fi.
#include <string.h>
static char line[80];
static unsigned pos;
static bool discard,ready;
static pin_t usb,hv;
static uint64_t last;
static int prev=-1;
static void light(int state){
  if(!ready || state==prev)return;
  prev=state;
  uint32_t color=state==1?0x40efae:state==2?0xff7359:0x819298;
  box(173,38,10,10,color);box(174,39,4,4,0xfaffff);
  box(9,73,44,4,color);draw();
}
static void check(void *ctx){
  (void)ctx;
  if(!pin_read(usb)||!pin_read(hv)||get_sim_nanos()-last>1000000000ULL)light(0);
}
static void receive(void *ctx,uint8_t b){
  (void)ctx;
  if(b=='\r')return;
  if(b!='\n'){
    if(pos<sizeof(line)-1 && b>=32 && b<127)line[pos++]=b;
    else discard=true;
    return;
  }
  line[pos]=0;
  if(!discard && pin_read(hv) && pin_read(usb) && line[0]=='S' && line[1]==',' && line[2]>='0' && line[2]<='9'){
    char *p=strrchr(line,',');
    if(p && (!strcmp(p,",ROULE")||!strcmp(p,",TROU")||!strcmp(p,",VERIF")||!strcmp(p,",OBSTACLE")||!strcmp(p,",IMU")||!strcmp(p,",ECHO"))){
      last=get_sim_nanos(); light(!strcmp(p,",ROULE")?1:2);
    }
  }
  pos=0;discard=false;
}
void chip_init(void){
  hv=pin_init("HV",INPUT); usb=pin_init("USB2",INPUT);pin_init("GND",INPUT);
  pin_t rx=pin_init("TX5",INPUT_PULLUP);
  uint32_t w,h;screen=framebuffer_init(&w,&h);
  if(w!=W||h!=H)return;
  // Two-channel level shifter, signal trace and ESP32 DevKitC.
  box(2,17,59,66,0x146c96);box(60,49,24,2,0x6be5be);
  for(int i=0;i<4;i++){
    int y=23+i*12;
    box(6,y,6,6,0xf7cc81);box(51,y,6,6,0xf7cc81);
    box(15,y,5,6,0xe6dfc8);box(41,y,5,6,0xe6dfc8);
    box(24,y,13,7,0x142c3c);
  }
  box(81,6,125,88,0x101921);
  for(int i=0;i<19;i++)for(int j=0;j<2;j++){
    box(86+6*i,10+76*j,4,4,0xe1bd79);box(87+6*i,11+76*j,2,2,0x273a44);
  }
  box(74,20,81,60,0x273543);
  for(int i=0;i<5;i++){
    box(78,24+i*10,17,2,0xd6b366);box(i%2?78:93,24+10*i,2,11,0xd6b366);
  }
  box(99,20,57,60,0x838f99);box(100,21,54,57,0xc9d5db);
  for(int i=0;i<6;i++)box(107,31+i*5,30-(i%3)*4,2,0x657384);
  box(105,64,23,8,0x778b96);
  box(165,56,18,17,0x2f3d49);box(190,37,22,27,0x96a4b0);
  box(195,40,16,21,0xcad4dd);
  for(int i=0;i<2;i++){box(188,19+i*48,12,12,0x889baa);box(190,21+i*48,8,8,0x24343f);}
  ready=true;light(0);
  const uart_config_t u={.rx=rx,.tx=NO_PIN,.baud_rate=115200,.rx_data=receive};
  uart_init(&u);
  const timer_config_t t={.callback=check};timer_start(timer_init(&t),100000,true);
}
