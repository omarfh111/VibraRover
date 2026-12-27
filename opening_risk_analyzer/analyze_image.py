"""Zero-download, zero-training Single-Image Opening / Shadow Risk Analyzer for VibraRover.

Uses ONLY assets already present on disk:
- Damacia/PC/vision/models/yolov8n.onnx  (pretrained COCO YOLOv8n)
- Damacia/PC/vision/vision.py            (OpenCV dark-opening & elliptical-rim detectors)
- Damacia/PC/temps_reel/fusion_vision.json (project navigation-risk decision tree)

Task (distinct from obstacle detection):
1. Detect dark floor-opening candidates and elliptical rims via OpenCV.
2. Filter out dark patches that actually sit inside a known YOLOv8n COCO object
   (e.g., chair, backpack, person) so dark objects are not mistaken for holes.
3. Score each remaining dark patch with interpretable zero-training geometric/photometric cues
   (contrast, boundary sharpness, cavity darkness/uniformity, rim support).
4. Evaluate Damacia's fusion_vision.json decision tree (conservative sol_mm=102/103 branches)
   to produce an advisory verdict: AVANCER, RALENTIR, or VERIFIER.

Important: Monocular RGB images do NOT measure physical depth or stopping distance.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent
DAMACIA_PC = REPO_ROOT / "Damacia" / "PC"
DEFAULT_ONNX = DAMACIA_PC / "vision" / "models" / "yolov8n.onnx"
DEFAULT_FUSION = DAMACIA_PC / "temps_reel" / "fusion_vision.json"

if str(DAMACIA_PC) not in sys.path:
    sys.path.insert(0, str(DAMACIA_PC))

from temps_reel.fusion import FusionInput, FusionModel
from vision.vision import Detection, Detector

ACTIONS = ("AVANCER", "RALENTIR", "VERIFIER")

STATUS_COLORS = {
    "opening_candidate": (80, 75, 240),    # red-coral (BGR)
    "shadow_likely": (80, 200, 120),       # green
    "object_filtered": (210, 165, 70),     # blue-gray (inside COCO object)
    "rim_candidate": (0, 210, 255),        # yellow
    "coco_context": (195, 195, 195),       # subtle gray (context box)
}


def read_image_unicode(path: Path) -> np.ndarray:
    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {path}")
    raw = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Could not decode image: {path}")
    return img


def write_image_unicode(path: Path, img: np.ndarray) -> None:
    suffix = path.suffix or ".png"
    ok, encoded = cv2.imencode(suffix, img)
    if not ok:
        raise RuntimeError(f"Could not encode image: {path}")
    encoded.tofile(str(path))


def normalize_frame(img: np.ndarray) -> np.ndarray:
    """Match Damacia/PC/assistant_camera.py normalization (640x360 letterbox)."""
    h, w = img.shape[:2]
    scale = min(640 / w, 360 / h)
    resized = cv2.resize(img, (max(1, round(w * scale)), max(1, round(h * scale))))
    dy, dx = 360 - resized.shape[0], 640 - resized.shape[1]
    return cv2.copyMakeBorder(
        resized, dy // 2, dy - dy // 2, dx // 2, dx - dx // 2,
        cv2.BORDER_CONSTANT, value=(175, 175, 175),
    )


def overlap_over_first(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    area_a = max(1, aw * ah)
    return inter / area_a


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def score_dark_region(
    gray: np.ndarray,
    bbox: tuple[int, int, int, int],
    has_rim_support: bool,
) -> dict:
    """Compute zero-training geometric/photometric shadow-vs-opening cues for a dark patch."""
    h, w = gray.shape
    x, y, bw, bh = bbox
    margin = max(4, round(min(bw, bh) * 0.16))
    x0, y0 = max(0, x - margin), max(0, y - margin)
    x1, y1 = min(w, x + bw + margin), min(h, y + bh + margin)

    patch = gray[y:y + bh, x:x + bw]
    outer = gray[y0:y1, x0:x1]

    # Build ring mask outside the bbox inside outer crop
    mask_ring = np.ones(outer.shape, dtype=bool)
    mask_ring[y - y0:y - y0 + bh, x - x0:x - x0 + bw] = False
    ring_vals = outer[mask_ring]

    # Measure on the dark cavity core when hole_threshold is wide (e.g. 175) so light outer bin walls don't dilute it.
    core_thresh = min(90, max(60, int(np.percentile(patch, 45)))) if patch.size else 80
    core_mask = (patch <= core_thresh).astype(np.uint8)
    core_vals = patch[core_mask > 0]
    inside_med = float(np.median(core_vals)) if core_vals.size else float(np.median(patch))
    ring_med = float(np.median(ring_vals)) if ring_vals.size else inside_med
    contrast = max(0.0, ring_med - inside_med)

    # Boundary edge sharpness around the dark cavity core (or bbox fallback)
    gx = cv2.Sobel(outer, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(outer, cv2.CV_32F, 0, 1, ksize=3)
    grad = cv2.magnitude(gx, gy)
    if core_mask.sum() >= 30:
        core_full = np.zeros(outer.shape, dtype=np.uint8)
        core_full[y - y0:y - y0 + bh, x - x0:x - x0 + bw] = core_mask * 255
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        border_band = cv2.subtract(cv2.dilate(core_full, kernel), cv2.erode(core_full, kernel))
    else:
        border_band = np.zeros(outer.shape, dtype=np.uint8)
        cv2.rectangle(border_band, (x - x0, y - y0), (x - x0 + bw - 1, y - y0 + bh - 1), 255, 4)
    edge_vals = grad[border_band > 0]
    edge_sharpness = float(np.percentile(edge_vals, 85)) if edge_vals.size else 0.0

    # Darkness depth & interior uniformity (measured on cavity core if found)
    inside_std = float(np.std(core_vals)) if core_vals.size else float(np.std(patch))
    dark_ratio = float(np.mean(patch < 85)) if patch.size else 0.0

    # Combine transparent heuristic cues into a [0, 1] opening-likelihood score
    c_contrast = min(1.0, contrast / 95.0)
    c_edge = min(1.0, edge_sharpness / 140.0)
    c_dark = min(1.0, dark_ratio / 0.50)
    c_rim = 1.0 if has_rim_support else 0.0
    c_uniform = max(0.0, 1.0 - min(1.0, inside_std / 55.0))

    risk_score = (
        0.34 * c_contrast
        + 0.28 * c_edge
        + 0.18 * c_dark
        + 0.12 * c_rim
        + 0.08 * c_uniform
    )
    risk_score = round(float(max(0.0, min(1.0, risk_score))), 3)

    is_opening = risk_score >= 0.55
    return {
        "contrast": round(contrast, 1),
        "inside_median": round(inside_med, 1),
        "ring_median": round(ring_med, 1),
        "edge_sharpness_p85": round(edge_sharpness, 1),
        "dark_ratio": round(dark_ratio, 3),
        "inside_std": round(inside_std, 1),
        "rim_support": has_rim_support,
        "risk_score": risk_score,
        "status": "opening_candidate" if is_opening else "shadow_likely",
        "verdict": "Opening candidate" if is_opening else "Shadow / Dark patch (likely safe)",
    }


def evaluate_fusion(kinds: set[str], front_mm: int, smooth_floor: bool, approach: bool | None) -> dict:
    """Evaluate Damacia's fusion_vision.json conservatively over unknown sol_mm (102 vs 103)."""
    model = FusionModel(DEFAULT_FUSION)
    possible_approach = (approach,) if isinstance(approach, bool) else (False, True)
    options = {
        model.predict(FusionInput(frozenset(kinds), front_mm, ground, app, smooth_floor))
        for ground in (102, 103)
        for app in possible_approach
    }
    strongest = max(options, key=ACTIONS.index)
    if strongest == "AVANCER" and (front_mm <= 300 or not smooth_floor or approach is True):
        strongest = "RALENTIR"
    if front_mm <= 200:
        strongest = "VERIFIER"
    return {
        "action": strongest,
        "branches": sorted(options),
        "note": "Branches agree" if len(options) == 1 else f"Uncertain across unknown ground depth: {' / '.join(sorted(options))}",
    }


def analyze_image(
    img: np.ndarray,
    onnx_path: Path,
    hole_threshold: int,
    front_mm: int,
    smooth_floor: bool,
    approach: bool | None,
) -> tuple[np.ndarray, dict]:
    if not onnx_path.is_file():
        raise FileNotFoundError(f"Pretrained ONNX model not found: {onnx_path}")

    frame = normalize_frame(img)
    gray = cv2.medianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 5)

    detector = Detector(onnx_path, hole_threshold=hole_threshold)
    t0 = perf_counter()
    detections: list[Detection] = detector.detect_mobile(frame)
    elapsed_ms = (perf_counter() - t0) * 1000.0

    coco_objects = [d for d in detections if d.kind == "obstacle" and d.score is not None]
    raw_holes = [d for d in detections if d.kind == "hole"]
    rims = [d for d in detections if d.kind == "rim"]

    analyzed_regions = []
    fusion_kinds: set[str] = set()

    for hole in raw_holes:
        # Step 1: Reject dark patches sitting inside a known COCO object (e.g., chair, bag, person)
        matched_obj = max(
            coco_objects,
            key=lambda obj: overlap_over_first(hole.bbox, obj.bbox),
            default=None,
        )
        inside_ratio = overlap_over_first(hole.bbox, matched_obj.bbox) if matched_obj else 0.0
        has_rim = any(iou(hole.bbox, r.bbox) >= 0.25 or overlap_over_first(r.bbox, hole.bbox) >= 0.5 for r in rims)

        if matched_obj is not None and inside_ratio >= 0.55:
            analyzed_regions.append({
                "bbox": hole.bbox,
                "status": "object_filtered",
                "verdict": f"Filtered (inside COCO '{matched_obj.label}')",
                "inside_object": matched_obj.label,
                "overlap_ratio": round(inside_ratio, 2),
                "risk_score": 0.0,
            })
            continue

        # Step 2: Zero-training shadow-vs-opening heuristic cues
        cues = score_dark_region(gray, hole.bbox, has_rim)
        analyzed_regions.append({"bbox": hole.bbox, **cues})
        if cues["status"] == "opening_candidate":
            fusion_kinds.add("hole")

    for rim in rims:
        # Keep standalone rim detections not already covered by a hole region
        if any(overlap_over_first(rim.bbox, r["bbox"]) >= 0.5 for r in analyzed_regions):
            continue
        analyzed_regions.append({
            "bbox": rim.bbox,
            "status": "rim_candidate",
            "verdict": "Rim candidate to verify",
            "risk_score": 0.5,
        })
        fusion_kinds.add("rim")

    if coco_objects:
        fusion_kinds.add("obstacle")

    fusion = evaluate_fusion(fusion_kinds, front_mm=front_mm, smooth_floor=smooth_floor, approach=approach)

    report = {
        "model": "Pretrained YOLOv8n COCO ONNX + OpenCV dark/rim cues + fusion_vision.json (ZERO training)",
        "latency_ms": round(elapsed_ms, 1),
        "assumptions": {
            "front_mm": front_mm,
            "smooth_floor": smooth_floor,
            "approach": approach,
            "hole_threshold": hole_threshold,
        },
        "counts": {
            "coco_context_objects": len(coco_objects),
            "opening_candidates": sum(r["status"] == "opening_candidate" for r in analyzed_regions),
            "shadows_likely_safe": sum(r["status"] == "shadow_likely" for r in analyzed_regions),
            "filtered_inside_coco": sum(r["status"] == "object_filtered" for r in analyzed_regions),
            "rim_candidates": sum(r["status"] == "rim_candidate" for r in analyzed_regions),
        },
        "fusion_decision": fusion,
        "regions": analyzed_regions,
        "coco_context": [
            {"label": o.label, "confidence": round(float(o.score), 3), "bbox": o.bbox}
            for o in coco_objects
        ],
        "warning": "Visual appearance analysis only. Does NOT measure physical depth or command motors.",
    }

    annotated = draw_report(frame, analyzed_regions, coco_objects, report)
    return annotated, report


def draw_report(frame: np.ndarray, regions: list[dict], coco_objects: list[Detection], report: dict) -> np.ndarray:
    canvas = frame.copy()
    h, w = canvas.shape[:2]

    # Subtle context boxes for COCO objects (used to filter dark-object false alarms)
    for obj in coco_objects:
        x, y, bw, bh = obj.bbox
        cv2.rectangle(canvas, (x, y), (x + bw, y + bh), STATUS_COLORS["coco_context"], 1)
        cv2.putText(
            canvas, f"ctx: {obj.label} {obj.score:.2f}",
            (x, max(12, y - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.38, STATUS_COLORS["coco_context"], 1, cv2.LINE_AA,
        )

    # Primary focus: dark openings, shadows, filtered objects, and rim candidates
    for r in regions:
        x, y, bw, bh = r["bbox"]
        color = STATUS_COLORS.get(r["status"], (255, 255, 255))
        cv2.rectangle(canvas, (x, y), (x + bw, y + bh), color, 2)
        tag = f"{r['verdict']} ({r['risk_score']:.2f})"
        tw = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)[0][0] + 8
        tx = max(0, min(x, w - tw))
        ty = max(0, y - 19)
        cv2.rectangle(canvas, (tx, ty), (tx + tw, ty + 19), color, -1)
        cv2.putText(canvas, tag, (tx + 4, ty + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (20, 20, 20), 1, cv2.LINE_AA)

    banner = cv2.copyMakeBorder(canvas, 60, 36, 0, 0, cv2.BORDER_CONSTANT, value=(24, 22, 20))
    c = report["counts"]
    f = report["fusion_decision"]
    action_color = (90, 210, 120) if f["action"] == "AVANCER" else (0, 215, 255) if f["action"] == "RALENTIR" else (95, 95, 250)

    cv2.putText(
        banner,
        f"Opening/Shadow Risk Analyzer  |  Fusion: {f['action']}  |  {report['latency_ms']:.1f} ms",
        (12, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.52, action_color, 1, cv2.LINE_AA,
    )
    cv2.putText(
        banner,
        f"Openings: {c['opening_candidates']} | Shadows: {c['shadows_likely_safe']} | "
        f"Filtered: {c['filtered_inside_coco']} | Rims: {c['rim_candidates']} | "
        f"{'Agree' if len(f['branches']) == 1 else 'Uncertain (no depth)'}",
        (12, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (225, 230, 235), 1, cv2.LINE_AA,
    )
    cv2.putText(
        banner,
        "Pretrained YOLOv8n ONNX + OpenCV + fusion_vision.json (no training, no depth)",
        (12, h + 81), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (170, 180, 190), 1, cv2.LINE_AA,
    )
    return banner


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Path to an input image (.jpg, .jpeg, .png)")
    parser.add_argument("--onnx", type=Path, default=DEFAULT_ONNX, help="Pretrained YOLOv8n COCO ONNX file")
    parser.add_argument("--hole-threshold", type=int, default=175, help="OpenCV dark threshold (0-255, Damacia default: 175)")
    parser.add_argument("--front-mm", type=int, default=600, help="Simulated HC-SR04 front distance in mm for fusion tree")
    parser.add_argument("--rough", action="store_true", help="Assume non-smooth floor for fusion tree")
    parser.add_argument("--output", type=Path, help="Output annotated PNG path")
    parser.add_argument("--json", type=Path, help="Optional JSON report path")
    args = parser.parse_args()

    img = read_image_unicode(args.image)
    annotated, report = analyze_image(
        img,
        onnx_path=args.onnx,
        hole_threshold=args.hole_threshold,
        front_mm=args.front_mm,
        smooth_floor=not args.rough,
        approach=None,
    )

    out_path = args.output or args.image.with_name(f"{args.image.stem}_risk_analysis.png")
    write_image_unicode(out_path, annotated)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Latency   : {report['latency_ms']} ms")
    print(f"Fusion    : {report['fusion_decision']['action']} ({report['fusion_decision']['note']})")
    print(f"Summary   : {report['counts']}")
    print(f"Saved img : {out_path}")
    if args.json:
        print(f"Saved JSON: {args.json}")
    for i, r in enumerate(report["regions"], 1):
        print(f"  {i}. {r['verdict']} | score={r['risk_score']:.2f} | bbox={r['bbox']}")
    print("Note      : Visual appearance only — does NOT measure physical depth or command motors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
