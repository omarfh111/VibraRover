"""Entraînement et comparaison de détecteurs sur des images synthétiques."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import cv2
import numpy as np
from ultralytics import YOLO

from simulation import SCENARIOS, Truth, render_scene
from vision import Detection, Detector

KINDS = ("obstacle", "hole")
LABELS = ("Obstacle", "Ouverture")
SIZE = 320
COUNTS = {"train": 120, "val": 30, "test": 50}
NUMBERS = {"train": 0, "val": 10_000, "test": 20_000}
THRESHOLD = 0.25


def training_scene(split: str, index: int):
    offset = NUMBERS[split]
    random = np.random.default_rng(42 + offset + index)
    scenario = SCENARIOS[index % len(SCENARIOS)]
    frame, truth = render_scene(offset + 11 * index, scenario, 384, 216)
    height, width = frame.shape[:2]
    scale = float(random.uniform(0.80, 1.03))
    dx = float(random.uniform(-0.06, 0.06) * width + (1 - scale) * width / 2)
    dy = float(random.uniform(-0.05, 0.03) * height + (1 - scale) * height / 2)
    frame = cv2.warpAffine(frame, np.array([[scale, 0, dx], [0, scale, dy]]),
                           (width, height), borderMode=cv2.BORDER_REFLECT_101)
    boxes = []
    flip = bool(random.integers(2))
    if flip:
        frame = cv2.flip(frame, 1)
    for target in truth:
        x, y, w, h = target.bbox
        left, top = round(x * scale + dx), round(y * scale + dy)
        box_width, box_height = round(w * scale), round(h * scale)
        if flip:
            left = width - left - box_width
        right, bottom = min(width, left + box_width), min(height, top + box_height)
        left, top = max(0, left), max(0, top)
        boxes.append(Truth(target.kind, (left, top, right - left, bottom - top), target.label))
    if index % 3 == 0:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)[:, :, None]
        frame = frame * 0.28 + gray * 0.72
    ranges = (0.65, 1.22) if split != "test" else (0.52, 1.38)
    gain = random.uniform(*ranges)
    noise = random.normal(0, 4 if split != "test" else 7, (height, width, 1))
    tint = random.uniform(-8, 8, (1, 1, 3))
    frame = np.clip(frame.astype(np.float32) * gain + noise + tint, 0, 255).astype(np.uint8)
    if index % 4 == 0:
        frame = cv2.GaussianBlur(frame, (5, 5), 1.25)
    return frame, boxes


def prepare_dataset(work: Path):
    root = (work / "dataset").resolve()
    for split, count in COUNTS.items():
        images, labels = root / "images" / split, root / "labels" / split
        images.mkdir(parents=True, exist_ok=True)
        labels.mkdir(parents=True, exist_ok=True)
        for index in range(count):
            frame, boxes = training_scene(split, index)
            success, encoded = cv2.imencode(".png", frame)
            if not success:
                raise RuntimeError("Encodage PNG impossible")
            encoded.tofile(images / f"{index:04d}.png")
            height, width = frame.shape[:2]
            rows = []
            for box in boxes:
                x, y, w, h = box.bbox
                rows.append(f"{KINDS.index(box.kind)} {(x + w / 2) / width:.7f} "
                            f"{(y + h / 2) / height:.7f} {w / width:.7f} {h / height:.7f}")
            (labels / f"{index:04d}.txt").write_text("\n".join(rows), encoding="utf-8")
    config = root / "vibrarover.yaml"
    config.write_text(
        f"path: {json.dumps(root.as_posix(), ensure_ascii=False)}\n"
        "train: images/train\nval: images/val\ntest: images/test\n"
        "names: [obstacle, ouverture]\n", encoding="utf-8")
    return config


def train(initial: Path, work: Path, epochs: int):
    if not initial.is_file():
        raise FileNotFoundError(f"Poids YOLOv8n attendus : {initial}")
    config = prepare_dataset(work)
    model = YOLO(str(initial))
    started = perf_counter()
    model.train(data=str(config), epochs=epochs, imgsz=SIZE, batch=8, device="cpu",
                workers=0, freeze=10, seed=42, deterministic=True, amp=False,
                plots=False, mosaic=0.0, scale=0.15, translate=0.06, fliplr=0.5,
                project=str(work.resolve()), name="entrainement", save=True)
    duration = round(perf_counter() - started, 1)
    return Path(model.trainer.best), duration


def predict_yolo(model: YOLO, frame, tuned: bool):
    prediction = model.predict(frame, imgsz=SIZE, conf=THRESHOLD, iou=0.45,
                               device="cpu", verbose=False)[0]
    objects = []
    for box, class_id, score in zip(prediction.boxes.xyxy.tolist(),
                                    prediction.boxes.cls.tolist(), prediction.boxes.conf.tolist()):
        x1, y1, x2, y2 = map(round, box)
        kind = KINDS[int(class_id)] if tuned else "obstacle"
        label = LABELS[int(class_id)] if tuned else prediction.names[int(class_id)]
        objects.append(Detection(kind, (x1, y1, x2 - x1, y2 - y1), label, score))
    return objects


def iou(first, second):
    x, y, w, h = first
    a, b, c, d = second
    intersection = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
    union = w * h + c * d - intersection
    return intersection / union if union > 0 else 0.0


def score_images(images, predict):
    counts = {kind: dict(tp=0, fp=0, fn=0) for kind in KINDS}
    times = []
    details = []
    for index, (frame, truth) in enumerate(images):
        start = perf_counter()
        predictions = predict(frame)
        times.append((perf_counter() - start) * 1000)
        remaining = list(truth)
        matched = 0
        for pred in sorted(predictions, key=lambda box: box.score or 0, reverse=True):
            matches = [target for target in remaining if target.kind == pred.kind]
            closest = max(matches, key=lambda target: iou(target.bbox, pred.bbox), default=None)
            if closest is not None and iou(closest.bbox, pred.bbox) >= 0.5:
                counts[pred.kind]["tp"] += 1
                remaining.remove(closest)
                matched += 1
            else:
                counts[pred.kind]["fp"] += 1
        for target in remaining:
            counts[target.kind]["fn"] += 1
        details.append(dict(image=index, scenario=SCENARIOS[index % len(SCENARIOS)],
                            tp=matched, fp=len(predictions) - matched, fn=len(remaining)))
    for result in counts.values():
        tp, fp, fn = result["tp"], result["fp"], result["fn"]
        result.update(precision=tp / max(1, tp + fp), recall=tp / max(1, tp + fn),
                      f1=2 * tp / max(1, 2 * tp + fp + fn))
    return dict(classes=counts, macro_f1=sum(item["f1"] for item in counts.values()) / 2,
                median_ms=median(times), p95_ms=float(np.percentile(times, 95))), details


def evaluate(initial: Path, tuned_weights: Path, baseline_onnx: Path | None):
    images = [training_scene("test", index) for index in range(COUNTS["test"])]
    before, after = YOLO(str(initial)), YOLO(str(tuned_weights))
    detectors = {
        "YOLOv8n COCO": lambda frame: predict_yolo(before, frame, tuned=False),
        "OpenCV": Detector().detect,
        "YOLOv8n affiné": lambda frame: predict_yolo(after, frame, tuned=True),
    }
    if baseline_onnx:
        detectors["YOLOv8n COCO + OpenCV"] = Detector(baseline_onnx).detect
    results = {}
    details = []
    for name, predict in detectors.items():
        for frame, _ in images[:3]:
            predict(frame)
        results[name], rows = score_images(images, predict)
        details.extend(dict(modele=name, **row) for row in rows)
    return results, details


def main():
    import torch
    import ultralytics

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initial", required=True, type=Path)
    parser.add_argument("--baseline-onnx", type=Path)
    parser.add_argument("--work", default=Path("execution"), type=Path)
    parser.add_argument("--report", default=Path("resultats"), type=Path)
    parser.add_argument("--epochs", default=12, type=int)
    parser.add_argument("--threads", default=4, type=int)
    parser.add_argument("--checkpoint", type=Path,
                        help="Évaluer un checkpoint existant sans relancer l'entraînement")
    args = parser.parse_args()
    if args.epochs < 1 or args.threads < 1:
        parser.error("Les nombres d'époques et de threads doivent être supérieurs à zéro.")
    torch.set_num_threads(args.threads)
    cv2.setNumThreads(1)
    checkpoint, seconds = (args.checkpoint, None) if args.checkpoint else train(
        args.initial, args.work, args.epochs)
    results, details = evaluate(args.initial, checkpoint, args.baseline_onnx)
    args.report.mkdir(parents=True, exist_ok=True)
    report = dict(images=COUNTS, image_size=SIZE, confidence=THRESHOLD, iou=0.5, seed=42,
                  threads=args.threads, epochs=args.epochs if seconds is not None else None,
                  training_seconds=seconds, torch=torch.__version__,
                  ultralytics=ultralytics.__version__, opencv=cv2.__version__, metrics=results)
    (args.report / "metriques.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (args.report / "par_image.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(details[0]))
        writer.writeheader()
        writer.writerows(details)
    history = checkpoint.parent.parent / "results.csv"
    if history.is_file():
        (args.report / "entrainement.csv").write_bytes(history.read_bytes())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"Poids affinés : {checkpoint}")


if __name__ == "__main__":
    main()
