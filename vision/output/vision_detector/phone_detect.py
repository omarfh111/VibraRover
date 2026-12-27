"""Run VibraRover's obstacle detector on a phone stream, camera, or video."""

import argparse
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", required=True, type=Path, help="Kaggle export (.pt or .onnx)")
    parser.add_argument("--source", required=True, help="Camera index, video path, or direct HTTP/RTSP stream URL")
    parser.add_argument("--device", default="cpu", help="cpu or a CUDA GPU index for PyTorch weights")
    parser.add_argument("--imgsz", type=int, default=320, help="Use the exported input size for ONNX")
    parser.add_argument("--conf", type=float, default=0.30)
    parser.add_argument("--frames", type=int, help="Stop after this many processed frames")
    parser.add_argument("--no-display", action="store_true", help="Measure without opening a preview window")
    args = parser.parse_args()
    if not args.weights.is_file():
        parser.error("--weights must point to a local model file")
    if args.imgsz <= 0 or args.imgsz % 32 or not 0 <= args.conf <= 1:
        parser.error("--imgsz must be a positive multiple of 32 and --conf must be between 0 and 1")
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be positive")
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
    started = None
    finished = None
    try:
        for result in predictions:
            if started is None:
                started = perf_counter()
                if set(result.names.values()) != {"obstacle"}:
                    raise ValueError("Load a fine-tuned single-class VibraRover model")
            stage_times.append(sum(result.speed[name] for name in ("preprocess", "inference", "postprocess")))
            completed = len(stage_times) - 1
            if not args.no_display:
                preview = result.plot()
                fps = completed / max(perf_counter() - started, 1e-6)
                status = f"{len(result.boxes)} obstacles  |  {fps:.1f} processed FPS"
                cv2.rectangle(preview, (0, 0), (preview.shape[1], 34), (25, 25, 25), -1)
                cv2.putText(preview, status, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (245, 245, 245), 1)
                cv2.imshow("VibraRover obstacle detection", preview)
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


if __name__ == "__main__":
    main()
