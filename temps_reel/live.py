"""Continuous desktop-only controller. No serial or motor interface."""
import csv
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import time

import cv2

from decision import Supervisor
from modeles_uno import ROOT, TerrainWindow, TERRAIN, UnoModels, replay_passes
from steering import MAX_AGE, Planner, visibility

sys.path.insert(0, str(ROOT / "vision"))
from mobile import MobileDetector, ground_margins, resize_image
from stream import Stream


@dataclass(frozen=True)
class Observation:
    generation: int
    sequence: int
    stamp: float
    image: object
    items: tuple
    visible: tuple
    processing_ms: float
    margins: tuple = (0, 0)


def analyse(detector, frame):
    start = time.perf_counter()
    image = resize_image(frame.image)
    margins = ground_margins(image)
    items = tuple(detector.detect_mobile(image, margins=margins))
    visible = visibility(image, margins, items)
    return Observation(frame.generation, frame.sequence, frame.decoded, image, items,
                       visible, (time.perf_counter()-start)*1000, margins)


class Controller:
    """Run sensor arbitration independently of the camera/inference cadence."""

    def __init__(self):
        self.models = UnoModels()
        self.supervisor = Supervisor(self.models)
        self.samples = replay_passes()["LISSE"]
        self.terrain_window = TerrainWindow()
        self.terrain = None
        self.index = 0
        self.last_tick = self.last_range = None
        self.ranges = (None, None)
        self.planner = Planner()
        self.generation = None
        self.distance = 0.
        self.motion = self.planner.motion

    def step(self, now, generation, obs, *, front=650, ground=75, imu=True,
             emergency=False, paused=False):
        if self.last_tick is None:
            self.last_tick = now
        dt = max(0., now-self.last_tick)
        if dt > MAX_AGE or generation != self.generation:
            self.planner.reset()
            self.generation = generation
            self.last_tick = now
            dt = 0.
        ticks = int(dt * 100)
        pwm = (self.motion.left+self.motion.right)//2
        if self.last_range is None or now-self.last_range >= .06 or (front, ground) != self.ranges:
            self.ranges = front, ground
            self.supervisor.sample_ranges(front, ground)
            self.last_range = now
        for _ in range(ticks):
            if pwm:
                features = self.terrain_window.push(self.samples[self.index % len(self.samples)], pwm)
                if features is not None:
                    self.terrain = TERRAIN[self.models.terrain(features)]
            self.index += 1
        self.last_tick += ticks * .01
        self.distance += ticks*.01 * pwm/255 * .32

        if emergency or paused:
            motion = self.planner.stop("ARRET URGENCE" if emergency else "PAUSE")
        elif generation is None:
            motion = self.planner.stop("RECONNEXION")
        elif obs is None or obs.generation != generation:
            motion = self.planner.stop("ATTENTE IMAGE")
        else:
            kinds = {d.kind for d in obs.items}
            base = self.supervisor.decide(self.terrain, imu, kinds, round((now-obs.stamp)*1000))
            motion = self.planner.decide(base, obs.stamp, now, obs.items,
                                         obs.image.shape, obs.visible, margins=obs.margins)
        if not (motion.left or motion.right):
            self.terrain_window = TerrainWindow()
            self.terrain = None
        self.motion = motion
        return motion


class Journal:
    """Bound local history. Never persist the URL, pixel data or device IDs."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        self.file = None
        self.status = self.path.with_suffix(".json")
        self.rows = 0

    def append(self, row):
        if self.rows == 10000:
            self.close()
            self.path.replace(self.path.with_suffix(".previous.csv"))
            self.rows = 0
        if not self.file:
            self.file = self.path.open("w", encoding="utf-8", newline="")
            self.writer = csv.DictWriter(self.file, fieldnames=list(row))
            self.writer.writeheader()
        self.writer.writerow(row)
        self.rows += 1
        self.file.flush()
        temp = self.status.with_suffix(".json.tmp")
        temp.write_text(json.dumps(row, indent=2), encoding="utf-8")
        try:
            temp.replace(self.status)
        except PermissionError:
            pass  # a Windows reader may briefly hold the previous snapshot

    def close(self):
        if self.file:
            self.file.close()
            self.file = None


WINDOW = "VibraRover | Pilotage simule"


def run_live(args):
    from dashboard import render
    cv2.setNumThreads(min(cv2.getNumberOfCPUs(), 8))
    detector = MobileDetector(args.modele_vision)
    controller = Controller()
    journal = Journal(args.csv)
    paused, emergency = args.attente, False
    feed = Stream(args.source)
    started = measured = time.monotonic()
    last_log = last_submit = last_used = count = 0
    camera_fps = detection_fps = 0.
    pending = obs = None
    accepted_after = started
    previous = None
    try:
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WINDOW, 1180, 690)
        with ThreadPoolExecutor(max_workers=1) as worker:
            while True:
                frame = feed.latest()
                now = time.monotonic()
                generation = frame.generation if frame else None
                if pending and pending.done():
                    result = pending.result()
                    pending = None
                    if result.generation == generation and result.stamp >= accepted_after:
                        obs = result
                        count += 1
                if obs and obs.generation != generation:
                    obs = None
                if (frame and not pending and not paused and not emergency
                        and frame.sequence != last_submit and frame.decoded >= accepted_after
                        and now-frame.decoded <= MAX_AGE):
                    pending = worker.submit(analyse, detector, frame)
                    last_submit = frame.sequence

                motion = controller.step(now, generation, obs, emergency=emergency, paused=paused)
                if now-measured >= 1:
                    received = frame.sequence if frame else last_used
                    camera_fps = (received-last_used)/(now-measured) if frame else 0.
                    detection_fps = count/(now-measured)
                    measured, last_used, count = now, received, 0
                age = round((now-obs.stamp)*1000) if obs else None
                fresh = obs is not None and 0 <= now-obs.stamp <= MAX_AGE
                vision = "+".join(sorted({d.kind for d in obs.items})) if fresh else "indisponible"
                if fresh and not vision and not all(obs.visible):
                    vision = "incertain"
                row = dict(t_ms=int((now-started)*1000), generation=generation,
                           frame=obs.sequence if obs else None, age_ms=age,
                           vision=vision or "libre",
                           direction=motion.action, decision=motion.reason,
                           gauche=motion.lanes[0], droite=motion.lanes[1],
                           pwm_g=motion.left, pwm_d=motion.right,
                           verrou=controller.planner.locked, pause=paused, urgence=emergency,
                           camera_fps=round(camera_fps, 1), detection_fps=round(detection_fps, 1),
                           traitement_ms=round(obs.processing_ms, 1) if obs else None)
                if now-last_log >= .25 or motion != previous:
                    journal.append(row)
                    last_log, previous = now, motion

                preview = None
                if paused and frame and now-frame.decoded <= MAX_AGE:
                    preview = resize_image(frame.image)
                canvas = render(controller, row, obs if fresh else None, preview)
                cv2.imshow(WINDOW, canvas)
                key = cv2.waitKey(16) & 255
                if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
                if key in (ord("e"), ord("E"), 32, ord("r"), ord("R")):
                    if key in (ord("e"), ord("E")):
                        emergency = True
                    elif key == 32:
                        paused = not paused
                    else:
                        emergency = False
                    accepted_after = time.monotonic()
                    obs = None
                    controller.planner.reset()
                elif key in (ord("c"), ord("C")) and not paused and not emergency:
                    controller.planner.confirm(time.monotonic())
                elif key in (ord("p"), ord("P")) and fresh and not paused:
                    folder = journal.path.parent / "captures"
                    folder.mkdir(exist_ok=True)
                    cv2.imwrite(str(folder / f"{time.time_ns()}-{motion.action}.png"), canvas)
    finally:
        journal.close()
        feed.close()
        cv2.destroyAllWindows()
