from pathlib import Path
import csv,sys,tempfile,subprocess,itertools
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"temps_reel"))
from fusion import FusionModel, FusionInput
model=FusionModel()
cases=[]
for file,prefix in [('hole','H'),('obstacle','O')]:
    rows=list(csv.reader((HERE.parents[1]/'modeles'/(file+'_golden.csv')).read_text().splitlines()))[1:]
    for a,b,c in rows: cases.append((prefix+' '+a+' '+b,int(c)))
    print(file,len(rows))
n=len(cases)
for bits,front,ground,approach,smooth in itertools.product(range(8),(180,200,215,230,299,300,301,350,600),(75,100,102,103,115,135),(0,1),(0,1)):
    kinds=frozenset(k for i,k in enumerate(('obstacle','hole','rim')) if bits&(1<<i))
    inp=FusionInput(kinds,front,ground,approach,smooth)
    label=('AVANCER','RALENTIR','VERIFIER').index(model.predict(inp))
    cases.append(('F '+' '.join(map(str,inp.vector())),label))
print('fusion',len(cases)-n)
with tempfile.TemporaryDirectory() as d:
    exe=Path(d)/'predict'
    subprocess.run(['g++','-std=c++11',str(HERE/'test_models.cpp'),'-o',str(exe)],check=True)
    results=subprocess.check_output([str(exe)],input='\n'.join(c[0] for c in cases),text=True)
    assert list(map(int,results.split()))==[c[1] for c in cases]
print('PASS',len(cases))
