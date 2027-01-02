// g++ -std=c++11 test_link.cpp -o test_link && ./test_link < physical.csv
#include "../wokwi-esp32/Telemetry.h"
#include <iostream>
#include <string>
#include <cassert>
using namespace Rover;
int main() {
  Reader in;
  Frame f={};
  auto send=[&](std::string line) {
    bool ok=false;
    for (unsigned char c : line+"\r\n") ok|=in.push(c,f);
    return ok;
  };
  assert(!send("S,t_us,sol,pwm,mm,infer_us,ech_to_pwm_us,etat"));
  assert(!send("R,98765,12,13,17000,95"));
  assert(!send(std::string(95,'1')+"S,1,LISSE,155,601,0,0,ROULE"));
  assert(!send("S,1,LISSE,155,0,0,0,ROULE"));
  assert(!send("S,1,LISSE,155,200,0,0,ROULE"));
  assert(!send("S,4294967296,LISSE,155,601,0,0,ROULE"));
  assert(!send("S,1,LISSE,155,601,0,0,OBSTACLE"));
  assert(!send("S,1,LISSE,155,601,0,0,ROULE,extra"));
  assert(send("S,4294967295,LISSE,155,600,36,544,ROULE"));
  char buf[256];
  Record r={f,UINT32_MAX-10,1,true};
  render(r,15,buf,sizeof(buf),false);assert(strstr(buf,"\"age_ms\":26,"));
  render(r,1000,buf,sizeof(buf),true);assert(!strcmp(buf,"{\"source\":\"DEMO\",\"live\":false}"));
  assert(!send("M,42,APPROCHE"));assert(in.companion&&in.modelTime==42&&in.hint==1);
  assert(!send("M,42,STABLE"));assert(in.companion&&in.hint==0);
  assert(!send("M,42,WILD"));assert(!in.companion);
  unsigned count=0;
  std::string s;
  while(std::getline(std::cin,s)) {
    if (s.compare(0,2,"S,")!=0 || !isdigit(s[2])) continue;
    assert(send(s));
    Record a={f,100,++count,true};
    render(a,109,buf,sizeof(buf),false);
    std::cout << buf << '\n';
  }
  assert(count>20);
}
