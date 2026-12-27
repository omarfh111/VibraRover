"""Image-based steering suggestions for the VibraRover PC preview."""

from dataclasses import dataclass


ZONES = ((0.00, 0.35), (0.35, 0.65), (0.65, 1.00))
ACTIONS = ("LEFT", "STRAIGHT", "RIGHT")
BLOCKED_AT = 0.20
CONFIRM_FRAMES = 3


def occupied_fraction(intervals, zone):
    """Measure the union of obstacle widths inside one zone."""
    left, right = zone
    covered = 0.0
    edge = left
    for start, end in intervals:
        start, end = max(start, edge), min(end, right)
        if end > start:
            covered += end - start
            edge = end
    return covered / (right - left)


@dataclass(frozen=True)
class Decision:
    action: str
    coverage: tuple[float, float, float]


class DirectionPolicy:
    def __init__(self, near_zone=0.62):
        self.near_zone = near_zone
        self.action = "STOP"
        self.candidate = "STOP"
        self.candidate_frames = 0

    def update(self, boxes):
        """Read normalized XYXY boxes after the detector's confidence filter."""
        intervals = sorted(
            (left, right) for left, _, right, bottom in boxes
            if bottom >= self.near_zone and right > left
        )
        left, center, right = (occupied_fraction(intervals, zone) for zone in ZONES)
        coverage = (left, center, right)
        if center < BLOCKED_AT:
            candidate = "STRAIGHT"
        elif left >= BLOCKED_AT and right >= BLOCKED_AT:
            candidate = "STOP"
        elif abs(left - right) < 0.01 and left < BLOCKED_AT and right < BLOCKED_AT:
            candidate = self.action if self.action in ("LEFT", "RIGHT") else "RIGHT"
        else:
            candidate = "LEFT" if left < right else "RIGHT"

        current_blocked = self.action != "STOP" and coverage[ACTIONS.index(self.action)] >= BLOCKED_AT
        if candidate == "STOP" or current_blocked:
            self.action = "STOP"

        if candidate == self.candidate:
            self.candidate_frames += 1
        else:
            self.candidate = candidate
            self.candidate_frames = 1
        if self.candidate_frames >= CONFIRM_FRAMES:
            self.action = candidate
        return Decision(self.action, coverage)
