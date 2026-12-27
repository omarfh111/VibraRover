"""OpenCV view. All boxes are projected from the unpadded source image."""
import cv2
import numpy as np

from steering import lane_intervals, LEFT, RIGHT, STOP, CLEAR, BLOCKED

INK = (32, 22, 15)
PANEL = (51, 37, 26)
WHITE = (249, 244, 231)
MUTED = (188, 171, 147)
GREEN = (163, 225, 84)
RED = (116, 110, 255)
AMBER = (87, 203, 255)
CYAN = (248, 198, 74)


def label(canvas, text, x, y, size=.52, color=WHITE, weight=1, limit=330):
    font = cv2.FONT_HERSHEY_SIMPLEX
    width = cv2.getTextSize(text, font, size, weight)[0][0]
    scale = min(size, size*limit/max(1, width))
    cv2.putText(canvas, text, (x, y), font, scale, color, weight, cv2.LINE_AA)


def lane_color(value):
    return GREEN if value == CLEAR else RED if value == BLOCKED else AMBER


def render(controller, row, obs=None, preview=None):
    canvas = np.full((690, 1180, 3), INK, np.uint8)
    motion = controller.motion
    color = RED if motion.action == STOP else GREEN
    label(canvas, "VibraRover", 24, 43, .94, WHITE, 2)
    label(canvas, "SIMULATION   /   CAPTEURS ET MOTEURS", 230, 40, .49, CYAN)
    label(canvas, f"Camera  {row['camera_fps']:.1f} ips     Detection  {row['detection_fps']:.1f} ips",
          815, 40, .55, WHITE)
    canvas[72:519, 24:780] = (17, 13, 10)
    image = obs.image if obs else preview
    if image is None:
        label(canvas, "En attente d'une image recente", 220, 296, .67, MUTED, limit=500)
    else:
        height, width = image.shape[:2]
        scale = min(756/width, 447/height)
        w, h = round(width*scale), round(height*scale)
        dx, dy = 24+(756-w)//2, 72+(447-h)//2
        view = canvas[dy:dy+h, dx:dx+w]
        view[:] = cv2.resize(image, (w, h))
        if obs:
            lanes = lane_intervals(image.shape, obs.margins, obs.items)
            for (start, end), state in zip(lanes, motion.lanes):
                cv2.rectangle(view, (round(start*scale), int(.46*h)), (round(end*scale)-1, h-1),
                              lane_color(state), 2)
            for d in obs.items:
                x, y, bw, bh = (round(value*scale) for value in d.bbox)
                hue = RED if d.kind == "hole" else AMBER
                cv2.rectangle(view, (x, y), (x+bw-1, y+bh-1), hue, 2)
                caption = d.label + (f" {d.score:.0%}" if d.score is not None else "")
                tx, ty = min(x, max(0, w-194)), max(y, 22)
                cv2.rectangle(view, (tx, ty-22), (tx+193, ty), INK, -1)
                label(view, caption, tx+4, ty-6, .48, hue, limit=184)
    for i, state in enumerate(motion.lanes):
        x = 24+i*384
        canvas[531:581, x:x+372] = PANEL
        canvas[531:581, x:x+5] = lane_color(state)
        label(canvas, ("GAUCHE" if i == 0 else "DROITE") + "    /    " + state,
              x+20, 563, .62, lane_color(state), 2)

    canvas[72:581, 798:1156] = PANEL
    canvas[72:78, 798:1156] = color
    label(canvas, "COMMANDE SIMULEE", 818, 110, .49, MUTED)
    if motion.action == STOP:
        cv2.rectangle(canvas, (824, 136), (859, 171), RED, -1)
    else:
        dx, dy = {LEFT: (-23, 0), RIGHT: (23, 0)}.get(motion.action, (0, -23))
        cv2.arrowedLine(canvas, (841-dx, 154-dy), (841+dx, 154+dy), GREEN, 4, cv2.LINE_AA, tipLength=.38)
    label(canvas, motion.action, 890, 168, 1.14, color, 2, 250)
    label(canvas, motion.reason, 819, 210, .64, WHITE, 1, 315)
    locked = controller.planner.locked
    label(canvas, "AVANCE VERROUILLEE" if locked else "VOIE  /  SURVEILLANCE",
          819, 251, .52, AMBER if locked else MUTED)
    if locked and controller.planner.empty >= 5:
        label(canvas, "C  Si la voie est libre", 819, 277, .53, AMBER)
    canvas[292:293, 818:1136] = MUTED
    for i, value in enumerate((motion.left, motion.right)):
        y = 330+40*i
        label(canvas, ("PWM G" if i == 0 else "PWM D") + f"   {value:3}", 819, y, .52)
        canvas[y-11:y-3, 964:1134] = INK
        canvas[y-11:y-3, 964:964+int(value*170/255)] = GREEN
    label(canvas, "CAPTEURS SIMULES", 819, 421, .5, MUTED)
    front, ground = controller.ranges
    label(canvas, f"Avant {front} mm    Sol {ground} mm", 819, 456, .58)
    label(canvas, f"Terrain   {controller.terrain or 'Initialisation'}", 819, 499, .58)
    label(canvas, f"Trajet   {controller.distance:.2f} m", 819, 544, .58)
    age = row["age_ms"]
    timing = f"Age local  {age} ms     Traitement  {row['traitement_ms']} ms" if age is not None else "Aucune inference active"
    label(canvas, timing, 24, 615, .53, MUTED, limit=600)
    label(canvas, "E  ARRET URGENCE", 820, 615, .55, RED, 2)
    label(canvas, "Espace  Pause / reprise      R  Rearmer      C  Confirmer voie libre      P  Capture      Q  Quitter",
          24, 663, .58, WHITE, limit=1120)
    return canvas
