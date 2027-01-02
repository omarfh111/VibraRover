#ifndef VR_FEATURES_H
#define VR_FEATURES_H
#include <stdint.h>
#include <string.h>

namespace vr {
enum : uint8_t { SAMPLES=50, STRIDE=25, INPUTS=7 };
enum Class : uint8_t { LISSE, RUGUEUX, SOUPLE, AUTRE };

// Two rolling accumulators. No raw sample history is kept.
struct Accumulator {
  int16_t low[3], high[3], previous[3];
  uint32_t variations[3];
  uint16_t pwmSum;
  uint8_t n;
  void push(const int16_t sample[3], uint8_t pwm) {
    if (n==0) {
      pwmSum=0;
      for (uint8_t i=0;i<3;i++) {
        low[i]=high[i]=previous[i]=sample[i];
        variations[i]=0;
      }
    } else {
      for (uint8_t i=0;i<3;i++) {
        const int16_t v=sample[i];
        if (v<low[i]) low[i]=v;
        if (v>high[i]) high[i]=v;
        const int32_t delta=(int32_t)v-previous[i];
        variations[i]+=(uint32_t)(delta<0 ? -delta : delta);
        previous[i]=v;
      }
    }
    pwmSum+=pwm;
    ++n;
  }
  void finish(uint16_t out[INPUTS]) const {
    for (uint8_t i=0;i<3;i++) {
      out[2*i]=(uint16_t)((int32_t)high[i]-low[i]);
      out[2*i+1]=(uint16_t)((variations[i]+(SAMPLES-1)/2)/(SAMPLES-1));
    }
    out[6]=(pwmSum+SAMPLES/2)/SAMPLES;
  }
};

struct Windows {
  Accumulator a[2];
  uint8_t prime;
  void reset() { a[0].n=a[1].n=0; prime=0; }
  bool push(const int16_t sample[3], uint8_t pwm, uint16_t out[INPUTS]) {
    a[0].push(sample,pwm);
    if (prime==STRIDE) a[1].push(sample,pwm);
    else ++prime;  // second window starts on sample 26
    if (a[0].n==SAMPLES) { a[0].finish(out); a[0].n=0; return true; }
    if (a[1].n==SAMPLES) { a[1].finish(out); a[1].n=0; return true; }
    return false;
  }
};
}
#endif
