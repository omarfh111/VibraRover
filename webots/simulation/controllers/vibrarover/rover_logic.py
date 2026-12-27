"""Geometry, surface speed and odometry shared by the controller and tests."""
from dataclasses import dataclass
from math import cos, sin

NORMAL_RAD_S = 5.5
REDUCED_RAD_S = 2.8
WHEEL_RADIUS_M = 0.038
TRACK_WIDTH_M = 0.178
FINISH_X_M = 4.70  # Distance from the starting pose, before the end of this world.


def terrain_speed(surface):
    if surface == "lisse":
        return "VITESSE NORMALE", NORMAL_RAD_S
    if surface is None:
        return "INIT FENETRE", REDUCED_RAD_S
    return "VITESSE REDUITE", REDUCED_RAD_S


def surface_at(global_x, global_y=0.0):
    """World-zone ground truth, used only for synthetic input generation."""
    if abs(global_y) > 0.51:
        return "autre"
    if global_x < -1.12 or global_x >= 2.26:
        return "lisse"
    if global_x < -0.42 or global_x >= 0.52:
        return "rugueux"
    return "souple"


@dataclass
class Odometry:
    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0

    def update(self, left_delta_rad, right_delta_rad, dt_s, yaw_rate=None):
        left = WHEEL_RADIUS_M * left_delta_rad
        right = WHEEL_RADIUS_M * right_delta_rad
        distance = (left + right) / 2.0
        turn = (right - left) / TRACK_WIDTH_M if yaw_rate is None else yaw_rate * dt_s
        heading = self.yaw + turn / 2.0
        self.x += distance * cos(heading)
        self.y += distance * sin(heading)
        self.yaw += turn
        return distance / dt_s
