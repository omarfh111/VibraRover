"""Train the Uno's terrain trees and export the selected int8 tree and replay data."""
import argparse
import csv
import hashlib
import io
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import sklearn
from sklearn.metrics import confusion_matrix, f1_score, recall_score
from sklearn.tree import DecisionTreeClassifier

CLASSES = ("LISSE", "RUGUEUX", "SOUPLE", "AUTRE")
FEATURES = ("amp_x", "var_x", "amp_y", "var_y", "amp_z", "var_z", "pwm")
COUNTS = {"train":16, "val":6, "test":8}
SEED = 42


def synthetic_passes():
    """Smoke-test signals from seeded generators; not a surrogate for real data."""
    rng = np.random.default_rng(SEED)
    for si, (split, count) in enumerate(COUNTS.items()):
        for c, cls in enumerate(CLASSES):
            for n in range(count):
                pwm = (95,155)[n%2]
                t = np.arange(175)/100
                phase = rng.uniform(0, 2*np.pi, (1,3))
                motor = np.array([38,52,72])*(1+.45*(pwm==155))
                wave = np.sin(t[:,None]*2*np.pi*(13 if pwm==95 else 23)+phase)*motor
                noise = rng.normal(0,(13,33,19,35)[c],(len(t),3))
                if c == 0:
                    surface = np.sin(t[:,None]*2*np.pi*4+phase)*[22,25,28]
                elif c == 1:
                    surface = rng.normal(0,[105,128,240],(len(t),3))
                    surface[rng.integers(10,160,12),2] += rng.integers(200,1200,12)
                elif c == 2:
                    surface = np.sin(t[:,None]*2*np.pi*rng.uniform(2,6)+phase)*[85,145,305]
                else:
                    surface = np.sin(t[:,None]*2*np.pi*8+phase)*[360,115,195]
                    surface[49:92,0] += rng.uniform(280,470)
                axes = (wave+surface+noise)*rng.uniform(.83,1.19)+[0,0,16384+rng.uniform(-160,160)]
                raw=np.c_[np.arange(len(t))*10000,np.rint(axes).astype(int),np.full(len(t),pwm)]
                yield {
                    "pass_id":f"demo_{split}_{cls}_{n:02}", "classe":cls, "split":split,
                    "sample_id":f"demo_{split}_{c}_{n//2}", "session_id":f"demo_session_{si}",
                    "pwm_level":"lent" if pwm==95 else "normal",
                    "direction":"aller" if n%4<2 else "retour",
                },raw


def read_raw(path):
    text=path.read_text(encoding="utf-8-sig")
    raw=[]
    for i,line in enumerate(text.splitlines(),1):
        if line.startswith("R,"):
            line=line[2:]
        elif line.startswith("S,") or line.startswith("VibraRover") or line.startswith("t_us,") or not line.strip():
            continue
        try:
            row=tuple(int(v) for v in next(csv.reader([line])))
        except (ValueError, StopIteration) as exc:
            raise ValueError(f"{path.name}:{i}: ligne non reconnue, conserver les lignes R ou le CSV t_us,ax,ay,az,pwm") from exc
        if len(row)!=5 or not (0<=row[0]<2**32 and all(-32768<=v<=32767 for v in row[1:4]) and 0<=row[4]<=255):
            raise ValueError(f"{path.name}:{i}: 5 entiers hors format ou valeurs hors plage")
        raw.append(row)
    return np.asarray(raw,dtype=np.int64).reshape((-1,5))


def real_passes(manifest):
    rows=list(csv.DictReader(io.StringIO(manifest.read_text(encoding="utf-8-sig"))))
    required=("pass_id","classe","split","sample_id","session_id","pwm_level","direction","csv")
    if not rows or any(not set(required).issubset(r) or any(not r[k] or not r[k].strip() for k in required) for r in rows):
        raise ValueError("Manifeste incomplet. Voir protocol/manifest_template.csv.")
    seen={k:{} for k in ("sample_id","session_id")}
    ids=set()
    files=set()
    counts=Counter()
    for r in rows:
        r={k:v.strip() for k,v in r.items()}
        r["classe"]=r["classe"].upper()
        p=(manifest.parent/r["csv"]).resolve()
        if r["pass_id"] in ids or p in files:
            raise ValueError("Chaque passage et son fichier doivent être uniques.")
        ids.add(r["pass_id"])
        files.add(p)
        if (r["classe"] not in CLASSES or r["split"] not in COUNTS or
            r["pwm_level"] not in ("lent","normal") or r["direction"] not in ("aller","retour")):
            raise ValueError(f"Classe, split, allure ou sens invalide dans {r['pass_id']}")
        for k, split_by_id in seen.items():
            if split_by_id.setdefault(r[k],r["split"])!=r["split"]:
                raise ValueError(f"Fuite entre splits pour {k}={r[k]}")
        counts[r["split"],r["classe"]]+=1
        yield r,read_raw(p)
    expected={(s,c):n for s,n in COUNTS.items() for c in CLASSES}
    if dict(counts)!=expected:
        raise ValueError(f"Attendu par classe : {COUNTS}. Trouvé : {dict(counts)}")
    for cls in CLASSES:
        data=[r for r in rows if r["classe"].strip().upper()==cls]
        for k, allowed in (("pwm_level",{"lent","normal"}),("direction",{"aller","retour"})):
            if {r[k].strip() for r in data} != allowed:
                raise ValueError(f"Il faut les deux modalités de {k} pour {cls}")


def window_features(raw):
    """Match vibra_features.h including mean rounding and reset at sampling gaps."""
    t=raw[:,0]
    breaks=(np.flatnonzero((np.diff(t)&0xffffffff)>15000)+1).tolist()
    result=[]
    for b in np.split(raw,breaks):
        for start in range(0,len(b)-49,25):
            a=b[start:start+50]
            x=a[:,1:4]
            amp=np.ptp(x,axis=0)
            mean_var=(np.abs(np.diff(x,axis=0)).sum(axis=0)+24)//49
            result.append([*np.column_stack((amp,mean_var)).flatten(),(a[:,4].sum()+25)//50])
    return np.asarray(result,dtype=np.int64).reshape((-1,7))


def collect(passes):
    buckets={s:[] for s in COUNTS}
    raw_by_split={s:[] for s in COUNTS}
    for meta,raw in passes:
        # Interrupted/stopped intervals are not frames seen by the deployed model.
        raw=raw[raw[:,4]>0]
        x=window_features(raw)
        if not len(x):
            raise ValueError(meta["pass_id"]+" n’a pas de fenêtre complète de 50 mesures")
        buckets[meta["split"]].append((meta, x))
        raw_by_split[meta["split"]].append(raw)
    return buckets,raw_by_split


def flatten(rows):
    X=np.concatenate([x for _,x in rows])
    y=np.concatenate([np.full(len(x),CLASSES.index(m["classe"]),dtype=int) for m,x in rows])
    return X,y


def scales(train):
    """Learn a power-of-two bin size and minimum bin per feature from TRAIN only."""
    out=[]
    for lo,hi in zip(train.min(axis=0),train.max(axis=0)):
        shift=0
        while (lo>>shift)>255 or (hi>>shift)-(lo>>shift)>255:
            shift+=1
        out.append((shift,int(lo>>shift)))
    return out


def quantize(X, scale):
    shifts,base=np.asarray(scale).T
    return np.clip((X>>shifts)-base-128,-128,127).astype(np.int8)


def pack(tree, scale):
    """3 bytes per branch (feature, s8 threshold, right index); 1 byte per leaf."""
    data=[]
    def emit(i):
        idx=len(data)
        left,right=int(tree.children_left[i]),int(tree.children_right[i])
        if left==right:
            data.append(0x80 | int(np.argmax(tree.value[i,0])))
        else:
            f=int(tree.feature[i])
            shift,base=scale[f]
            threshold=(math.floor(tree.threshold[i])>>shift)-base-128
            assert -128<=threshold<=127
            data.extend((f,threshold & 0xff,0))
            emit(left)
            data[idx+2]=emit(right)
        return idx
    emit(0)
    return data


def run_tree(q,data):
    p=0
    while data[p]<128:
        f,cut,right=data[p:p+3]
        p=p+3 if int(q[f])<=(cut if cut<128 else cut-256) else right
    return data[p]&3


def aggregate(rows,pred):
    outputs=[]
    start=0
    for m,x in rows:
        p=pred[start:start+len(x)]
        outputs.append(int(np.argmax(np.bincount(p,minlength=4))))
        start+=len(x)
    return np.asarray(outputs)


def scores(y,p):
    labels=list(range(len(CLASSES)))
    return {
        "macro_f1":float(f1_score(y,p,labels=labels,average="macro",zero_division=0)),
        "rappel_rugueux":float(recall_score(y,p,labels=[1],average="macro",zero_division=0)),
        "confusion":confusion_matrix(y,p,labels=labels).tolist(),
    }


def model_header(model,scale,depth,origin):
    scales_text=",".join(str(v) for pair in scale for v in pair)
    tree_text=",".join(str(v) for v in model)
    signature=hashlib.sha256(bytes([v for pair in scale for v in pair]+model)).hexdigest()[:10]
    return f"""// Generated by modeles/train_uno.py. Class ids: 0=LISSE, 1=RUGUEUX, 2=SOUPLE, 3=AUTRE.
#ifndef VR_TERRAIN_MODEL_H
#define VR_TERRAIN_MODEL_H
#include <stdint.h>
#if defined(__AVR__)
#include <avr/pgmspace.h>
#define VR_FLASH PROGMEM
#define VR_GET(address) pgm_read_byte(address)
#else
#define VR_FLASH
#define VR_GET(address) (*(address))
#endif
#define VR_MODEL_VERSION "uno-v1-d{depth}-{origin}-{signature}"
namespace vr {{
const uint8_t modelScale[] VR_FLASH = {{{scales_text}}};
const uint8_t modelTree[] VR_FLASH = {{{tree_text}}};
static_assert(sizeof(modelTree)+sizeof(modelScale)<=128, "Terrain model exceeds 128 bytes");

inline uint8_t predict(const uint16_t x[7]) {{
  int8_t q[7];
  for (uint8_t i=0; i<7; ++i) {{
    const uint8_t shift=VR_GET(modelScale+2*i);
    const uint8_t base=VR_GET(modelScale+2*i+1);
    const int32_t value=(x[i]>>shift)-(int32_t)base-128;
    q[i]=(int8_t)(value<-128 ? -128 : value>127 ? 127 : value);
  }}
  uint8_t idx=0;
  for (;;) {{
    const uint8_t v=VR_GET(modelTree+idx);
    if (v&0x80) return v&3;
    const int8_t cut=(int8_t)VR_GET(modelTree+idx+1);
    idx=q[v]<=cut ? idx+3 : VR_GET(modelTree+idx+2);
  }}
}}
}}
#undef VR_FLASH
#undef VR_GET
#endif
"""


def selection(out, manifest=None):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    origin="reel" if manifest else "synthetique"
    buckets,raw=collect(real_passes(Path(manifest)) if manifest else synthetic_passes())
    Xtr,ytr=flatten(buckets["train"])
    Xval,yval=flatten(buckets["val"])
    scale=scales(Xtr)
    split_passes={s:len(buckets[s]) for s in COUNTS}
    vpass=np.asarray([CLASSES.index(m["classe"]) for m,_ in buckets["val"]])
    options={}
    report={}
    for depth in (2,4):
        tree=DecisionTreeClassifier(max_depth=depth,min_samples_leaf=4,random_state=SEED).fit(Xtr,ytr)
        data=pack(tree.tree_,scale)
        qval=np.asarray([run_tree(q,data) for q in quantize(Xval,scale)])
        sizes=len(data)+14
        if sizes>(32 if depth==2 else 128):
            raise AssertionError("Budget de taille Arbre + échelles dépassé.")
        report[f"d{depth}"]={
            "max_depth_configured":depth,"depth":tree.get_depth(),"thresholds":int(tree.get_n_leaves())-1,
            "tree_bytes":len(data),"scale_bytes":14,"total_model_bytes":sizes,"mac":0,
            "validation_pass":scores(vpass,aggregate(buckets["val"],qval)),
            "validation_window":scores(yval,qval),
        }
        options[depth]=tree,data
    # Pick on validation only. Test is not used to select the depth.
    depth=max(options,key=lambda d:(report[f"d{d}"]["validation_pass"]["macro_f1"],-d))
    tree,data=options[depth]
    x,y=flatten(buckets["test"])
    fp=tree.predict(x)
    qp=np.asarray([run_tree(q,data) for q in quantize(x,scale)])
    test_meta=np.asarray([CLASSES.index(m["classe"]) for m,_ in buckets["test"]])
    test={"float":scores(test_meta,aggregate(buckets["test"],fp)),"int8":scores(test_meta,aggregate(buckets["test"],qp))}
    metrics={
        "origin":origin, "sklearn_version":sklearn.__version__, "seed":SEED, "min_samples_leaf":4,
        "classes":CLASSES, "features":FEATURES, "sample_rate_hz":100,"window_samples":50,"stride_samples":25,
        "pass_counts":split_passes, "windows_per_split":{s:sum(len(x) for _,x in buckets[s]) for s in COUNTS},
        "model_candidates":report,"selected_depth":depth,"deployed_model_bytes":len(data)+14,
        "test_pass":test,
        "test_window":{"float":scores(y,fp),"int8":scores(y,qp)},
        "drop_macro_f1_float_to_int8":test["float"]["macro_f1"]-test["int8"]["macro_f1"],
        "note":("Essai de pipeline sur données synthétiques; aucune performance terrain mesurée." if not manifest else
                "Données fournies par le groupe; vérifier le protocole et mesurer latence/arrêt séparément."),
    }
    (out/"metrics.json").write_text(json.dumps(metrics,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"model.h").write_text(model_header(data,scale,tree.get_depth(),origin))
    with (out/"golden_vectors.csv").open("w",newline="") as f:
        w=csv.writer(f)
        w.writerow([*FEATURES,"expected_class"])
        w.writerows([*row,int(p)] for row,p in zip(x,qp))
    # Test compiled feature extraction on one contiguous pass per class.
    with (out/"golden_raw.csv").open("w",newline="") as f:
        w=csv.writer(f); w.writerow(("pass_id","t_us","ax","ay","az","pwm"))
        for i,(m,_) in enumerate(buckets["test"]):
            if i%8==0:
                w.writerows([m["pass_id"],*row] for row in raw["test"][i])
    print(json.dumps(metrics,ensure_ascii=False,indent=2))
    return metrics


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--synthetic",action="store_true")
    mode.add_argument("--manifest",type=Path)
    parser.add_argument("--out",type=Path,default=Path("exports"))
    args=parser.parse_args()
    selection(args.out,args.manifest)
