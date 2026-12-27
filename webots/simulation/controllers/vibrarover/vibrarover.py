"""Webots entry point for VibraRover. No ML dependencies in demo mode."""
import csv
import os
import sys
from collections import deque
from math import atan2, hypot, isfinite
from pathlib import Path
from random import Random

from controller import Supervisor

from contract import SAMPLE_MS, STRIDE_SAMPLES, WINDOW_SAMPLES, featurize, synthetic_sample
from int8_model import load_model_for_mode
from mapped_navigation import MappedNavigator, ROVER_COLLISION_RADIUS, read_course_layout
from navigation import Navigator, TERMINAL
from rover_logic import Odometry, surface_at


def overlay(robot, mode, surface, decision, distance, ground, odom, mapped_pose=None):
    if decision.phase == "suivi":
        color = 0x9CE8D9 if decision.state == "VITESSE NORMALE" else 0xFFD991
    elif decision.phase in TERMINAL:
        color = 0x9CE8D9 if decision.phase == "arrivee" else 0xFF966D
    else:
        color = 0xB2D8FF
    robot.setLabel(0, "VIBRAROVER  /  TINYML TERRAIN LAB", .034, .035, .070, 0xE7F1F4, 0, "Arial")
    robot.setLabel(1, mode, .036, .110, .045, 0xC9D6E2, 0, "Arial")
    robot.setLabel(2, f"{decision.state}  |  SOL : {(surface or 'INIT').upper()}  |  LED : {'ON' if decision.led else 'OFF'}",
                   .036, .167, .053, color, 0, "Arial")
    position = (f"Position Webots x {mapped_pose[0]:.2f} / y {mapped_pose[1]:.2f} m" if mapped_pose else
                f"Odometrie x {odom.x:.2f} / y {odom.y:.2f} m")
    robot.setLabel(3, f"Distance avant {distance:.2f} m  |  {position}",
                   .036, .225, .045, 0xDAE7EA, 0, "Arial")
    measured = decision.detected if mapped_pose else decision.active or decision.detected
    robot.setLabel(5, f"ARBRE DE DECISION : {measured}  |  Sol sous le capteur {ground:.2f} m",
                   .036, .280, .042, 0xFFD28A if decision.active else 0xC9D6E2, 0, "Arial")
    robot.setLabel(4, "TURQUOISE : LISSE  /  ORANGE : RUGUEUX  /  VIOLET : SOUPLE", .036, .925, .040,
                   0xDAE7EA, 0, "Arial")


def distance_to_footprint(x, y, orientation, point_x, point_y):
    """Distance from a ground point to a box enclosing the chassis and wheels."""
    dx, dy = point_x - x, point_y - y
    local_x = orientation[0] * dx + orientation[3] * dy
    local_y = orientation[1] * dx + orientation[4] * dy
    return hypot(max(abs(local_x) - 0.108, 0.0), max(abs(local_y) - 0.108, 0.0))


def run():
    project = Path(__file__).resolve().parents[2]
    mode_path = project / "mode.txt"
    mode = os.environ.get("VIBRAROVER_MODE", "").strip() or (
        mode_path.read_text(encoding="utf-8-sig").strip() if mode_path.exists() else "demo"
    )
    robot = Supervisor()
    step = int(robot.getBasicTimeStep())
    if step != SAMPLE_MS:
        raise ValueError(f"World timestep {step} ms. The model contract requires {SAMPLE_MS} ms.")
    motors = [robot.getDevice(f"{side} motor") for side in ("left", "right")]
    for motor in motors:
        motor.setPosition(float("inf"))
        motor.setVelocity(0.0)
    encoders = [robot.getDevice(f"{side} encoder") for side in ("left", "right")]
    ranges = [robot.getDevice(f"{side} range") for side in ("front", "left", "right")]
    ground_rays = [robot.getDevice(f"{side} ground range") for side in ("left", "right")]
    gps = robot.getDevice("reference gps")
    gyroscope = robot.getDevice("yaw gyro")
    led = robot.getDevice("rough led")
    for sensor in [*encoders, *ranges, *ground_rays, gps, gyroscope]:
        sensor.enable(step)
    led.set(0)
    mode, model, fallback = load_model_for_mode(project / "model", mode)
    if model is not None:
        origin = "entrainement synthetique" if model.origin == "synthetic" else "entrainement reel"
        mode_label = f"MODE INT8  /  {origin.upper()}  /  ENTREE IMU SYNTHETIQUE"
    elif fallback is not None:
        print(f"[VibraRover] Mode auto : {fallback} La simulation continue sans le modele INT8.", flush=True)
        mode_label = "MODE DEMO AUTO  /  TERRAIN SIMULE  /  INT8 NON DISPONIBLE"
    else:
        mode_label = "MODE DECISIONS  /  CLASSES ET IMU SIMULEES"
    print(f"[VibraRover] {mode_label}", flush=True)

    log_dir = Path(os.environ.get("VIBRAROVER_LOG_DIR", project / "logs"))
    log_dir.mkdir(parents=True, exist_ok=True)
    auto_exit = os.environ.get("VIBRAROVER_TEST") == "1"
    rng = Random(42)
    samples = deque(maxlen=WINDOW_SAMPLES)
    labels = deque(maxlen=WINDOW_SAMPLES)
    odom = Odometry()
    compact_round_course = ("--compact-round-course" in sys.argv[1:]
                            or robot.getFromDef("SOL_TROU_CIRCULAIRE") is not None)
    navigation = MappedNavigator() if compact_round_course else Navigator()
    self_node = robot.getSelf() if compact_round_course else None
    self_id = self_node.getId() if self_node is not None else None
    mapped_pose = None
    mapped_reasons = set()
    minimum_wall_gap = float("inf")
    false_hole_readings = 0
    expect_blocked = os.environ.get("VIBRAROVER_TEST_NO_ROUTE") == "1"
    next_scan = 0.0
    closest_hole_gap = float("inf")
    closest_hole_pose = None
    blocked_clearance_pose = None
    previous_encoders = None
    predicted = None
    previous_predicted = None
    previous_state = None
    previous_hazard = None
    finished_at = None
    image_path = os.environ.get("VIBRAROVER_TEST_SCREENSHOT")
    captured = False
    collision = False
    hole_detected = False
    expect_both = os.environ.get("VIBRAROVER_TEST_COMBINED") == "1"
    expect_hole = expect_both or os.environ.get("VIBRAROVER_TEST_HOLE") == "1"
    block_detected = False
    step_number = 0
    with ((log_dir / "events.csv").open("w", newline="", encoding="utf-8") as event_file,
          (log_dir / "imu_synthetic.csv").open("w", newline="", encoding="utf-8") as imu_file,
          (log_dir / "rugosites.csv").open("w", newline="", encoding="utf-8") as rough_file):
        events, imu, rough = map(csv.writer, (event_file, imu_file, rough_file))
        events.writerow(["t_s", "surface_simulee", "classe_decision", "etat", "phase", "cote",
                         "gauche_rad_s", "droite_rad_s", "led", "avant_m", "gauche_m", "droite_m",
                         "x_estime_m", "y_estime_m", "x_webots_m", "y_webots_m", "mode",
                         "sol_avant_m", "classe_danger", "danger_contourne", "passage_etroit"])
        imu.writerow(["run_id", "t_ms", "ax", "ay", "az", "wheel_speed_mps", "label"])
        rough.writerow(["t_s", "x_estime_m", "y_estime_m", "mode"])
        rough_file.flush()
        while robot.step(step) != -1:
            step_number += 1
            t = robot.getTime()
            x, y, _ = gps.getValues()
            positions = [sensor.getValue() for sensor in encoders]
            yaw_rate = gyroscope.getValues()[2]
            if not all(isfinite(value) for value in [x, y, yaw_rate, *positions]):
                for motor in motors:
                    motor.setVelocity(0.0)
                continue
            speed = 0.0 if previous_encoders is None else odom.update(
                positions[0] - previous_encoders[0], positions[1] - previous_encoders[1],
                step / 1000.0, yaw_rate=yaw_rate
            )
            previous_encoders = positions
            true_surface = surface_at(x, y)
            sample = synthetic_sample(true_surface, step_number, speed, rng)
            samples.append(sample)
            labels.append(true_surface)
            imu.writerow(["webots-synthetic", round(t * 1000), *sample, true_surface])

            if len(samples) == WINDOW_SAMPLES and step_number % STRIDE_SAMPLES == 0:
                features = featurize(samples)
                if model is None:
                    predicted = labels[-1] if len(set(labels)) == 1 else "autre"
                else:
                    predicted = model.predict(features)

            front, left, right = [sensor.getValue() for sensor in ranges]
            ground_values = [sensor.getValue() for sensor in ground_rays]
            ground = max(ground_values) if all(isfinite(d) for d in ground_values) else float("nan")
            orientation = None
            if self_node is not None:
                if t >= next_scan:
                    course = read_course_layout(robot, self_id)
                    if course != navigation.hazards:
                        print(f"[VibraRover] Carte Webots: {len(course)} dangers physiques.", flush=True)
                    navigation.update_layout(course)
                    next_scan = t + 0.50
                orientation = self_node.getOrientation()
                mapped_pose = (x, y, atan2(orientation[3], orientation[0]))
                decision = navigation.update(predicted, mapped_pose, front, ground_values, t)
            else:
                decision = navigation.update(predicted, odom, front, left, right, t, ground)
            hazard = decision.active or decision.detected
            for motor, velocity in zip(motors, (decision.left, decision.right)):
                motor.setVelocity(velocity)
            led.set(int(decision.led))

            if decision.state != previous_state or predicted != previous_predicted or hazard != previous_hazard:
                events.writerow([f"{t:.2f}", true_surface, predicted or "init", decision.state,
                                 decision.phase, navigation.side, f"{decision.left:.3f}", f"{decision.right:.3f}",
                                 int(decision.led), f"{front:.3f}", f"{left:.3f}", f"{right:.3f}",
                                 f"{odom.x:.3f}", f"{odom.y:.3f}", f"{x:.3f}", f"{y:.3f}", mode,
                                 f"{ground:.3f}", decision.detected, decision.active or "",
                                 int(getattr(navigation, "narrow", False))])
                event_file.flush()
                imu_file.flush()
                if decision.state != previous_state or hazard != previous_hazard or decision.phase in ("suivi", "arrivee"):
                    print(f"[VibraRover] {t:5.2f}s | {predicted or 'init':7s} | {decision.state}"
                          f" | arbre={decision.detected if mapped_pose else hazard}"
                          f" | LED={int(decision.led)} | avant={front:.3f}m | sol={ground:.3f}m"
                          f" | x_enc={odom.x:.3f}m | y_enc={odom.y:.3f}m", flush=True)
                if decision.led and previous_predicted != "rugueux":
                    rough.writerow([f"{t:.2f}", f"{odom.x:.3f}", f"{odom.y:.3f}", mode])
                    rough_file.flush()
                previous_predicted, previous_state, previous_hazard = predicted, decision.state, hazard
            if step_number % 10 == 0:
                overlay(robot, mode_label, predicted, decision, front, ground, odom, mapped_pose)

            if auto_exit:
                if mapped_pose:
                    if decision.active:
                        mapped_reasons.add(decision.active)
                    if decision.detected == "TROU" and not any(
                        h.kind == "TROU" and h.distance(x,y) < .40 for h in navigation.hazards
                    ):
                        false_hole_readings += 1
                    for h in navigation.hazards:
                        if h.kind == "TROU" and abs(x-h.x)<.60:
                            gap = max(distance_to_footprint(x,y,orientation,h.x,h.y)-h.a,
                                      h.distance(x,y)-ROVER_COLLISION_RADIUS)
                            if gap < closest_hole_gap:
                                closest_hole_gap=gap
                                closest_hole_pose=(round(t,3),round(x,4),round(y,4))
                            collision |= gap < .006
                        elif h.kind == "OBSTACLE":
                            gap = h.distance(x,y)-ROVER_COLLISION_RADIUS
                            minimum_wall_gap=min(minimum_wall_gap,gap)
                            if gap < 0:
                                collision=True
                                blocked_clearance_pose=(round(t,3),round(x,4),round(y,4))
                else:
                    if expect_hole:
                        collision |= 1.45 <= x <= 1.95 and abs(y) < 0.405
                        hole_detected |= hazard == "TROU"
                    else:
                        collision |= 1.47 <= x <= 1.84 and abs(y) < 0.44
                    if expect_both:
                        collision |= -0.95 <= x <= -0.57 and abs(y) < 0.44
                        block_detected |= hazard == "OBSTACLE"
                if image_path and not captured and decision.phase == "depasse" and 1.62 <= x <= 1.72:
                    robot.exportImage(image_path, 90)
                    captured = True
                if decision.phase in TERMINAL:
                    finished_at = t if finished_at is None else finished_at
                else:
                    finished_at = None
                if t > 120 or (finished_at is not None and t - finished_at >= (2.0 if mapped_pose else 0.55)):
                    success = (decision.phase == "arrivee" and navigation.completed_detours > 0
                               and x > 2.60 and abs(y) < 0.14 and abs(speed) < 0.01 and not collision
                               and (not expect_hole or hole_detected)
                               and (not expect_both or (block_detected and navigation.completed_detours == 2)))
                    if mapped_pose:
                        success = (not collision and abs(speed)<.01 and false_hole_readings==0 and
                                   (decision.phase=="bloque" if expect_blocked else
                                    (decision.phase=="arrivee" and x>2.64 and abs(y)<.10
                                     and (not expect_both or {"OBSTACLE","TROU"} <= mapped_reasons))))
                        summary = (f"result={success} hole_gap_m={closest_hole_gap:.4f} wall_gap_m={minimum_wall_gap:.4f} "
                                   f"hole_pose={closest_hole_pose} block_pose={blocked_clearance_pose} "
                                   f"collision={collision} false_holes={false_hole_readings} "
                                   f"detours={navigation.completed_detours} reasons={sorted(mapped_reasons)} "
                                   f"phase={decision.phase} speed={speed:.6f} x={x:.4f} y={y:.4f}")
                        (log_dir / "clearance_test.txt").write_text(summary + "\n", encoding="utf-8")
                    robot.simulationQuit(0 if success else 1)
                    return


if __name__ == "__main__":
    run()
