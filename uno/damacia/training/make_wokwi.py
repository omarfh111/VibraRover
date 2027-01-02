"""Create an Uno paste tab using the repository's integer decision thresholds."""
import json
import argparse
from pathlib import Path
root=Path(__file__).resolve().parents[1]
training=root/"training"

def export_fusion():
    m=json.loads((root.parents[1]/"temps_reel/fusion_vision.json").read_text(encoding="utf8"))
    assert m["features"]==["vision_obstacle","vision_ouverture","vision_rebord","avant_mm","sol_mm","approche_arbre","terrain_prudent"]
    assert {n["threshold"] for n in m["nodes"] if n.get("feature")==4}=={102.5}
    def expr(i):
        n=m["nodes"][i]
        if "action" in n:
            return {"AVANCER":"0","RALENTIR":"1","VERIFIER":"2"}[n["action"]]
        return f'(x[{n["feature"]}]<={int(n["threshold"])} ? {expr(n["left"])} : {expr(n["right"])})'
    return """// Export of fusion_vision.json. Inputs are integers so floor(cut) is exact.
// 0 = advance, 1 = slow, 2 = verify. Only for explicit simulation commands.
#ifndef DAMACIA_FUSION
#define DAMACIA_FUSION
#include <stdint.h>
namespace fusion {
inline uint8_t predict(const uint16_t *x) {
  return """+expr(0)+""";
}
}
#endif"""

def make(output):
    sketch=(training/"sketch.ino.in").read_text(encoding="utf8").replace('#define VR_WOKWI 0','#define VR_WOKWI 1')
    for name in ("vibra_features.h","model.h","obstacle_model.h","hole_model.h","fusion_model.h"):
        start=f'#include "{name}"'
        assert sketch.count(start)==1
        code=export_fusion() if name=="fusion_model.h" else (root.parent/"arduino/VibraRoverUno"/name).read_text(encoding="utf8").strip()
        sketch=sketch.replace(start,code)
    Path(output).write_text(sketch, encoding="utf8")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=root/"wokwi/sketch.ino")
    args=parser.parse_args()
    (training/"fusion_model.h").write_text(export_fusion()+"\n")
    make(args.out)
