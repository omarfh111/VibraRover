"""Local, odometry-based detour for the Webots test track."""
from collections import deque
from dataclasses import dataclass
from math import atan2, hypot, isfinite, pi

from hazard_tree import predict_hazard
from rover_logic import FINISH_X_M, terrain_speed

DOWN_SENSOR_X_M = 0.225
GUARD_M = 0.18
POINT_TOL_M = 0.033
TERMINAL = {"arrivee", "bloque"}


def clamp(value, low, high):
    return min(high, max(low, value))


def angular_error(target, actual):
    return (target - actual + pi) % (2 * pi) - pi


@dataclass(frozen=True)
class Motion:
    state: str
    phase: str
    left: float
    right: float
    led: bool
    detected: str
    active: str | None


@dataclass(frozen=True)
class Waypoint:
    phase: str
    x: float
    y: float


@dataclass(frozen=True)
class DetourGeometry:
    block_offset_m: float = 0.66
    block_pass_m: float = 0.48
    hole_offset_m: float = 0.66
    hole_pass_m: float = 0.48
    hole_return_lead_m: float = 0.0

    def for_hazard(self, hazard):
        if hazard == "TROU":
            return self.hole_offset_m, self.hole_pass_m, self.hole_return_lead_m
        return self.block_offset_m, self.block_pass_m, 0.0


DEFAULT_GEOMETRY = DetourGeometry()
# The round-hole course has a 0.72 m wide block and a 0.38 m diameter hole.
# These offsets include room for the rover's wheels on the chosen side.
COMPACT_ROUND_COURSE = DetourGeometry(
    block_offset_m=0.52, block_pass_m=0.38, hole_offset_m=0.37,
    hole_return_lead_m=0.09,  # Rejoin diagonally to keep the turning wheels clear of the rim.
)


class Navigator:
    """Go around a detected obstacle. If the first detour is blocked, retrace it
    and try the other side. Keep the obstacle response independent of the ML class.
    """

    def __init__(self, geometry=DEFAULT_GEOMETRY):
        self.geometry = geometry
        self.phase = "suivi"
        self.entry = None
        self.side = 0
        self.attempted = set()
        self.pending = deque()
        self.footsteps = []
        self.obstacle_edge_x = 0.0
        self.deadline = 0.0
        self.aligned = False
        self.completed_detours = 0
        self.detected = "LIBRE"
        self.active = None

    def _motion(self, surface, state, left=0.0, right=0.0):
        return Motion(state, self.phase, left, right, surface == "rugueux", self.detected, self.active)

    def _set_route(self, points, deadline):
        self.pending = deque(points)
        self.phase = self.pending[0].phase
        self.deadline = deadline
        self.aligned = False

    def _try_side(self, side, now):
        self.side = side
        self.attempted.add(side)
        entry_x, entry_y = self.entry
        offset, pass_distance, return_lead = self.geometry.for_hazard(self.active)
        detour_y = entry_y + side * offset
        exit_x = min(self.obstacle_edge_x + pass_distance, FINISH_X_M - 0.25)
        self.footsteps = [self.entry]
        self._set_route(
            [Waypoint("decale", entry_x, detour_y),
             Waypoint("depasse", exit_x, detour_y),
             Waypoint("retour", min(exit_x + return_lead, FINISH_X_M - 0.16), entry_y)],
            now + 32.0,
        )

    def _start(self, odom, front, left, right, now):
        self.entry = (odom.x, odom.y)
        self.active = self.detected
        self.obstacle_edge_x = odom.x + (DOWN_SENSOR_X_M if self.active == "TROU" else 0.106 + front)
        self.attempted.clear()
        self._try_side(1 if left >= right - 0.025 else -1, now)

    def _recover(self, odom, now):
        if self.phase == "retente" or len(self.attempted) >= 2:
            self.phase = "bloque"
            return
        route = [Waypoint("retente", x, y) for x, y in reversed(self.footsteps)
                 if hypot(odom.x - x, odom.y - y) >= POINT_TOL_M]
        if route:
            self._set_route(route, now + 36.0)
        else:
            self._try_side(-self.side, now)

    def _advance_route(self, odom, left, right, now):
        target = self.pending[0]
        if target.phase == "depasse" and (right if self.side > 0 else left) < 0.40:
            # The side beam still sees the obstacle. Extend forward if there is room.
            return_lead = self.pending[1].x - target.x
            if target.x + 0.19 + return_lead >= FINISH_X_M - 0.10:
                self._recover(odom, now)
                return
            self.footsteps.append((target.x, target.y))
            self.pending = deque([Waypoint("depasse", target.x + 0.19, target.y),
                                  Waypoint("retour", target.x + 0.19 + return_lead, self.entry[1])])
            return
        self.pending.popleft()
        if target.phase != "retente":
            self.footsteps.append((target.x, target.y))
        self.aligned = False
        if self.pending:
            self.phase = self.pending[0].phase
        elif target.phase == "retente":
            self._try_side(-self.side, now)
        else:
            self.phase = "reprise"
            self.completed_detours += 1

    def update(self, surface, odom, front, left, right, now, ground=0.08):
        if self.phase == "arrivee":
            return self._motion(surface, "PARCOURS TERMINE")
        if self.phase == "bloque":
            return self._motion(surface, "AUCUN PASSAGE LIBRE")
        if not all(isfinite(d) and d >= 0 for d in (front, left, right, ground)):
            self.detected = "INCONNU"
            return self._motion(surface, "CAPTEUR INDISPONIBLE")
        self.detected = predict_hazard(round(front * 1000), round(ground * 1000))
        if self.phase == "reprise":
            error = angular_error(0.0, odom.yaw)
            if abs(error) > 0.12:
                steer = clamp(5.0 * error, -3.8, 3.8)
                return self._motion(surface, "REPRISE DU TRAJET", -steer, steer)
            self.phase = "suivi"
            self.active = None
        if self.phase == "suivi":
            if odom.x >= FINISH_X_M:
                self.phase = "arrivee"
                return self._motion(surface, "PARCOURS TERMINE")
            if self.detected == "LIBRE" and front > GUARD_M:
                state, speed = terrain_speed(surface)
                error = angular_error(clamp(-0.85 * odom.y, -0.20, 0.20), odom.yaw)
                steer = clamp(3.0 * error, -1.6, 1.6)
                return self._motion(surface, state, speed - steer, speed + steer)
            self._start(odom, front, left, right, now)
        if now > self.deadline:
            self._recover(odom, now)

        for _ in range(5):
            if self.phase == "bloque":
                return self._motion(surface, "AUCUN PASSAGE LIBRE")
            if self.phase == "reprise":
                return self.update(surface, odom, front, left, right, now, ground)
            target = self.pending[0]
            dx, dy = target.x - odom.x, target.y - odom.y
            distance = hypot(dx, dy)
            if distance <= POINT_TOL_M:
                self._advance_route(odom, left, right, now)
                continue

            heading_error = angular_error(atan2(dy, dx), odom.yaw)
            if abs(heading_error) < 0.14:
                self.aligned = True
            elif abs(heading_error) > 0.39:
                self.aligned = False
            name = {
                "decale": "CONTOURNEMENT GAUCHE" if self.side > 0 else "CONTOURNEMENT DROITE",
                "depasse": "DEPASSEMENT " + (self.active or "OBSTACLE"),
                "retour": "RETOUR SUR LA PISTE",
                "retente": "PASSAGE BLOQUE - AUTRE COTE",
            }[self.phase]
            if not self.aligned:
                steer = clamp(5.0 * heading_error, -4.6, 4.6)
                return self._motion(surface, name, -steer, steer)
            if front <= GUARD_M or self.detected == "TROU":
                self._recover(odom, now)
                continue

            speed = clamp(15.0 * distance, 1.25, 4.4)
            steer = clamp(4.0 * heading_error, -1.7, 1.7)
            return self._motion(surface, name, speed - steer, speed + steer)
        return self._motion(surface, "REPLANIFICATION")
