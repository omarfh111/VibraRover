"""Regenerate the offline VibraRover calibration report from a measurement folder."""
import argparse
import csv
import json
from pathlib import Path
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MaxNLocator, FuncFormatter
import numpy as np


def read_run(path, rep, cap, duration):
    with path.open(encoding="utf-8", newline="") as f:
        data = list(csv.DictReader(f))
    if not data:
        raise ValueError(f"Empty trial: {path}")
    def col(k):
        return np.array([float(r.get(k) or "nan") for r in data])
    if (not np.all(col("rep") == rep) or not np.all(col("cap_mbps") == cap)
            or not np.all(col("duration_s") == duration) or np.any(np.diff(col("t_s")) < 0)):
        raise ValueError(f"Bad trial metadata: {path}")
    return {k: col(k) for k in (
        "t_s", "width", "height", "jpeg_bytes", "decode_ms", "marker", "step_ms",
        "stream_ms", "ai_ms", "total_ms", "wait_ms")}


def finite(values):
    return values[np.isfinite(values)]


def quant(a, q=50):
    return float(np.percentile(finite(a), q)) if np.isfinite(a).any() else np.nan


def summary(frames, duration, cap, rep):
    n = len(frames["t_s"])
    stream = finite(frames["stream_ms"])
    total = finite(frames["total_ms"])
    ai = finite(frames["ai_ms"])
    result = dict(rep=rep, cap_mbps=cap, seconds=duration, frames=n,
                  valid=len(stream), inferred=len(ai), matched=len(total),
                  valid_pct=100*len(stream)/n,
                  payload_mbps=frames["jpeg_bytes"].sum()*8e-6/duration,
                  mean_kb=frames["jpeg_bytes"].mean()/1000,
                  fps=n/duration, ai_fps=len(ai)/duration,
                  jitter_ms=np.std(stream, ddof=1) if len(stream)>1 else np.nan)
    for k in ("stream", "ai", "wait", "total", "step", "decode"):
        for p in (50, 95):
            result[f"{k}_p{p}_ms"] = quant(frames[k+"_ms"], p)
    return result


def export(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 6) if isinstance(v, float) else v for k,v in row.items()})


def calibrate(runs, measured=False):
    # Fit each repeat's median with equal weight. No artificial "unlimited = infinity" point.
    field = "payload_mbps" if measured else "cap_mbps"
    def values(part):
        return np.array([(r[field], r["stream_p50_ms"]) for r in part], float).T
    last = max(r["rep"] for r in runs)
    train = [r for r in runs if r["rep"] != last and r[field]]
    test = [r for r in runs if r["rep"] == last and r[field]]
    x, y = values(train)
    if len(np.unique(x)) < 2 or not np.isfinite(y).all():
        raise ValueError("Need readable optical data at multiple finite limits")
    a, b = np.linalg.lstsq(np.column_stack((np.ones_like(x), 1/x)), y, rcond=None)[0]
    held = []
    for row in test:
        c, actual = row[field], row["stream_p50_ms"]
        pred = a+b/c
        held.append(dict(cap_mbps=row["cap_mbps"], input_mbps=c, actual_ms=actual, predicted_ms=pred,
                         error_ms=actual-pred, constant_ms=y.mean()))
    rmse = lambda key: np.sqrt(np.mean([(r["actual_ms"]-r[key])**2 for r in held]))
    return dict(a_ms=a, b_ms_mbps=b, validation_rep=last,
                rmse_ms=rmse("predicted_ms"), constant_rmse_ms=rmse("constant_ms")), held


def prepare(folder):
    meta = json.loads((folder/"session.json").read_text(encoding="utf-8"))
    dur = meta["duration"]
    samples, runs = {}, []
    for rep, cap in meta["plan"]:
        data = read_run(folder/f"r{rep}_{cap:g}.csv", rep, cap, dur)
        if not np.isfinite(data["total_ms"]).any():
            raise ValueError(f"No matched observations in run {rep} at {cap} Mbit/s")
        samples[rep,cap] = data
        runs.append(summary(data, dur, cap, rep))
    caps = sorted({c for _,c in samples}, key=lambda c:(c==0, c))
    groups = []
    for cap in caps:
        trials = [d for (_,c), d in samples.items() if c == cap]
        pooled = {k: np.concatenate([d[k] for d in trials]) for k in trials[0]}
        groups.append(summary(pooled, dur*len(trials), cap, "all"))
    return meta, samples, runs, groups


NAVY = "#112c41"
BLUE = "#1863AE"
MINT = "#007C72"
GOLD = "#AF541E"
GREY = "#486274"
LINE = "#DAE4E9"
PAPER = "#F1F6F7"
INK = "#173548"
plt.rcParams.update({
    "font.family":"DejaVu Sans", "font.size":10, "text.color":INK, "axes.labelcolor":GREY,
    "axes.edgecolor":LINE, "xtick.color":GREY, "ytick.color":GREY, "pdf.fonttype":42,
    "axes.spines.top":False, "axes.spines.right":False, "axes.spines.left":False,
    "axes.axisbelow":True, "axes.titleweight":"bold", "axes.titlelocation":"left",
    "axes.titlesize":12, "xtick.labelsize":9, "ytick.labelsize":9,
})


def text(f, x, y, s, size=10, bold=False, color=INK, **kwargs):
    return f.text(x, y, s, va="center", fontsize=size, weight="bold" if bold else "normal",
                  color=color, **kwargs)


def box(f, x, y, w, h, color=PAPER):
    f.add_artist(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0,rounding_size=0.009",
                                 linewidth=0, facecolor=color,transform=f.transFigure,zorder=-1))


def page(number, title, subtitle, meta):
    f = plt.figure(figsize=(12, 8.5), facecolor="white")
    text(f,.048,.948,"VIBRAROVER    /    VISION LAB",10,True,MINT)
    text(f,.951,.948,"IP WEBCAM    /    MJPEG      •      "+meta["start"][:10]+"      /      0"+str(number),
         9,True,GREY,ha="right")
    text(f,.048,.88,title,23,True,NAVY)
    text(f,.048,.83,subtitle,11,False,GREY)
    box(f,.048,.062,.904,.002, LINE)
    text(f,.048,.033,"PHONE   →   WI-FI   →   LAPTOP      /      YOLOv8n + OpenCV",8,True,GREY)
    text(f,.952,.033, "OPTICAL MEASUREMENT     •     "+str(number)+" / 4",8,True,GREY,ha="right")
    return f


def plot(f, rect):
    ax = f.add_axes(rect)
    ax.grid(axis="y",color=LINE,linewidth=.6)
    ax.tick_params(length=0, pad=5)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:,.0f}"))
    return ax


def label(c):
    return f"{c:g}" if c else "Open"


def table(f, y, cols, rows, widths, height=.041, sizes=(9,10), accent=-1):
    x = .048
    for i, values in enumerate([cols]+rows):
        top = y-i*height
        if i == 0 or i%2 == 1:
            box(f,x,top-height,.904,height, NAVY if not i else PAPER)
        for j, val in enumerate(values):
            right = j > 0
            xpos = x + .904*sum(widths[:j+int(right)]) + (-.011 if right else .011)
            text(f, xpos, top-height/2, str(val), sizes[int(i>0)], not i or not j or j==accent,
                 "white" if not i else MINT if j==accent else INK,ha="right" if right else "left")


def overview(meta, groups, samples):
    base = next(g for g in groups if g["cap_mbps"]==0)
    reps = len({r for r,_ in samples})
    first = next(iter(samples.values()))
    w,h = int(first["width"][0]),int(first["height"][0])
    f = page(1, "How long does a frame take to reach a result?",
             f"{w} × {h} px    /    {reps} runs of {meta['duration']} s per setting    /    Same phone, laptop and scene    /    Open = no reader limit", meta)
    for j, (name, val, unit) in enumerate([
        ("OPEN   /   STREAM", base["stream_p50_ms"], "ms"),
        ("OPEN   /   INFERENCE",base["ai_p50_ms"],"ms"),
        ("OPEN   /   TO RESULT",base["total_p50_ms"],"ms"),
        ("OPEN   /   JPEG RATE",base["payload_mbps"],"Mbps")]):
        x = .048 + .229*j
        box(f,x,.667,.217,.115, NAVY if j==2 else PAPER)
        text(f,x+.015,.748,name,8.8,True,"#B1E9E2" if j==2 else GREY)
        text(f,x+.015,.703,f"{val:,.1f} {unit}",19,True,"white" if j==2 else NAVY)

    x = np.arange(len(groups))
    def vec(k):
        return np.array([r[k] for r in groups])
    labs = [label(c) for c in vec("cap_mbps")]
    text(f,.048,.616,"Delay to detection result  /  ms",12,True)
    text(f,.525,.616,"Throughput  /  frames per second",12,True)
    for left, keys, colors, names in [
        (.095, ["total_p50_ms","total_p95_ms"], [MINT,BLUE], ["Median","95th percentile"]),
        (.56, ["fps","ai_fps"], [BLUE,MINT],["Decoded","Processed"])]:
        ax = plot(f,[left,.395,.377,.151])
        for idx,(key, color, name) in enumerate(zip(keys,colors,names)):
            bars = ax.bar(x + (idx-.5)*.38, vec(key),.345, color=color,label=name)
            ax.bar_label(bars,labels=[f"{v:,.0f}" if left<.3 else f"{v:.1f}" for v in vec(key)],
                         padding=2,fontsize=8,color=INK)
        ax.set_xticks(x,labs)
        ax.margins(y=.22)
        ax.legend(loc="lower left", bbox_to_anchor=(-.03,.98),frameon=False,ncol=2,fontsize=9)
        ax.set_xlabel("Laptop read limit (Mbps)",labelpad=5)
    table(f,.304,["Limit","JPEG Mbps","Stream p50","Stream p95","Jitter","AI p50","Result p50","Result p95"],
          [[label(r["cap_mbps"])]+[f"{r[k]:,.1f}" for k in ["payload_mbps","stream_p50_ms","stream_p95_ms","jitter_ms","ai_p50_ms","total_p50_ms","total_p95_ms"]] for r in groups],
          [.095,.13,.14,.14,.09,.105,.15,.15],height=.036,accent=6)
    text(f,.05,.099,"Delays in ms. Jitter is the sample SD of stream delay. Result timing includes the wait for processing. Medians are computed separately.",9,False,GREY)
    return f


def calibration(meta, runs, groups, model, held):
    a,b = model["a_ms"], model["b_ms_mbps"]
    valid = model["validation_rep"]
    lo,hi = min(r["cap_mbps"] for r in held), max(r["cap_mbps"] for r in held)
    f = page(2,"Does the inverse-rate model predict delay?",
             f"Model fitted to median stream latency in rounds 1–{valid-1}. Round {valid} was reserved for testing at the same limits.",meta)
    box(f,.048,.653,.904,.128,NAVY)
    text(f,.07,.736,f"L(B) = {a:,.1f} {'+' if b>=0 else '−'} {abs(b):,.1f} / B",18,True,"white")
    text(f,.07,.688,f"L in ms    /    B = configured read limit from {lo:g} to {hi:g} Mbps",10,False,"#C8DEEA")
    text(f,.63,.736,f"{model['rmse_ms']:,.1f} ms",18,True,"white")
    text(f,.63,.688,"Held-out root mean square error",10,False,"#C8DEEA")

    text(f,.048,.60,"Stream latency by trial  /  ms",12,True)
    ax = plot(f,[.116,.275,.35,.262])
    c = np.linspace(lo,hi,160)
    ax.plot(c,a+b/c, color=BLUE,lw=2,label="Model")
    for test in (False,True):
        rows=[r for r in runs if r["cap_mbps"] and (r["rep"]==valid)==test]
        ax.scatter([r["cap_mbps"] for r in rows],[r["stream_p50_ms"] for r in rows],
                   c=GOLD if test else MINT, edgecolors="white",s=75 if test else 52,zorder=3,
                   marker="D" if test else "o",label="Test" if test else "Fit data")
    ax.set_xticks(sorted({r["cap_mbps"] for r in held}))
    ax.set_xlabel("Laptop read limit (Mbps)")
    ax.legend(frameon=False,fontsize=8,loc="upper right")
    text(f,.51,.60,f"Round {valid}  /  measured vs predicted",12,True)
    table_x=[.525,.698,.812,.937]
    for i, row in enumerate([["Mbps","Actual","Predicted","Error"]]+
                             [[label(r["cap_mbps"]),f"{r['actual_ms']:,.1f}",f"{r['predicted_ms']:,.1f}",f"{r['error_ms']:+,.1f}"] for r in sorted(held,key=lambda r:r["cap_mbps"])]):
        y=.537-i*.048
        if i==0 or i%2:
            box(f,.51,y-.024,.441,.048,NAVY if not i else PAPER)
        for j,s in enumerate(row):
            text(f,table_x[j],y,s,10,not i or not j,"white" if not i else INK,ha="right" if j else "left")
    text(f,.51,.326,"RMSE = √mean[(measured − predicted)²]",11,True)
    text(f,.51,.279,f"Constant baseline RMSE   {model['constant_rmse_ms']:,.1f} ms",10,False,GREY)
    better = model["rmse_ms"] < model["constant_rmse_ms"]
    text(f,.51,.241,("Lower" if better else "Higher")+" error than the training mean on this test.",10,False,GREY)
    box(f,.048,.078,.904,.109,PAPER)
    text(f,.067,.157,"Interpretation",10,True,MINT)
    text(f,.067,.125,"A software limit changes buffering and the rate at which the laptop reads JPEG data. The open runs have no numeric limit.",9.6)
    text(f,.067,.099,"They are excluded from this fit. The intercept has no physical interpretation outside the tested range. Radio delay is not isolated.",9.6)
    return f


def methods(meta, samples, runs, groups):
    frames = sum(r["frames"] for r in runs)
    valid = sum(r["valid"] for r in runs)
    matched = sum(r["matched"] for r in runs)
    f = page(4,"Measurement quality and repeatability",
             f"{frames:,} decoded frames    /    {valid:,} readable timing markers ({100*valid/frames:.1f}%)    /    {matched:,} matched detector results",meta)
    table(f,.79,["Round","Mbps limit","JPEG Mbps","Frames","Timed","Results","Step ms","Stream ms","AI ms","Total ms"],
          [[r["rep"],label(r["cap_mbps"]),f'{r["payload_mbps"]:.2f}',r["frames"],r["valid"],r["matched"]]+
           [f'{r[k]:,.1f}' for k in ("step_p50_ms","stream_p50_ms","ai_p50_ms","total_p50_ms")]
           for r in runs],[.079,.107,.112,.08,.075,.09,.108,.13,.10,.119],height=.030,sizes=(8.7,9.5),accent=7)
    text(f,.049,.375,"All times are medians. Timed = legible marker. Results = timed frames processed by the detector. Step = marker interval.",9,False,GREY)
    text(f,.048,.325,"Clock and calculation",12,True,NAVY)
    text(f,.512,.325,"What the numbers include",12,True,NAVY)
    for x, lines in [(.048,[
        "One laptop clock timestamps the screen and the returned frame.",
        "Reference time = midpoint of the marker’s display interval.",
        "Stream = JPEG decode complete − reference time.",
        "AI = detector finish − start, including resize and OpenCV.",
        "Total = stream + wait for detector + AI on the same frame.",
        "JPEG Mbps = 8 × sum of JPEG bytes / (seconds × 1,000,000).",
        "Ideal transfer time in ms = 0.008 × JPEG bytes / Mbps."
    ]),(.512,[
        f"IP Webcam • {meta['warmup']} s warm-up after lock • latest frame only.",
        f"OpenCV {meta['opencv']} • {meta['threads']} threads • local {meta['model']}.",
        "Display refresh, exposure, compression, Wi-Fi, buffering and",
        "decoding contribute to stream time. Result rendering is excluded.",
        "Image sampling and display timing limit absolute precision.",
        "Unreadable markers may bias delays. Treat differences smaller",
        "than a marker interval cautiously. No camera images were saved."
    ])]:
        for i,s in enumerate(lines):
            text(f,x,.285-i*.030,s,9,False,INK)
    return f


def throughput(meta, runs, groups, fit, held):
    f = page(3,"What changed with actual video throughput?",
             "Each point is a separate trial. The fit uses all settings, including open runs, with the observed JPEG rate as its input.",meta)
    a,b = fit["a_ms"],fit["b_ms_mbps"]
    x = np.array([r["payload_mbps"] for r in runs])
    y = np.array([r["stream_p50_ms"] for r in runs])
    z = np.array([r["ai_p50_ms"] for r in runs])
    mask = np.array([r["rep"]==fit["validation_rep"] for r in runs])
    grid = np.linspace(x.min(),x.max(),200)
    text(f,.05,.757,"Stream delay  /  ms",12,True)
    text(f,.52,.757,"Detector processing time  /  ms",12,True)
    for k,(left, vals) in enumerate([(.115,y),(.57,z)]):
        ax = plot(f,[left,.454,.363,.25])
        if not k:
            ax.plot(grid,a+b/grid,color=BLUE,label="Fit")
        for test in (False,True):
            idx = mask==test
            ax.scatter(x[idx],vals[idx],color=GOLD if test else MINT,s=62,
                       edgecolors="white",marker="D" if test else "o",zorder=3,
                       label="Test" if test else "Training")
        ax.set_xlabel("Measured JPEG throughput (Mbps)")
        ax.set_ylim(0,max(vals)*1.35)
        ax.legend(frameon=False,ncol=3,fontsize=8,loc="upper right",bbox_to_anchor=(1,1.02))
    box(f,.048,.249,.904,.118,NAVY)
    text(f,.066,.326,f"L(D) = {a:,.1f} {'+' if b>=0 else '−'} {abs(b):,.1f} / D",16,True,"white")
    text(f,.066,.281,f"D = JPEG Mbps, observed range {x.min():.1f}–{x.max():.1f}.   L = median stream delay in ms.",9.5,False,"#C8DEEA")
    text(f,.66,.326,f"{fit['rmse_ms']:,.1f} ms",16,True,"white")
    text(f,.66,.281,f"Test RMSE across {len(held)} trials",9.5,False,"#C8DEEA")
    text(f,.05,.202,"Why the two fits differ",11,True,MINT)
    text(f,.05,.161,"The configured limit caps the receiver. The observed payload rate also depends on image size, frame rate and congestion.",10)
    text(f,.05,.126,"The second curve describes this session. Throughput and delay can change together, so it cannot establish Wi-Fi causality.",10)
    text(f,.05,.092,"Each trial carries equal weight in both fits. The number of test trials and the readable marker coverage limit precision.",10)
    return f


def generate(folder, dest):
    meta, samples, runs, groups = prepare(folder)
    fit, held = calibrate(runs)
    observed, obs_held = calibrate(runs, measured=True)
    dest.mkdir(exist_ok=True, parents=True)
    export(dest/"runs.csv", runs)
    export(dest/"summary.csv", groups)
    export(dest/"validation.csv", held)
    export(dest/"validation_payload.csv", obs_held)
    models = dict(receiver_limit=fit, jpeg_throughput=observed)
    (dest/"fit.json").write_text(json.dumps(models, indent=2, allow_nan=False),encoding="utf-8")
    with PdfPages(dest/"VibraRover-calibration.pdf",metadata={"Title":"VibraRover | Phone video calibration"}) as pdf:
        for name, f in [("latency",overview(meta, groups, samples)),
                        ("model", calibration(meta,runs,groups,fit,held)),
                        ("throughput",throughput(meta,runs,groups,observed,obs_held)),
                        ("quality",methods(meta,samples,runs,groups))]:
            pdf.savefig(f)
            f.savefig(dest/(name+".png"),dpi=155)
            plt.close(f)
    here = Path(__file__).resolve().parent
    with zipfile.ZipFile(dest/"measurements.zip","w",zipfile.ZIP_DEFLATED) as z:
        for rep,cap in meta["plan"]:
            name = f"r{rep}_{cap:g}.csv"
            z.write(folder/name,"raw/"+name)
        z.write(folder/"session.json","raw/session.json")
        for name in ("runs.csv","summary.csv","fit.json","validation.csv","validation_payload.csv"):
            z.write(dest/name,name)
        for name in ("calibrage.py","rapport_calibrage.py","CALIBRAGE.md"):
            if (here/name).is_file():
                z.write(here/name,name)
    print(dest)
    print(fit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    generate(args.folder,args.out or args.folder/"report")
