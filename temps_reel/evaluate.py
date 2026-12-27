"""Offline, single-class YOLO-box evaluation. No training or frame persistence."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from math import isfinite
import time

import cv2
import numpy as np
from live import ROOT, MobileDetector, resize_image
from vision import Detector


def read_labels(path, width, height):
    boxes = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        kind, cx, cy, w, h = map(float, line.split())
        if (kind != 0 or not all(isfinite(v) and 0 <= v <= 1 for v in (cx, cy, w, h))
                or w == 0 or h == 0):
            raise ValueError(f"Invalid YOLO hole annotation in {path.name}")
        boxes.append(((cx-w/2)*width, (cy-h/2)*height, w*width, h*height))
    return boxes


def iou(a, b):
    x, y, w, h = a
    u, v, s, t = b
    area = max(0, min(x+w, u+s)-max(x, u))*max(0, min(y+h, v+t)-max(y, v))
    return area / (w*h + s*t - area)


def score(truth, predictions):
    pairs = sorted(((iou(a, b), i, j) for i, a in enumerate(truth)
                    for j, b in enumerate(predictions)), reverse=True)
    matched, used = set(), set()
    for overlap, i, j in pairs:
        if overlap >= .5 and i not in matched and j not in used:
            matched.add(i)
            used.add(j)
    return Counter(tp=len(matched), fp=len(predictions)-len(used), fn=len(truth)-len(matched),
                   negatives=int(not truth), false_alarms=int(not truth and bool(predictions)),
                   positives_with_candidate=int(bool(truth) and bool(predictions)))


def summary(counts, times):
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    return dict(counts, n=len(times), precision=tp/max(1, tp+fp), recall=tp/max(1, tp+fn),
                fps=len(times)/sum(times), median_ms=1000*np.median(times),
                p95_ms=1000*np.percentile(times, 95))


def evaluate(folder, detectors):
    counts = {name: Counter() for name in detectors}
    times = {name: [] for name in detectors}
    seen = set()
    images = sorted(p for p in (folder/"images").iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    if not images:
        raise ValueError("No images")
    for detector in detectors.values():
        for _ in range(3):
            detector.detect_mobile(np.zeros((360, 640, 3), np.uint8))
    for i, path in enumerate(images):
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).digest()
        if digest in seen:
            raise ValueError("Duplicate image")
        seen.add(digest)
        frame = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"Unreadable image {path.name}")
        # Alternate order and use the same images, resolution and threads.
        for name in (reversed(detectors) if i % 2 else detectors):
            start = time.perf_counter()
            small = resize_image(frame)
            items = detectors[name].detect_mobile(small)
            times[name].append(time.perf_counter()-start)
            truth = read_labels(folder/"labels"/(path.stem+".txt"), small.shape[1], small.shape[0])
            counts[name].update(score(truth, [d.bbox for d in items if d.kind == "hole"]))
    return {name: summary(counts[name], times[name]) for name in detectors}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model", type=Path, default=ROOT/"vision/models/yolov8n.onnx")
    args = parser.parse_args()
    cv2.setNumThreads(min(cv2.getNumberOfCPUs(), 8))
    print(json.dumps(evaluate(args.folder, {"branch": Detector(args.model, hole_threshold=175),
                                            "continuous": MobileDetector(args.model)}), indent=2))
