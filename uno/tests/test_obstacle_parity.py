"""Compare the compiled model with all exported synthetic predictions."""
from pathlib import Path
import csv
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
models=root/"modeles"
arduino=root/"arduino/VibraRoverUno"
assert (models/"obstacle_model.h").read_bytes()==(arduino/"obstacle_model.h").read_bytes()
with (models/"obstacle_golden.csv").open() as f:
    rows=[list(map(int,row)) for row in list(csv.reader(f))[1:]]
cases=[(str(d),str(c),prediction) for d,c,prediction in rows]
with tempfile.TemporaryDirectory() as td:
    td=Path(td)
    run=td/"check"
    source=td/"check.cpp"
    source.write_text('''#include <iostream>
#include "obstacle_model.h"
int main() {
  int d,c;
  while (std::cin>>d>>c) std::cout<<obstacle::shouldSlow(d,c)<<'\\n';
}
''')
    subprocess.run(["g++","-Wall","-Wextra","-Werror","-std=c++11","-I",str(arduino),
                    str(source),"-o",str(run)],check=True)
    inputs="\n".join(d+" "+c for d,c,_ in cases)+"\n"
    result=subprocess.run([str(run)],input=inputs,text=True,capture_output=True,check=True)
assert [int(i) for i in result.stdout.splitlines()]==[p for _,_,p in cases]
print(f"{len(cases)}/{len(cases)} classifications HC-SR04 identiques en Python et C++.")
