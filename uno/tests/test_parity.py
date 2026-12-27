"""Replay Python's test vectors through the exact C++ used on Arduino Uno."""
from pathlib import Path
import csv
import subprocess
import sys
import tempfile
import numpy as np

root=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(root/"modeles"))
from train_uno import window_features

arduino=root/"arduino/VibraRoverUno"
demo=root/"modeles"
if len(sys.argv)>1:
    demo=Path(sys.argv[1]).resolve()

assert (demo/"model.h").read_bytes()==(arduino/"model.h").read_bytes(), "Installe d’abord le modèle exporté dans arduino/VibraRoverUno."

cases=list(csv.reader((demo/"golden_vectors.csv").open()))[1:]
raw=list(csv.reader((demo/"golden_raw.csv").open()))[1:]
ordered=list(dict.fromkeys(row[0] for row in raw))
expected=[]
for passage in ordered:
    source=np.array([list(map(int,row[1:])) for row in raw if row[0]==passage],dtype=np.int64)
    expected.extend(window_features(source).tolist())

runner=r'''
#include <iostream>
#include "vibra_features.h"
#include "model.h"
int main() {
  vr::Windows w;
  w.reset();
  char mode;
  while(std::cin >> mode) {
    uint16_t f[7];
    if (mode=='P') {
      for(auto &x:f) std::cin>>x;
      std::cout<<int(vr::predict(f))<<'\n';
    } else if (mode=='D') {
      w.reset();
    } else if (mode=='W') {
      int16_t xyz[3]; unsigned pwm;
      std::cin>>xyz[0]>>xyz[1]>>xyz[2]>>pwm;
      if (w.push(xyz,pwm,f)) {
        for(auto x:f) std::cout<<x<<' ';
        std::cout<<'\n';
      }
    }
  }
}
'''
data=["P "+" ".join(row[:7]) for row in cases]
for passage in ordered:
    data.append("D")
    data.extend("W "+" ".join(row[2:]) for row in raw if row[0]==passage)

with tempfile.TemporaryDirectory() as td:
    td=Path(td)
    (td/"runner.cpp").write_text(runner)
    subprocess.run(["g++","-std=c++11","-O2","-Wall","-Wextra","-Werror","-I",str(arduino),
                    str(td/"runner.cpp"),"-o",str(td/"runner")],check=True)
    output=subprocess.run([str(td/"runner")],input="\n".join(data),text=True,check=True,capture_output=True).stdout.splitlines()

assert [int(s) for s in output[:len(cases)]]==[int(row[7]) for row in cases],"Écart C++ / Python"
assert [list(map(int,s.split())) for s in output[len(cases):]]==expected,"Écart accumulateurs C++ / Python"
print(f"Parité 100 % : {len(cases)} prédictions INT8 et {len(expected)} fenêtres de caractéristiques.")
