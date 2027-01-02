#include <iostream>
#include "../training/fusion_model.h"
#include "../../arduino/VibraRoverUno/hole_model.h"
#include "../../arduino/VibraRoverUno/obstacle_model.h"
int main() {
  char task;
  int a,b;
  while(std::cin>>task){
    if(task=='F'){
      uint16_t x[7];
      for(auto &v:x)std::cin>>v;
      std::cout<<(int)fusion::predict(x)<<'\n';
    }else{
      std::cin>>a>>b;
      std::cout<<(task=='H'?hole::possible(a,b):obstacle::shouldSlow(a,b))<<'\n';
    }
  }
}
