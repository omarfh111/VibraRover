// Export of fusion_vision.json. Inputs are integers so floor(cut) is exact.
// 0 = advance, 1 = slow, 2 = verify. Only for explicit simulation commands.
#ifndef DAMACIA_FUSION
#define DAMACIA_FUSION
#include <stdint.h>
namespace fusion {
inline uint8_t predict(const uint16_t *x) {
  return (x[4]<=102 ? (x[3]<=300 ? (x[0]<=0 ? (x[2]<=0 ? (x[1]<=0 ? (x[6]<=0 ? (x[5]<=0 ? 0 : 1) : 1) : 1) : 1) : 2) : (x[0]<=0 ? (x[2]<=0 ? (x[1]<=0 ? (x[6]<=0 ? (x[5]<=0 ? 0 : 1) : 1) : 1) : 1) : 1)) : (x[1]<=0 ? (x[2]<=0 ? (x[0]<=0 ? (x[6]<=0 ? (x[5]<=0 ? 0 : 1) : 1) : (x[3]<=300 ? 2 : 1)) : 1) : 2));
}
}
#endif
