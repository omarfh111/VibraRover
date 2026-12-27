"""Conservative image-space steering for simulated motors only."""
from collections import deque
from dataclasses import dataclass
import cv2

STOP, LEFT, RIGHT, FORWARD = "STOP", "GAUCHE", "DROITE", "AVANCE"
CLEAR, BLOCKED, UNKNOWN = "LIBRE", "BLOQUE", "INCONNU"
MAX_AGE = .5
LANE = .30
SIDE_CLEAR_SECONDS = 1.0


@dataclass(frozen=True)
class Motion:
    action: str = STOP
    left: int = 0
    right: int = 0
    reason: str = "ATTENTE IMAGE"
    lanes: tuple = (UNKNOWN, UNKNOWN)


def visibility(frame, margins=(0, 0)):
    """Do not route through black, clipped or heavily obscured ground."""
    h, w = frame.shape[:2]
    region = cv2.cvtColor(frame[int(.46*h):], cv2.COLOR_BGR2GRAY)
    left, right = margins
    if (min(region.shape) < 8 or w-left-right < .5*w
            or cv2.meanStdDev(region[:, left:w-right])[1][0, 0] < 3):
        # A capped lens can be mid-grey after auto-exposure.
        return False, False, False
    lane = round(w*LANE)
    limits = ((left, left+lane), (lane, w-lane), (w-right-lane, w-right))
    result = []
    for i, (x1, x2) in enumerate(limits):
        if x1 < left or x2 > w-right or (i != 1 and x1 < w/2 < x2):
            result.append(False)
            continue
        band = region[:, x1:x2]
        usable = cv2.countNonZero(cv2.inRange(band, 12, 245))
        dark = cv2.countNonZero(cv2.inRange(band, 0, 35))
        near = band[-max(2, h//12):]
        floor = cv2.countNonZero(cv2.inRange(near, 24, 245))
        result.append(usable > .55*band.size and dark < .65*band.size and floor > .60*near.size)
    return tuple(result)


def clearance(items, shape, visible, margins=(0, 0)):
    """Reserve the outer lane plus a margin that grows nearer the wheels."""
    height, width = shape[:2]
    gaps = [1.-m/width for m in margins]
    lanes = [CLEAR if visible[i] else UNKNOWN for i in (0, 2)]
    edge = False
    danger = not visible[1]
    for item in items:
        x, y, w, h = item.bbox
        bottom = (y+h)/height
        left, right = x/width, (x+w)/width
        margin = .035 + .065*max(0., (bottom-.5)*2)
        if item.kind in ("hole", "rim", "unknown") and bottom >= .86:
            edge = True
            # A turn sweeps the inner front corner through the near centre.
            if (left < .57 and right > .43) or h/height < .035:
                danger = True
        if item.kind == "unknown" and left < .6 and right > .4:
            danger = True
        for i, gap in enumerate((left, 1-right)):
            gaps[i] = min(gaps[i], gap-margin-margins[i]/width)
            if gaps[i] < LANE:
                if item.kind != "unknown":
                    lanes[i] = BLOCKED
                elif lanes[i] != BLOCKED:
                    lanes[i] = UNKNOWN
    return tuple(lanes), gaps, edge, danger


def _same_position(a, b, threshold=.4):
    """Match an obstacle across frames without relying on a COCO class."""
    x, y, w, h = a
    u, v, s, t = b
    overlap = max(0, min(x+w, u+s)-max(x, u)) * max(0, min(y+h, v+t)-max(y, v))
    return overlap >= threshold*(w*h + s*t - overlap)


def _matches(current, previous):
    if current.kind != previous.kind:
        return False
    # Cropped openings change shape faster than a rigid object.
    return _same_position(current.bbox, previous.bbox, .25 if current.kind == "hole" else .4)


class Planner:
    def __init__(self):
        self.locked = False
        self.recent_hazard = False
        self.last = None
        self.reset()

    def reset(self):
        # A disconnect, pause or emergency never acknowledges a lost opening.
        self.target = STOP
        self.count = self.empty = 0
        self.previous_turn = None
        self.history = deque(maxlen=2)
        self.clear_since = None
        self.motion = Motion()

    def confirm(self, now):
        if (self.locked and self.empty >= 5 and self.last is not None
                and 0 <= now-self.last <= MAX_AGE):
            self.locked = False
            self.recent_hazard = False
            self.reset()
            return True
        return False

    def stop(self, reason):
        self.reset()
        self.motion = Motion(reason=reason)
        return self.motion

    def decide(self, base, stamp, now, items, shape, visible, emergency=False, *, margins=(0, 0)):
        if emergency:
            return self.stop("ARRET URGENCE")
        if stamp is None or not 0 <= now-stamp <= MAX_AGE:
            return self.stop("IMAGE PERIMEE")
        lanes, gaps, edge, danger = clearance(items, shape, visible, margins)
        # Losing a central hazard is not proof that the route is open. Keep
        # this veto across camera resets, including during sensor warm-up.
        width = shape[1]
        self.locked |= edge or any(x < .65*width and x+w > .35*width
                                   for x, _, w, _ in (d.bbox for d in items))
        if items:
            self.recent_hazard = True
            self.clear_since = None
            self.empty = 0
        if base.pwm <= 0:
            return self.stop(base.reason)
        if self.last is not None:
            if stamp < self.last:
                return self.stop("IMAGE HORS ORDRE")
            if stamp == self.last:
                return self.motion
            if stamp-self.last > MAX_AGE:
                self.reset()
        self.last = stamp
        # Repeated dashboard ticks never age a track. Previous positions can
        # veto a turn, but only a current detection can authorize one.
        previous = self.history[-1] if self.history else ()
        if any(not any(_matches(d, old) for old in previous) for d in items):
            self.count = 0
        lost = [old for group in self.history for old in group
                if not any(_matches(d, old) for d in items)]
        self.history.append(tuple(items))
        self.empty = self.empty+1 if not items and all(visible) else 0
        if not self.empty:
            self.clear_since = None
        elif self.clear_since is None:
            self.clear_since = stamp
        reason = None
        if danger:
            reason = "DANGER PROCHE" if edge else "CENTRE INCERTAIN"
        elif CLEAR not in lanes:
            reason = "PASSAGE BLOQUE" if UNKNOWN not in lanes else "PASSAGE INCERTAIN"
        elif not items and self.locked:
            reason = "VERIFIER LA VOIE"
            lanes = (UNKNOWN, UNKNOWN)
        elif not items and UNKNOWN in lanes:
            reason = "VISION INCOMPLETE"
        elif items and all(d.kind == "unknown" for d in items):
            reason = "PASSAGE INCERTAIN"
        if lost:
            old_lanes, _, _, old_danger = clearance(lost, shape, visible, margins)
            guarded = tuple(UNKNOWN if lane == CLEAR and (old_danger or old != CLEAR) else lane
                            for lane, old in zip(lanes, old_lanes))
        else:
            guarded = lanes
        if reason:
            self.target, self.count = STOP, 0
            self.motion = Motion(reason=reason, lanes=guarded)
            return self.motion

        if not items:
            target = FORWARD
        elif lanes[0] != CLEAR:
            target = RIGHT
        elif lanes[1] != CLEAR:
            target = LEFT
        elif self.previous_turn and abs(gaps[0]-gaps[1]) < .10:
            target = self.previous_turn
        else:
            target = LEFT if gaps[0] > gaps[1] else RIGHT

        self.count = self.count+1 if target == self.target else 1
        self.target = target
        needed = 5 if target == FORWARD else 3
        if lost and (target == FORWARD or guarded[0 if target == LEFT else 1] != CLEAR):
            self.motion = Motion(reason="DANGER NON REVU", lanes=guarded)
        elif self.count < needed:
            self.motion = Motion(reason=f"CONFIRMATION {self.count}/{needed}", lanes=guarded)
        elif target == FORWARD and self.recent_hazard and stamp-self.clear_since < SIDE_CLEAR_SECONDS:
            self.motion = Motion(reason="VERIFICATION VOIE", lanes=lanes)
        elif target == FORWARD:
            self.recent_hazard = False
            self.previous_turn = None
            self.motion = Motion(target, base.pwm, base.pwm, base.reason, lanes)
        else:
            self.previous_turn = target
            speed = min(base.pwm, 85)
            left, right = (0, speed) if target == LEFT else (speed, 0)
            self.motion = Motion(target, left, right, "CONTOURNEMENT", guarded)
        return self.motion
