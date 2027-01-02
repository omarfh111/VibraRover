"""Continuous dashboard. The simulation uses no hardware interface."""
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
from steering import CLEAR_FRAMES, LEFT, RIGHT, MAX_AGE, Planner, visibility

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
    dark: bool = False


def camera_view(image, rotated):
    image = resize_image(image)
    return cv2.rotate(image, cv2.ROTATE_180) if rotated else image


def analyse(detector, frame, rotated=False):
    start = time.perf_counter()
    image = camera_view(frame.image, rotated)
    margins = ground_margins(image)
    items = tuple(detector.detect_mobile(image, margins=margins))
    visible = visibility(image, margins, items)
    dark = sum(margins) >= image.shape[1] and max(cv2.mean(image[int(.46*len(image)):])[:3]) < 35
    return Observation(frame.generation, frame.sequence, frame.decoded, image, items,
                       visible, (time.perf_counter()-start)*1000, margins, dark)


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


def confirm_feedback(controller, hardware, now):
    planner = controller.planner
    if not planner.locked:
        return "C  Aucun verrou de voie a lever"
    if planner.empty < CLEAR_FRAMES:
        return f"C  Attendre {CLEAR_FRAMES} images libres  ({planner.empty}/{CLEAR_FRAMES})   /   {controller.motion.reason}"
    accepted = hardware.confirm(now) if hardware else planner.confirm(now)
    if accepted:
        return "C  Voie confirmee   /   Nouvelle verification"
    return "C  Attendre une image recente et le bouton vert"


def capture_dashboard(folder, canvas, action):
    path = folder / f"{time.time_ns()}-{action}.png"
    try:
        folder.mkdir(exist_ok=True, parents=True)
        if cv2.imwrite(str(path), canvas):
            return f"P  Capture enregistree   /   logs/captures/{path.name}"
    except (OSError, cv2.error):
        pass
    return "P  Echec de la capture   /   Verifier logs/captures"


def run_live(args, hardware=None):
    from dashboard import button_key, render
    cv2.setNumThreads(min(cv2.getNumberOfCPUs(), 8))
    detector = MobileDetector(args.modele_vision, fast_cpu=True)
    controller = hardware if hardware is not None else Controller()
    window = "VibraRover | Rover physique" if hardware else WINDOW
    journal = Journal(args.csv)
    paused, emergency = args.attente, False
    feed = Stream(args.source)
    started = measured = time.monotonic()
    last_log = last_submit = last_used = count = 0
    camera_fps = detection_fps = 0.
    pending = obs = None
    accepted_after = started
    previous = None
    rotated = discard_pending = False
    feedback, feedback_until = "", 0.
    clicked = None

    def on_mouse(event, x, y, flags, userdata):
        nonlocal clicked
        if event == cv2.EVENT_LBUTTONDOWN and clicked != ord("e"):
            clicked = button_key(x, y)

    try:
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window, 1180, 690)
        if hardware:
            cv2.setMouseCallback(window, on_mouse)
        with ThreadPoolExecutor(max_workers=1) as worker:
            while True:
                frame = feed.latest()
                now = time.monotonic()
                generation = frame.generation if frame else None
                if pending and pending.done():
                    result = pending.result()
                    pending = None
                    if not discard_pending and result.generation == generation and result.stamp >= accepted_after:
                        obs = result
                        count += 1
                    discard_pending = False
                if obs and obs.generation != generation:
                    obs = None
                if (frame and not pending and not paused and not emergency
                        and frame.sequence != last_submit and frame.decoded >= accepted_after
                        and now-frame.decoded <= MAX_AGE):
                    pending = worker.submit(analyse, detector, frame, rotated)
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
                if fresh and obs.dark:
                    vision = "sombre"
                if hardware and obs and (now-obs.stamp)*1000 > hardware.age_limit:
                    vision = "perimee"
                row = dict(t_ms=int((now-started)*1000), generation=generation,
                           frame=obs.sequence if obs else None, age_ms=age,
                           vision=vision or "libre",
                           direction=motion.action, decision=motion.reason,
                           gauche=motion.lanes[0], droite=motion.lanes[1],
                           pwm_g=motion.left, pwm_d=motion.right,
                           verrou=controller.planner.locked, pause=paused, urgence=emergency,
                           camera_fps=round(camera_fps, 1), detection_fps=round(detection_fps, 1),
                           traitement_ms=round(obs.processing_ms, 1) if obs else None)
                if hardware:
                    row.update(hardware.status())
                    row["erreur_camera"] = feed.error if frame is None else ""
                    row["rotation_deg"] = 180 if rotated else 0
                    row["feedback"] = feedback if now < feedback_until else ""
                if now-last_log >= (.08 if hardware else .25) or motion != previous:
                    journal.append(row)
                    last_log, previous = now, motion

                preview = None
                if paused and frame and now-frame.decoded <= MAX_AGE:
                    preview = camera_view(frame.image, rotated)
                canvas = render(controller, row, obs if fresh else None, preview)
                cv2.imshow(window, canvas)
                # Pick up completed inference promptly within the physical age budget.
                key = cv2.waitKey(1 if hardware else 16) & 255
                if clicked is not None:
                    # Never let a simultaneous keypress mask an emergency stop.
                    if clicked == ord("e") or key not in (ord("e"), ord("E"), ord("q"), ord("Q"), 27):
                        key = clicked
                    clicked = None
                if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                    if hardware:
                        hardware.disarm()
                    break
                if key == 255:
                    continue
                key = chr(key).lower()
                pressed = time.monotonic()
                if hardware and key in ("j", "l"):
                    side = LEFT if key == "j" else RIGHT
                    if hardware.request_turn(side, pressed):
                        feedback = f"{key.upper()}  Test {side}   /   0,5 s maximum"
                    elif not hardware.enable or not hardware.flat:
                        feedback = "J / L  Test disponible en mode FLAT uniquement"
                    elif not hardware.turn_allowed(side):
                        feedback = f"{side} indisponible   /   {motion.reason}"
                    else:
                        feedback = "Relacher la touche et attendre une seconde"
                elif hardware and key == "a":
                    if not hardware.enable:
                        feedback = "A  Observation uniquement   /   PWM 0"
                    elif emergency or paused or not hardware.can_arm:
                        hardware.last_arm_key = pressed
                        feedback = "A  Traction bloquee   /   " + motion.reason
                    else:
                        hardware.arm(pressed)
                        feedback = "A  Autorisation active" if hardware.until else "A  Relacher puis reessayer"
                elif key in ("e", " ", "r", "v"):
                    if hardware:
                        hardware.disarm()
                    if key == "e":
                        emergency = True
                        feedback = "E  Arret urgence"
                    elif key == " ":
                        paused = not paused
                        feedback = "Pause" if paused else "Reprise"
                    elif key == "v":
                        rotated = not rotated
                        controller.planner.locked = True
                        feedback = "V  Rotation 180 deg" if rotated else "V  Orientation normale"
                    else:
                        emergency = False
                        feedback = "R  Urgence levee   /   Traction desarmee"
                    accepted_after = time.monotonic()
                    discard_pending = pending is not None
                    obs = None
                    controller.planner.reset()
                elif key == "c":
                    feedback = ("C  Arret urgence" if emergency else "C  En pause" if paused
                                else confirm_feedback(controller, hardware, pressed))
                elif key == "p":
                    feedback = capture_dashboard(journal.path.parent / "captures", canvas, motion.action)
                else:
                    feedback = "Touche inconnue   /   Utiliser les commandes affichees"
                feedback_until = time.monotonic() + 2.
    finally:
        journal.close()
        feed.close()
        cv2.destroyAllWindows()
