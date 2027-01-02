"""OpenCV view. All boxes are projected from the unpadded source image."""
import cv2
import numpy as np

from steering import lane_intervals, LEFT, RIGHT, STOP, FORWARD, CLEAR, BLOCKED, CLEAR_FRAMES

INK = (32, 22, 15)
PANEL = (51, 37, 26)
WHITE = (249, 244, 231)
MUTED = (188, 171, 147)
GREEN = (163, 225, 84)
RED = (116, 110, 255)
AMBER = (87, 203, 255)
CYAN = (248, 198, 74)

BUTTONS = (("p", "P  Capture"), ("v", "V  180 deg"), ("c", "C  Confirmer"),
           (" ", "Espace  Pause"), ("r", "R  Lever urgence"), ("e", "E  STOP"), ("q", "Q  Quitter"))


def button_key(x, y):
    if 635 <= y < 681:
        for i, (key, _) in enumerate(BUTTONS):
            if 24+162*i <= x < 180+162*i:
                return ord(key)
    return None

STOP_HINTS = {
    "OBSTACLE <= 25 MM": "Degager le sonar : 3 mesures a 300 mm ou plus",
    "ECHO PERDU": "Sonar : verifier la cible et son orientation",
    "ATTENTE CAMERA": "Verifier IP Webcam et le Wi-Fi",
    "CENTRE INCERTAIN": "Cadrer le sol et verifier l'eclairage",
    "IMAGE TROP SOMBRE": "Degager l'objectif et eclairer le sol",
    "OUVERTURE / REBORD": "Inspecter le sol  /  P pour une capture",
}


def label(canvas, text, x, y, size=.52, color=WHITE, weight=1, limit=330):
    font = cv2.FONT_HERSHEY_SIMPLEX
    width = cv2.getTextSize(text, font, size, weight)[0][0]
    scale = min(size, size*limit/max(1, width))
    cv2.putText(canvas, text, (x, y), font, scale, color, weight, cv2.LINE_AA)


def lane_color(value):
    return GREEN if value == CLEAR else RED if value == BLOCKED else AMBER


def lane_display(controller, real, index, state):
    side = LEFT if index == 0 else RIGHT
    title = side + "   /   " + state
    if real and controller.enable and controller.flat:
        key = "J" if index == 0 else "L"
        if controller.turn_allowed(side):
            return f"[{key}]  {side}   /   PRET", GREEN
        if state == CLEAR:
            return side + "   /   EN ATTENTE", AMBER
    return title, lane_color(state)


def render(controller, row, obs=None, preview=None):
    canvas = np.full((690, 1180, 3), INK, np.uint8)
    motion = controller.motion
    color = RED if motion.action == STOP else GREEN
    label(canvas, "VibraRover", 24, 43, .94, WHITE, 2)
    real = "armement" in row
    sides = [lane_display(controller, real, i, value) for i, value in enumerate(motion.lanes)]
    banner = "SIMULATION   /   CAPTEURS ET MOTEURS"
    if real:
        mode = "SOL PLAT / SANS TOF" if controller.flat else "TOF REQUIS"
        banner = ("MOTEURS ARMES" if row["armement"] else "MOTEURS DESARMES") + "  /  " + mode
        if not controller.enable:
            banner = "OBSERVATION   /   COMMANDES A ZERO"
        elif row.get("virage"):
            banner = "TEST " + row["virage"] + "   /   0,5 s MAX"
    label(canvas, banner, 230, 40, .49, RED if row.get("armement") else CYAN, limit=535)
    label(canvas, f"Camera  {row['camera_fps']:.1f} ips     Detection  {row['detection_fps']:.1f} ips",
          815, 40, .55, WHITE)
    canvas[72:519, 24:780] = (17, 13, 10)
    image = obs.image if obs else preview
    if image is None:
        message = "En attente d'une image recente"
        if row.get("erreur_camera"):
            message = row["erreur_camera"] + "  /  Reconnexion..."
        label(canvas, message, 195, 296, .67, MUTED, limit=500)
    else:
        height, width = image.shape[:2]
        scale = min(756/width, 447/height)
        w, h = round(width*scale), round(height*scale)
        dx, dy = 24+(756-w)//2, 72+(447-h)//2
        view = canvas[dy:dy+h, dx:dx+w]
        view[:] = cv2.resize(image, (w, h))
        if obs:
            lanes = lane_intervals(image.shape, obs.margins, obs.items)
            for (start, end), (_, hue) in zip(lanes, sides):
                cv2.rectangle(view, (round(start*scale), int(.46*h)), (round(end*scale)-1, h-1),
                              hue, 2)
            for d in obs.items:
                x, y, bw, bh = (round(value*scale) for value in d.bbox)
                hue = RED if d.kind == "hole" else AMBER
                cv2.rectangle(view, (x, y), (x+bw-1, y+bh-1), hue, 2)
                caption = d.label + (f" {d.score:.0%}" if d.score is not None else "")
                tx, ty = min(x, max(0, w-194)), max(y, 22)
                cv2.rectangle(view, (tx, ty-22), (tx+193, ty), INK, -1)
                label(view, caption, tx+4, ty-6, .48, hue, limit=184)
    for i, (caption, hue) in enumerate(sides):
        x = 24+i*384
        canvas[531:581, x:x+372] = PANEL
        canvas[531:581, x:x+5] = hue
        label(canvas, caption, x+20, 563, .62, hue, 2)

    canvas[72:581, 798:1156] = PANEL
    canvas[72:78, 798:1156] = color
    label(canvas, "PLAN PROPOSE" if real else "COMMANDE SIMULEE", 818, 110, .49, MUTED)
    if motion.action == STOP:
        cv2.rectangle(canvas, (824, 136), (859, 171), RED, -1)
    else:
        dx, dy = {LEFT: (-23, 0), RIGHT: (23, 0)}.get(motion.action, (0, -23))
        cv2.arrowedLine(canvas, (841-dx, 154-dy), (841+dx, 154+dy), GREEN, 4, cv2.LINE_AA, tipLength=.38)
    label(canvas, motion.action, 890, 168, 1.14, color, 2, 250)
    label(canvas, motion.reason, 819, 210, .64, WHITE, 1, 315)
    locked = controller.planner.locked
    count = min(controller.planner.empty, CLEAR_FRAMES)
    can_confirm = locked and count == CLEAR_FRAMES and motion.reason == "VERIFIER LA VOIE"
    if locked:
        label(canvas, "AVANCE VERROUILLEE", 819, 251, .52, AMBER)
        hint = f"Images libres  {count}/{CLEAR_FRAMES}"
        if can_confirm:
            hint = f"{count}/{CLEAR_FRAMES}  C si voie libre"
        elif motion.reason == "IMAGE PERIMEE":
            hint += "  (attente)"
        label(canvas, hint, 819, 277, .53, AMBER, limit=315)
    elif motion.action == FORWARD:
        label(canvas, "VOIE LIBRE", 819, 251, .52, GREEN)
    else:
        label(canvas, "VOIE  /  SURVEILLANCE", 819, 251, .52, MUTED)
    canvas[292:293, 818:1136] = MUTED
    for i, value in enumerate((motion.left, motion.right)):
        y = 330+40*i
        label(canvas, ("PWM G" if i == 0 else "PWM D") + f"   {value:3}", 819, y, .52)
        canvas[y-11:y-3, 964:1134] = INK
        canvas[y-11:y-3, 964:964+int(value*170/255)] = GREEN
    label(canvas, "CAPTEURS UNO" if real else "CAPTEURS SIMULES", 819, 421, .5, MUTED)
    front, ground = controller.ranges
    ground_label = f"{ground} mm" if ground is not None else "N/D"
    label(canvas, f"Avant {front or '--'} mm    Sol {ground_label}", 819, 456, .58)
    label(canvas, f"Terrain   {controller.terrain or 'Initialisation'}", 819, 499, .58)
    if real:
        applied = f"{row['applique_g']} / {row['applique_d']}" if controller.sample else "--"
        label(canvas, f"PWM Uno G / D   {applied}", 819, 544, .58)
    else:
        label(canvas, f"Trajet   {controller.distance:.2f} m", 819, 544, .58)
    age = row["age_ms"]
    timing = f"Age local  {age} ms     Traitement  {row['traitement_ms']} ms" if age is not None else "Aucune inference active"
    label(canvas, timing, 24, 615, .53, MUTED, limit=385)
    if real:
        hint = STOP_HINTS.get(motion.reason)
        if motion.reason == "ATTENTE SECURITE UNO":
            hint = ("Sonar : 3 echos >= 300 mm requis" if not row.get("pret_uno")
                    else "Uno : attente acquittement PWM 0")
        if not hint and obs and obs.dark:
            hint = STOP_HINTS["IMAGE TROP SOMBRE"]
        if hint:
            label(canvas, hint, 425, 615, .48, AMBER, limit=362)
    if real:
        arm = "A  Rouler 3 s" if controller.can_arm else "Traction verrouillee"
        if not controller.enable:
            arm = "Observation  /  PWM 0"
        elif controller.flat:
            arm = "J / L  Test 0,5 s    A  Auto 3 s"
        label(canvas, arm, 819, 615, .55, CYAN)
        for i, (key, caption) in enumerate(BUTTONS):
            x = 24+162*i
            canvas[635:681, x:x+156] = RED if key == "e" else PANEL
            hue = INK if key == "e" else WHITE
            if key == "c":
                hue = GREEN if can_confirm else AMBER
            if key == " " and row.get("pause"):
                caption = "Espace  Reprise"
            label(canvas, caption, x+10, 664, .49, hue, 2 if key == "e" else 1, 136)
    else:
        label(canvas, "E  ARRET URGENCE", 820, 615, .55, RED, 2)
        label(canvas, "Espace  Pause / reprise      R  Rearmer      C  Confirmer voie libre      P  Capture      Q  Quitter",
              24, 663, .58, WHITE, limit=1120)
    if row.get("feedback"):
        canvas[78:113, 29:775] = INK
        label(canvas, row["feedback"], 40, 102, .56, CYAN, limit=724)
    return canvas
