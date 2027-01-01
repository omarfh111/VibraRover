"""Geometry and photometry for the actual image, before any dashboard padding."""
import cv2
import numpy as np

from vision import Detection, Detector, _kernel, _overlap_fraction


def resize_image(frame):
    h, w = frame.shape[:2]
    scale = min(640 / w, 480 / h, 1)
    return cv2.resize(frame, (max(1, round(w * scale)), max(1, round(h * scale))),
                      interpolation=cv2.INTER_AREA)


def ground_margins(frame):
    """Contiguous underlit columns on either edge, in original image pixels."""
    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame[int(.46*h):], cv2.COLOR_BGR2GRAY)
    dark = cv2.inRange(gray, 0, 72)
    columns = cv2.reduce(dark, 0, cv2.REDUCE_AVG, dtype=cv2.CV_32F)
    # Bridge isolated reflections or compression noise within a border.
    radius = max(2, round(.008*w))
    columns = cv2.morphologyEx(columns, cv2.MORPH_CLOSE, np.ones((1, 2*radius+1), np.uint8))
    exposed = np.flatnonzero(columns[0] < .70*255)
    if not exposed.size:
        return w//2, w-w//2
    return int(exposed[0]), int(w-1-exposed[-1])


def _contrast(gray, contour, box):
    """Compare with a ring restricted to visible pixels, including at the edge."""
    x, y, w, h = box
    pad = max(4, min(14, round(min(w, h) * .14)))
    left, top = max(0, x - pad), max(0, y - pad)
    patch = gray[top:y+h+pad, left:x+w+pad]
    mask = np.zeros_like(patch)
    cv2.drawContours(mask, [contour - (left, top)], -1, 255, cv2.FILLED)
    ring = cv2.subtract(cv2.dilate(mask, _kernel(2*pad+1)), mask)
    if cv2.countNonZero(ring) < 24:
        return 0
    inside = cv2.mean(patch, mask=mask)[0]
    outside = patch[ring != 0]
    # A single bright neighbour (paint, horizon) must not dominate the mean.
    if np.count_nonzero(outside > inside+16) < .72*outside.size:
        return 0
    return outside.mean() - inside


def _straight_strip(contour, box):
    """A thin straight boundary lacks the arch of a clipped opening."""
    x, y, w, h = box
    mask = np.zeros((h, w), np.uint8)
    cv2.drawContours(mask, [contour - (x, y)], -1, 1, cv2.FILLED)
    top = np.argmax(mask, axis=0)
    # A linear slope cancels when comparing the middle to both ends.
    n = max(1, w // 6)
    ends = (top[:n].mean() + top[-n:].mean()) / 2
    return ends - top[w//2-n:w//2+n].mean() < max(1.5, .22*h)


def _visible_side_rim(contour, size, shape, box):
    """A sizeable curved boundary can mark the occupied side of the path."""
    height, width = shape
    _, y, _, h = box
    if y+h >= .86*height or size < .012*width*height:
        return False
    # Ignore tiny deviations along straight screen edges and angular shadows.
    perimeter = cv2.arcLength(contour, True)
    return len(cv2.approxPolyDP(contour, .015*perimeter, True)) >= 5


def openings(gray, levels=range(32, 177, 16), *, adaptive=False):
    """Require compact, locally dark contours. Clipping relaxes shape, not contrast."""
    height, width = gray.shape
    area = width * height
    candidates = []
    # Different exposures of the same opening must not count as multiple hazards.
    for level in levels:
        mask = cv2.inRange(gray, 0, level)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, _kernel(9 if adaptive else 5))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, _kernel(7 if adaptive else 3))
        for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            box = cv2.boundingRect(c)
            x, y, w, h = box
            if y+h/2 < .48*height or y <= 1 or w < .025*width or h < 3:
                continue
            bottom = y+h >= height-2
            side = x <= 1 or x+w >= width-1
            size = cv2.contourArea(c)
            fill = size / (w*h)
            if adaptive and (size < .012*area or fill > .88):
                continue
            # Borders, walls, long seams and merged backgrounds are not closed rims.
            if size > .42*area or (side and h > .72*height) or w > .93*width:
                continue
            if side and w < .10*width:
                continue
            if bottom:
                if side and h > .55*height:
                    continue  # a tall corner has too little visible perimeter
                if w < width*.055 or size < max(28, .00035*area) or not .40 <= fill <= .93 or w/h < .38:
                    continue
            elif (size < max(60, .00040*area) or not .52 <= fill <= .90
                  or not .6 <= w/h <= 3.5):
                continue
            hull = cv2.contourArea(cv2.convexHull(c))
            if size < (.79 if bottom else .86)*hull:
                continue
            contrast = _contrast(gray, c, box)
            if contrast < (24 if bottom else 30):
                continue
            if adaptive and contrast < 42:
                continue
            if bottom and h < .035*height and w > 8*h and _straight_strip(c, box):
                item = Detection("unknown", box, "Limite basse incertaine")
            elif side and _visible_side_rim(c, size, gray.shape, box):
                item = Detection("rim", box, "Rebord lateral")
            elif side:
                item = Detection("unknown", box, "Bord lateral incertain")
            else:
                item = Detection("hole", box, "Trou au bord" if bottom else "Trou possible")
            candidates.append((contrast, item))

    result = []
    for _, item in sorted(candidates, key=lambda pair: pair[0], reverse=True):
        if not any(_overlap_fraction(item.bbox, old.bbox) > .55 for old in result):
            result.append(item)
    return result


def _scene_openings(frame, gray):
    """Use colour brightness to recover incomplete rims on saturated surfaces."""
    items = openings(gray)
    b, g, r = cv2.split(frame)
    peak = cv2.max(cv2.max(b, g), r)
    lift = cv2.subtract(peak, gray)
    if cv2.countNonZero(cv2.inRange(lift, 35, 255)) < .03*gray.size:
        return items
    # Equal channels leave neutral pixels unchanged. A stronger rim can close
    # around an unevenly illuminated interior without lowering shape thresholds.
    signal = cv2.medianBlur(cv2.addWeighted(gray, .5, peak, .5, 0), 3)
    # Bright interiors can merge into the surrounding surface at a fixed
    # greyscale threshold. Sample the range between the ground's Otsu split
    # and its bright mode, keeping the more selective shape checks above.
    value = cv2.medianBlur(peak, 5)
    ground = value[value.shape[0]//3:]
    split, bright = cv2.threshold(ground, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    span = cv2.mean(ground, mask=bright)[0] - split
    extra = []
    if span >= 24:
        levels = {round(split + fraction*span) for fraction in (0, .2, .4, .6)}
        extra = openings(value, sorted(levels), adaptive=True)
    for candidate in extra + openings(signal):
        x, y, w, h = candidate.bbox
        pad = max(3, min(w, h)//6)
        local = lift[max(0,y-pad):y+h+pad, max(0,x-pad):x+w+pad]
        if cv2.countNonZero(cv2.inRange(local, 35, 255)) < .12*local.size:
            continue
        # A tiny dark fragment must not hide a reconstructed opening.
        matches = [d for d in items if _overlap_fraction(candidate.bbox, d.bbox) > .55]
        if any(d.bbox[2]*d.bbox[3] >= .75*w*h for d in matches):
            continue
        items = [d for d in items if d not in matches]
        items.append(candidate)
    return items


def _large_foreground(frame):
    """Find tall, solid coloured objects even if both vertical ends are clipped."""
    height, width = frame.shape[:2]
    b, g, r = cv2.split(frame)
    chroma = cv2.subtract(cv2.max(cv2.max(b, g), r), cv2.min(cv2.min(b, g), r))
    level, _ = cv2.threshold(chroma, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.inRange(chroma, max(60, int(level)+1), 255)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, _kernel(5))
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = box = cv2.boundingRect(contour)
        if (h < .50*height or y+h < .65*height or w < .10*width or w > .93*width
                or h < .65*w or cv2.contourArea(contour) < .68*w*h):
            continue
        yield Detection("obstacle", box, "Obstacle vertical")


class MobileDetector(Detector):
    """Live pipeline. The legacy replay and training benchmarks stay independent."""

    object_threshold = .30

    def detect_mobile(self, frame, *, margins=None):
        gray = cv2.medianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 3)
        items = _scene_openings(frame, gray)
        height, width = gray.shape
        if self.model is not None:
            for obj in self._recognize_objects(frame):
                x, y, w, h = obj.bbox
                if obj.score < self.object_threshold or y+h < height*.48 or w*h < .002*width*height:
                    continue
                if obj.score < .50:
                    # Weak COCO evidence must occupy a meaningful part of the path.
                    if y+h < .60*height or w*h < .015*width*height or min(w,h) < .06*min(width,height):
                        continue
                    obj = Detection("obstacle", obj.bbox, "Obstacle possible", obj.score)
                elif obj.score < .65 or (y+h >= height-1 and h < .10*height):
                    # Keep the entire obstacle for planning. A cropped sliver or
                    # modest class score does not justify a specific object name.
                    obj = Detection("obstacle", obj.bbox, "Obstacle possible", obj.score)
                items.append(obj)
        for obj in _large_foreground(frame):
            if not any(d.kind == "obstacle" and _overlap_fraction(obj.bbox, d.bbox) > .70
                       and d.bbox[2]*d.bbox[3] >= .8*obj.bbox[2]*obj.bbox[3] for d in items):
                items.append(obj)
        # Ignore only small colour fragments contained in excluded dark bands.
        # The bands themselves never contribute to steering clearance.
        left, right = ground_margins(frame) if margins is None else margins
        for obj in self._find_colored_obstacles(frame):
            x, y, w, h = obj.bbox
            if y+h < .55*height or min(w, h) < .055*min(width, height):
                continue
            exposed = max(0, min(x+w, width-right) - max(x, left))
            if w < .12*width and exposed < .25*w:
                continue
            if not any(_overlap_fraction(obj.bbox, d.bbox) > .45 for d in items):
                items.append(obj)
        return items
