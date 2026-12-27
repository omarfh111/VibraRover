"""Banc temps réel sur PC. Les capteurs et les déplacements sont simulés."""

import argparse
import csv
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from decision import Decision, Supervisor
from modeles_uno import ROOT, TERRAIN, TerrainWindow, UnoModels, replay_passes

sys.path.insert(0, str(ROOT / "vision"))
from simulation import render_scene
from vision import Detector


@dataclass(frozen=True)
class Stage:
    name: str
    end: int
    surface: str
    front: int | None = 650
    ground: int | None = 75
    scene: str = "vide"
    camera: bool = True


STAGES = (
    Stage("Depart sur sol lisse", 2000, "LISSE"),
    Stage("Passage sur sol rugueux", 4000, "RUGUEUX"),
    Stage("Approche du bloc", 5500, "LISSE", front=290, scene="obstacles"),
    Stage("Bloc devant le rover", 7000, "LISSE", front=190, scene="obstacles"),
    Stage("Bloc retire du banc", 8500, "LISSE"),
    Stage("Rupture du niveau du sol", 9500, "LISSE", ground=115, scene="trous"),
    Stage("Depression profonde", 10800, "LISSE", ground=150, scene="trous"),
    Stage("Perte du capteur de sol", 12000, "LISSE", ground=None),
    Stage("Perte du capteur frontal", 12600, "LISSE", front=None),
    Stage("Sol mesure de nouveau", 13500, "LISSE"),
    Stage("Ouverture visuelle seule", 15000, "LISSE", scene="trous"),
    Stage("Camera deconnectee", 16500, "LISSE", camera=False),
    Stage("Fin du banc", 18000, "LISSE"),
)
WINDOW = "VibraRover | Banc temps reel"
COLORS = {"hole": (96, 94, 254), "rim": (241, 202, 79), "obstacle": (70, 198, 252)}
TICK_MS = 10


class Bench:
    def __init__(self):
        self.models = UnoModels()
        self.supervisor = Supervisor(self.models)
        self.passages = replay_passes()
        self.terrain_window = TerrainWindow()
        self.detector = Detector(hole_threshold=175)
        self.elapsed = 0
        self.distance = 0.0
        self.pwm = 0
        self.terrain = None
        self.stage = STAGES[0]
        self.stage_index = 0
        self.last_camera_ms = -1000
        self.detections = []
        self.frame = None
        self.rows = []

    def step(self):
        if self.elapsed >= STAGES[-1].end:
            return False
        while self.elapsed >= self.stage.end:
            self.stage_index += 1
            self.stage = STAGES[self.stage_index]
        now, stage = self.elapsed, self.stage
        if now % 60 == 0:
            self.supervisor.sample_ranges(stage.front, stage.ground)
        if now % 100 == 0 and stage.camera:
            self.frame, _ = render_scene(now // 100, stage.scene, 640, 360)
            self.detections = self.detector.detect_mobile(self.frame)
            if stage.scene == "obstacles":
                # Les caisses du banc sont dessinées. Le contour OpenCV du
                # prototype est leur source d'observation, et non COCO.
                self.detections.extend(item for item in self.detector.detect(self.frame)
                                       if item.kind == "obstacle")
            self.last_camera_ms = now
        samples = self.passages[stage.surface]
        sample = samples[(now // TICK_MS) % len(samples)]
        if self.pwm:
            window = self.terrain_window.push(sample, self.pwm)
            if window is not None:
                self.terrain = TERRAIN[self.models.terrain(window)]
        decision = self.supervisor.decide(self.terrain, True, {item.kind for item in self.detections},
                                          now - self.last_camera_ms)
        if now + TICK_MS >= STAGES[-1].end:
            decision = Decision(0, "PARCOURS TERMINE", "Fin du banc")
        self.pwm = decision.pwm
        if not self.pwm:
            self.terrain_window = TerrainWindow()
            self.terrain = None
        self.distance += self.pwm / 255 * 0.32 * TICK_MS / 1000
        vision = "+".join(sorted({item.kind for item in self.detections})) or "libre"
        if now - self.last_camera_ms > 500:
            vision = "indisponible"
        self.rows.append({
            "t_ms": now, "scenario": stage.name, "sol": self.terrain or "INITIALISATION",
            "avant_mm": stage.front, "sol_mm": stage.ground, "vision": vision,
            "pwm": self.pwm, "decision": decision.reason, "source": decision.source,
            "led": int(decision.led), "distance_m": round(self.distance, 4),
        })
        self.elapsed += TICK_MS
        return True


def text(image, value, x, y, size=0.60, color=(233, 239, 244)):
    cv2.putText(image, value, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, color, 1, cv2.LINE_AA)


def display(bench, paused):
    row = bench.rows[-1]
    canvas = np.full((540, 1040, 3), (26, 23, 20), np.uint8)
    text(canvas, "VibraRover", 20, 39, 1)
    text(canvas, "Banc temps reel | Camera et capteurs simules", 22, 66, 0.51, (190, 206, 217))
    if bench.stage.camera and bench.frame is not None:
        frame = bench.frame.copy()
        for item in bench.detections:
            x, y, w, h = item.bbox
            color = COLORS[item.kind]
            cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
            text(frame, item.label, x, max(15, y - 6), 0.48, color)
        canvas[95:455, 20:660] = frame
    else:
        text(canvas, "Camera indisponible", 190, 261, 0.76)
    x = 681
    status_color = (114, 221, 147) if row["pwm"] else (113, 123, 255)
    text(canvas, f'{row["t_ms"] / 1000:05.2f} s  /  {bench.stage_index + 1}-{len(STAGES)}', x, 41)
    text(canvas, row["scenario"], x, 113)
    text(canvas, row["decision"], x, 153, color=status_color)
    text(canvas, f'Source  {row["source"]}', x, 180, 0.52)
    text(canvas, f'PWM {row["pwm"]}  |  LED {"ON" if row["led"] else "OFF"}', x, 222)
    text(canvas, f'Terrain {row["sol"]}', x, 255, 0.53)
    front = "--" if row["avant_mm"] is None else f'{row["avant_mm"]} mm'
    ground = "--" if row["sol_mm"] is None else f'{row["sol_mm"]} mm'
    text(canvas, f'Avant {front}  |  Sol {ground}', x, 291, 0.50)
    text(canvas, f'Distance simulee {row["distance_m"]:.2f} m', x, 325, 0.50)
    text(canvas, f'Vision  {row["vision"]}', x, 358, 0.48)
    cv2.line(canvas, (x, 421), (1008, 421), (88, 85, 80), 6)
    for mark in range(x, 1009, 46):
        cv2.line(canvas, (mark, 414), (mark, 429), (97, 99, 95), 1)
    rover_x = x + round(min(3.0, row["distance_m"]) / 3.0 * (1008 - x))
    cv2.circle(canvas, (rover_x, 421), 8, status_color, -1, cv2.LINE_AA)
    cv2.line(canvas, (22, 478), (1016, 478), (72, 67, 61), 3)
    width = round(994 * bench.elapsed / STAGES[-1].end)
    cv2.line(canvas, (22, 478), (22 + width, 478), (175, 218, 158), 3)
    status = "PAUSE" if paused else "TERMINE" if bench.elapsed >= STAGES[-1].end else "EN COURS"
    text(canvas, f"{status}    Espace Pause    R Rejouer    Q Quitter", 22, 516, 0.5)
    return canvas


def write_log(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sans-fenetre", action="store_true", help="Rejoue le banc sans attente murale")
    parser.add_argument("--csv", type=Path, default=Path(__file__).parent / "logs" / "banc.csv")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    bench = Bench()
    if args.sans_fenetre:
        while bench.step():
            pass
    else:
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        try:
            bench.step()
            started = time.perf_counter()
            paused = False
            while True:
                if not paused:
                    until = int((time.perf_counter() - started) * 1000)
                    while bench.elapsed <= until and bench.step():
                        pass
                cv2.imshow(WINDOW, display(bench, paused))
                key = cv2.waitKey(20) & 255
                if key in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
                if key == ord(" "):
                    paused = not paused
                    started = time.perf_counter() - bench.elapsed / 1000
                if key in (ord("r"), ord("R")):
                    bench = Bench()
                    bench.step()
                    started = time.perf_counter()
                    paused = False
        finally:
            cv2.destroyAllWindows()
    write_log(args.csv, bench.rows)
    print(f"{len(bench.rows)} mesures, {bench.elapsed / 1000:.2f} s de simulation. Journal : {args.csv}")


if __name__ == "__main__":
    main()
