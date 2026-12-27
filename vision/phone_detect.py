"""Run VibraRover's obstacle detector on a phone stream, camera, or video."""

import argparse
from collections import Counter
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

from decision_policy import ACTIONS, BLOCKED_AT, ZONES, DirectionPolicy


def draw_decision(cv2, preview, decision, near_zone):
    height, width = preview.shape[:2]
    boundary = round(near_zone * height)
    cv2.line(preview, (0, boundary), (width - 1, boundary), (230, 230, 230), 1)
    for (left, right), name, coverage in zip(ZONES, ACTIONS, decision.coverage):
        color = (50, 70, 240) if coverage >= BLOCKED_AT else (50, 210, 110)
        if name == decision.action:
            color = (30, 230, 250)
        x = round(left * width)
        end = min(round(right * width), width - 1)
        cv2.rectangle(preview, (x, height - 28), (end, height - 1), (25, 25, 25), -1)
        cv2.putText(preview, f"{name} {coverage:.0%}", (x + 6, height - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
        if x > 0:
            cv2.line(preview, (x, boundary), (x, height - 29), (230, 230, 230), 1)


def draw_ground_guidance(cv2, preview, guidance, markers):
    import numpy as np

    color = {"STOP": (80, 100, 255), "HOLD": (50, 210, 255), "NO ROUTE": (50, 210, 255)}.get(
        guidance.label, (90, 235, 155))
    for marker in markers:
        cv2.polylines(preview, [np.rint(marker).astype(np.int32)], True, (230, 215, 80), 2)
    if guidance.guide is not None and all(point is not None for point in guidance.guide):
        cv2.arrowedLine(preview, *guidance.guide, color, 3, tipLength=0.25)
    ahead = "" if guidance.ahead_cm is None else f" | Obstacle ahead ~{guidance.ahead_cm} cm"
    cv2.rectangle(preview, (0, 34), (preview.shape[1], 88), (25, 25, 25), -1)
    cv2.putText(preview, guidance.label, (8, 57), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
    cv2.putText(preview, guidance.note + ahead, (8, 79),
                cv2.FONT_HERSHEY_SIMPLEX, 0.47, (245, 245, 245), 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", required=True, type=Path, help="Kaggle export (.pt or .onnx)")
    parser.add_argument("--source", required=True, help="Camera index, video path, or direct HTTP/RTSP stream URL")
    parser.add_argument("--device", default="cpu", help="cpu or a CUDA GPU index for PyTorch weights")
    parser.add_argument("--imgsz", type=int, default=320, help="Use the exported input size for ONNX")
    parser.add_argument("--conf", type=float, default=0.30)
    parser.add_argument("--frames", type=int, help="Stop after this many processed frames")
    parser.add_argument("--no-display", action="store_true", help="Measure without opening a preview window")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--decisions", action="store_true", help="Show image-based steering suggestions")
    modes.add_argument("--walk-demo", action="store_true", help="Guide a hand-moved camera on a flat floor")
    parser.add_argument("--near-zone", type=float, default=0.62,
                        help="Minimum normalized box bottom for decisions (default: 0.62)")
    parser.add_argument("--fov", type=float, default=70.0, help="Approximate horizontal camera field of view")
    parser.add_argument("--marker-cm", type=float, default=6.5, help="Measured black marker side in centimeters")
    parser.add_argument("--camera-height-cm", type=float, help="Use this phone lens height instead of a floor board")
    parser.add_argument("--camera-tilt", type=float, default=30.0,
                        help="Downward pitch from horizontal for marker-free mode (default: 30 degrees)")
    parser.add_argument("--calibrate-distance-cm", type=float,
                        help="Click a floor point at this measured distance to estimate camera tilt")
    parser.add_argument("--rover-cm", type=float, default=24.0, help="Virtual rover width in centimeters")
    parser.add_argument("--margin-cm", type=float, default=8.0, help="Extra clearance on each side")
    parser.add_argument("--lookahead-cm", type=float, default=80.0, help="Test segment length in centimeters")
    parser.add_argument("--stop-cm", type=float, default=10.0, help="Stop at this distance ahead (default: 10 cm)")
    parser.add_argument("--turn-cm", type=float, default=35.0, help="Start checking for a turn at this distance (default: 35 cm)")
    args = parser.parse_args()
    if not args.weights.is_file():
        parser.error("--weights must point to a local model file")
    if args.imgsz <= 0 or args.imgsz % 32 or not 0 <= args.conf <= 1:
        parser.error("--imgsz must be a positive multiple of 32 and --conf must be between 0 and 1")
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be positive")
    if not 0 < args.near_zone < 1:
        parser.error("--near-zone must be between 0 and 1")
    if not (35 <= args.fov <= 130 and 2 <= args.marker_cm <= 20
            and 8 <= args.rover_cm <= 70 and 0 <= args.margin_cm <= 30
            and 30 <= args.lookahead_cm <= 180):
        parser.error("Check --fov (35-130), --marker-cm (2-20), --rover-cm (8-70), "
                     "--margin-cm (0-30) and --lookahead-cm (30-180)")
    if args.camera_height_cm is not None and not (
        args.walk_demo and 2 <= args.camera_height_cm <= 250 and -15 <= args.camera_tilt <= 65
    ):
        parser.error("Marker-free mode requires --walk-demo, height 2-250 cm and camera tilt -15 to 65 degrees")
    if args.calibrate_distance_cm is not None and not (
        args.camera_height_cm is not None and not args.no_display and 15 <= args.calibrate_distance_cm <= 200
    ):
        parser.error("Click calibration requires a visible walk demo, camera height and reference distance 15-200 cm")
    if not 5 <= args.stop_cm < args.turn_cm <= 180:
        parser.error("Set --stop-cm and --turn-cm between 5 and 180 cm with the turn distance greater than the stop distance")
    if args.weights.suffix.lower() == ".onnx" and args.device != "cpu":
        parser.error("Use --device cpu for the bundled ONNX setup, or pass the .pt checkpoint for CUDA")

    import cv2
    from ultralytics import YOLO, settings

    settings.update({"sync": False})
    model = YOLO(str(args.weights), task="detect")
    source = int(args.source) if args.source.isdecimal() else args.source
    predictions = model.predict(
        source=source,
        stream=True,
        stream_buffer=False,
        device=args.device,
        imgsz=args.imgsz,
        rect=False,
        conf=args.conf,
        max_det=40,
        verbose=False,
    )
    stage_times = []
    policy = DirectionPolicy(args.near_zone) if args.decisions else None
    coach = None
    window = "VibraRover obstacle detection"
    reference_cm = args.calibrate_distance_cm
    calibration_note = None if reference_cm is None else f"Click the floor point {reference_cm:g} cm ahead"
    frame_shape = None
    if args.walk_demo:
        from ground_coach import GroundCoach, Guidance

        coach = GroundCoach(args.fov, args.marker_cm, args.rover_cm, args.lookahead_cm,
                            camera_height_cm=args.camera_height_cm, camera_tilt=args.camera_tilt,
                            margin_cm=args.margin_cm, stop_cm=args.stop_cm, turn_cm=args.turn_cm)
    if reference_cm is not None:
        def handle_calibration(event, x, y, flags, userdata):
            nonlocal calibration_note
            if event != cv2.EVENT_LBUTTONDOWN or frame_shape is None or calibration_note is None:
                return
            if abs(x - frame_shape[1] / 2) > frame_shape[1] * 0.10 or y < 88:
                calibration_note = f"Click the {reference_cm:g} cm point near the image centerline"
                return
            tilt = coach.calibrate_tilt(frame_shape, y, reference_cm)
            if tilt is None:
                calibration_note = "Check the height and click the reference point again"
                return
            calibration_note = None
            print(f"Estimated camera tilt: {tilt:.1f} degrees down")

        cv2.namedWindow(window)
        cv2.setMouseCallback(window, handle_calibration)
    decision_counts = Counter()
    started = None
    finished = None
    try:
        for result in predictions:
            if started is None:
                started = perf_counter()
                if set(result.names.values()) != {"obstacle"}:
                    raise ValueError("Load a fine-tuned single-class VibraRover model")
            stage_times.append(sum(result.speed[name] for name in ("preprocess", "inference", "postprocess")))
            if policy is not None:
                decision = policy.update(result.boxes.xyxyn.tolist())
                decision_counts[decision.action] += 1
            if coach is not None:
                frame_shape = result.orig_img.shape
                if calibration_note is None:
                    guidance, markers = coach.update(result.orig_img, result.boxes.xyxy.tolist())
                else:
                    guidance, markers = Guidance("HOLD", calibration_note, None), ()
                decision_counts[guidance.label] += 1
            completed = len(stage_times) - 1
            if not args.no_display:
                preview = result.plot()
                fps = completed / max(perf_counter() - started, 1e-6)
                status = f"{len(result.boxes)} detections  |  {fps:.1f} processed FPS"
                if policy is not None:
                    draw_decision(cv2, preview, decision, policy.near_zone)
                    status = f"Suggested: {decision.action}  |  {status}"
                if coach is not None:
                    draw_ground_guidance(cv2, preview, guidance, markers)
                cv2.rectangle(preview, (0, 0), (preview.shape[1], 34), (25, 25, 25), -1)
                cv2.putText(preview, status, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (245, 245, 245), 1)
                cv2.imshow(window, preview)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    finished = perf_counter()
                    break
            finished = perf_counter()
            if args.frames is not None and len(stage_times) >= args.frames:
                break
    finally:
        predictions.close()
        dataset = getattr(model.predictor, "dataset", None)
        close = getattr(dataset, "close", None)
        if close is not None:
            close()
        if not args.no_display:
            cv2.destroyAllWindows()

    if not stage_times:
        raise SystemExit("No frames received. Check the camera index or open the direct stream URL on the PC.")
    warmed = sorted(stage_times[1:] or stage_times)
    p95 = warmed[ceil(0.95 * len(warmed)) - 1]
    fps = (len(stage_times) - 1) / max(finished - started, 1e-6)
    print(f"Frames processed: {len(stage_times)} | Processed FPS after first frame: {fps:.1f}")
    print(f"Model pipeline median: {median(warmed):.1f} ms | p95: {p95:.1f} ms")
    if policy is not None:
        print("Decision frames: " + " | ".join(f"{action}={decision_counts[action]}" for action in (*ACTIONS, "STOP")))
    if coach is not None:
        print("Walk-demo frames: " + " | ".join(f"{label}={decision_counts[label]}"
                                               for label in ("CLEAR", "LEFT", "RIGHT", "STOP", "HOLD", "NO ROUTE")))


if __name__ == "__main__":
    main()
