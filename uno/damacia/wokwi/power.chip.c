#include "wokwi-api.h"
#define W 188
#define H 94
// RGBA framebuffer, little endian target.
static uint32_t px[H][W];
static buffer_t screen;
static void box(int x,int y,int w,int h,uint32_t rgb) {
  const uint32_t c=0xff000000u | ((rgb&255)<<16) | (rgb&0xff00) | (rgb>>16);
  for(int j=y;j<y+h;j++)for(int i=x;i<x+w;i++)px[j][i]=c;
}
static void draw(void) { buffer_write(screen,0,px,sizeof px); }
// VM and USB2 are separate digital presence signals. No real supply simulation.
void chip_init(void) {
  pin_init("GND", INPUT);
  pin_init("VM",OUTPUT_HIGH);
  pin_init("USB2",OUTPUT_HIGH);
  uint32_t w,h; screen=framebuffer_init(&w,&h);
  if(w!=W || h!=H)return;
  box(1,2,91,90,0x141f28);
  for(int i=0;i<4;i++){
    int x=7+i*21, y=(i&1)?11:14;
    box(x,y,17,69,0x768598);box(x+1,y,15,69,0x203744);
    box(x+4,y,4,69,0x385468);
    int cap=(i&1)?y+55:y;
    box(x,cap,17,14,0xe1913d);box(x+3,cap,4,14,0xffc371);
    box(x+5,(i&1)?80:10,7,4,0xd4e3e6);
    box(x+5,cap+6,7,2,0x262626);box(x+8,cap+3,2,8,0x262626);
    box(x+6,44,5,2,0xd5e3eb);
  }
  box(101,4,86,87,0x627988);box(103,5,82,84,0xd3e0e5);
  box(107,10,74,26,0x203542);
  for(int i=0;i<2;i++){
    box(111+i*35,15,30,16,0x8fa2ae);box(113+i*35,17,26,12,0x101820);
    box(116+i*35,19,20,4,0x42a7c7);
  }
  for(int i=0;i<4;i++)box(126+10*i,62,5,5,0x098967);
  draw();
}
