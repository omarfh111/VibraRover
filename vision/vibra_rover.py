"""Vision et simulation locale du VibraRover."""

import argparse
import os
from pathlib import Path
import time

import cv2

from camera import CameraError, open_camera
from essai_piste import EssaiPiste
from simulation import SCENARIOS, render_scene
from vision import Detector


WINDOW = "VibraRover | Vision"
MODEL = Path(__file__).resolve().parent / "models" / "yolov8n.onnx"
COLORS = {"obstacle": (60, 194, 252), "hole": (108, 104, 255), "rim": (241, 202, 79)}
SCENARIO_LABELS = {
    "mixte": "Obstacles et ouverture",
    "obstacles": "Obstacles",
    "trous": "Ouvertures",
    "vide": "Piste libre",
    "ombre": "Ombre sur la piste",
}


def draw_text(image, message, position, size=0.55, color=(232, 238, 243)):
    cv2.putText(image, message, position, cv2.FONT_HERSHEY_SIMPLEX,
                size, color, 1, cv2.LINE_AA)


def annotate(frame, detections, mode, detail, controls, fps, active=True):
    height, width = frame.shape[:2]
    image = cv2.copyMakeBorder(frame, 72, 34, 0, 0, cv2.BORDER_CONSTANT,
                               value=(25, 22, 19))
    cv2.line(image, (0, 71), (width, 71), (74, 67, 57), 1)
    draw_text(image, "VibraRover", (16, 33), 0.90)
    draw_text(image, f"{mode} | {detail}", (17, 57), 0.48, (180, 193, 204))
    count = {kind: sum(item.kind == kind for item in detections) if active else "--"
             for kind in COLORS}
    draw_text(image, f"Obstacles {count['obstacle']}", (max(240, width - 305), 32),
              color=COLORS["obstacle"])
    draw_text(image, f"Trous possibles {count['hole']}", (max(365, width - 169), 32),
              color=COLORS["hole"])
    if count["rim"]:
        draw_text(image, f"Rebords a verifier {count['rim']}", (max(365, width - 169), 57),
                  0.46, COLORS["rim"])
    for item in detections:
        x, y, w, h = item.bbox
        color = COLORS[item.kind]
        cv2.rectangle(image, (x, y + 72), (x + w, y + h + 72), color, 2)
        label = item.label
        label_width = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)[0][0] + 12
        label_x = max(0, min(x, width - label_width))
        label_y = max(73, y + 49)
        cv2.rectangle(image, (label_x, label_y),
                      (label_x + label_width, label_y + 21), color, -1)
        draw_text(image, label, (label_x + 6, label_y + 15), 0.48, (25, 22, 19))
    draw_text(image, controls, (16, height + 94), 0.46, (180, 193, 204))
    draw_text(image, f"{fps:.1f} im/s", (width - 90, height + 94), 0.45)
    return image


def overlap(first, second):
    x1, y1, w1, h1 = first
    x2, y2, w2, h2 = second
    intersection = max(0, min(x1 + w1, x2 + w2) - max(x1, x2)) * max(
        0, min(y1 + h1, y2 + h2) - max(y1, y2))
    return intersection / (w1 * h1 + w2 * h2 - intersection)


def self_test():
    detector = Detector()
    failures = 0
    for scenario in SCENARIOS:
        matched = expected = extras = 0
        for frame_index in (0, 24, 48, 72, 96, 120):
            frame, truth = render_scene(frame_index, scenario)
            unmatched = detector.detect(frame)
            expected += len(truth)
            for target in truth:
                candidates = [item for item in unmatched if item.kind == target.kind]
                closest = max(candidates, key=lambda item: overlap(item.bbox, target.bbox),
                              default=None)
                if closest is not None and overlap(closest.bbox, target.bbox) >= 0.30:
                    unmatched.remove(closest)
                    matched += 1
            extras += len(unmatched)
        failures += expected - matched + extras
        print(f"{scenario:10s}  {matched}/{expected} detections attendues, "
              f"{extras} detection(s) supplementaire(s)")
    return int(failures != 0)


def display(args):
    simulated = args.mode == "simulation"
    piste = EssaiPiste(args.seuil_trou if args.seuil_trou is not None else 175) if args.essai_piste else None
    if piste:
        predict = piste.detect
    elif args.poids_affines:
        if not args.poids_affines.is_file():
            raise ValueError(f"Checkpoint introuvable : {args.poids_affines}")
        from functools import partial
        from ultralytics import YOLO
        from benchmark_vision import predict_yolo

        predict = partial(predict_yolo, YOLO(str(args.poids_affines)), tuned=True)
    else:
        if not simulated and not args.sans_yolo and not args.model.is_file():
            raise ValueError(f"Modele YOLO introuvable : {args.model}")
        default_threshold = 175 if args.mobile else 65
        detector = Detector(None if simulated or args.sans_yolo else args.model,
                            hole_threshold=args.seuil_trou if args.seuil_trou is not None else default_threshold)
        predict = detector.detect_mobile if args.mobile else detector.detect
    capture = None
    window_open = False
    try:
        if not simulated:
            capture = open_camera(args.source)
        if not args.image:
            cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
            window_open = True
            cv2.resizeWindow(WINDOW, 960, 646)
        frame_index = 0
        scenario = args.scenario
        paused = False
        captured_frame = False
        while True:
            started = time.perf_counter()
            if simulated:
                frame, _ = render_scene(frame_index, scenario)
                detail = SCENARIO_LABELS.get(scenario, scenario)
                mode = "Simulation"
                controls = "1-5 Scenario   Espace Pause   Q Quitter"
            else:
                ready, frame = capture.read()
                if not ready:
                    if args.mode == "video" and captured_frame:
                        break
                    raise CameraError("Aucune image recue. Verifiez la camera ou le flux.")
                captured_frame = True
                height, width = frame.shape[:2]
                if width > 960 or width < 640:
                    target = min(960, max(640, width))
                    frame = cv2.resize(frame, (target, round(height * target / width)))
                mode = {"webcam": "Webcam", "telephone": "Telephone", "video": "Video"}[args.mode]
                detail = ("Main levee | Analyse en direct" if args.mobile else
                          "YOLOv8n affine" if args.poids_affines else
                          "OpenCV" if args.sans_yolo else "OpenCV + YOLOv8n")
                controls = "Q ou Echap  Quitter"
            detections = predict(frame)
            if piste:
                if piste.recalibrer:
                    detail = "Detection en pause : replacez la camera ou videz la zone et tapez R."
                elif piste.reference is not None:
                    detail = "Piste active. Placez le bac avec le rebord visible."
                else:
                    detail = "Liberez la zone et appuyez sur R."
                controls = "R Memoriser la piste vide   Q Quitter"
                frame_to_show = frame.copy()
                x, y, right, bottom = piste.zone(frame)
                cv2.rectangle(frame_to_show, (x, y), (right, bottom), (105, 225, 178), 2)
            else:
                frame_to_show = frame
            fps = 1 / max(time.perf_counter() - started, 0.001)
            active = piste is None or (piste.reference is not None and not piste.recalibrer)
            image = annotate(frame_to_show, detections, mode, detail, controls, fps, active)
            if args.image:
                success, encoded = cv2.imencode(".png", image)
                if not success:
                    raise ValueError("Impossible d'encoder l'image PNG.")
                encoded.tofile(args.image)
                print(f"Image enregistree : {args.image}")
                break
            cv2.imshow(WINDOW, image)
            delay = max(1, round(33 - (time.perf_counter() - started) * 1000)) if simulated else 1
            key = cv2.waitKey(delay) & 0xFF
            if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
            if piste and key in (ord("r"), ord("R")):
                piste.calibrer(frame)
            if simulated and ord("1") <= key < ord("1") + len(SCENARIOS):
                scenario = SCENARIOS[key - ord("1")]
                frame_index = 0
            if simulated and key == ord(" "):
                paused = not paused
            if not paused:
                frame_index += 1
    finally:
        if capture is not None:
            capture.release()
        if window_open:
            cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="simulation",
                        choices=("simulation", "webcam", "telephone", "video", "test"))
    parser.add_argument("--source", help="Index de camera, fichier video ou URL du flux")
    parser.add_argument("--scenario", default="mixte", choices=SCENARIOS)
    parser.add_argument("--model", default=MODEL, type=Path)
    model_options = parser.add_mutually_exclusive_group()
    model_options.add_argument("--sans-yolo", action="store_true", help="Utiliser OpenCV seul")
    model_options.add_argument("--poids-affines", type=Path, help="Checkpoint YOLOv8n affine (.pt)")
    model_options.add_argument("--essai-piste", action="store_true", help="Calibrer une piste fixe avec R")
    model_options.add_argument("--mobile", action="store_true", help="Analyser sans calibration de piste")
    parser.add_argument("--seuil-trou", type=int,
                        help="Intensite maximale de l'ouverture sombre (0 a 255)")
    parser.add_argument("--image", type=Path, help="Enregistrer une image PNG et quitter")
    args = parser.parse_args()
    if args.essai_piste and (args.mode not in ("webcam", "telephone", "video") or args.image):
        parser.error("Le mode essai piste demande une source video et la fenetre interactive.")
    if args.mobile and args.mode not in ("webcam", "telephone", "video"):
        parser.error("Le mode mobile demande une source video.")
    if args.poids_affines and args.mode == "test":
        parser.error("Le mode test verifie les regles OpenCV. Pour le modele affine, utilisez le benchmark.")
    if args.mode in ("webcam", "telephone") and args.source is None:
        args.source = os.environ.get("VIBRAROVER_SOURCE")
    if args.mode in ("telephone", "video") and not args.source:
        parser.error("Ce mode demande --source avec une URL ou un chemin de fichier.")
    if args.source is None:
        args.source = 0
    try:
        if args.mode == "test":
            return self_test()
        display(args)
    except (CameraError, ValueError, OSError, cv2.error) as error:
        print(f"Erreur : {error}")
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
