"""Chronométrage optique local du flux MJPEG de VibraRover. Aucune image enregistrée."""
import argparse
import csv
import hashlib
import http.client
import json
import platform
import random
import socket
import sys
from datetime import datetime
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from time import perf_counter as clock, sleep
from urllib.parse import urlsplit

import cv2 as cv
import numpy as np

from vision import Detector

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models" / "yolov8n.onnx"
WIN = "VibraRover | Calibration - ESC pour quitter"
DICT = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
ARUCO = cv.aruco.ArucoDetector(DICT)
# Repères fixes et 16 paires de cases complémentaires. Un seul bit change par pas.
ANCHORS = {7: 40, 23: 760}
BASE = np.full((260, 960), 255, np.uint8)
for tag, x in ANCHORS.items():
    BASE[50:210, x:x + 160] = cv.aruco.generateImageMarker(DICT, tag, 160)


def target(n):
    image = BASE.copy()
    gray = n ^ (n >> 1)
    for bit in range(16):
        x = 240 + bit * 30
        v = 255 * ((gray >> bit) & 1)
        image[65:130, x:x+30] = v
        image[130:195, x:x+30] = 255 - v
    return image


def decode(image):
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    h, w = gray.shape
    if max(w, h) > 960:
        gray = cv.resize(gray, None, fx=960/max(w,h), fy=960/max(w,h), interpolation=cv.INTER_AREA)
    corners, ids, _ = ARUCO.detectMarkers(gray)
    if ids is None:
        return None
    tags = dict(zip(ids.ravel(), corners))
    if not ANCHORS.keys() <= tags.keys():
        return None
    src = np.vstack([tags[k][0] for k in ANCHORS])
    dst = np.float32([[x+dx, 50+dy] for x in ANCHORS.values()
                      for dx, dy in [(0,0), (160,0), (160,160), (0,160)]])
    matrix, _ = cv.findHomography(src, (dst - [240, 65]) / [3, 3.25])
    if matrix is None:
        return None
    bits = cv.warpPerspective(gray, matrix, (160, 40)).reshape(2, 20, 16, 10)
    a, b = bits[:, 5:15, :, 3:7].mean(axis=(1, 3))
    if np.min(np.abs(a-b)) < 45:
        return None
    n = sum(1 << i for i, high in enumerate(a > b) if high)
    for shift in (1, 2, 4, 8):
        n ^= n >> shift
    return n


def jpeg_stream(url, cap, stop):
    """Read a multipart IP Webcam feed. cap is a receiver-side limit in Mbit/s."""
    u = urlsplit(url)
    if u.scheme != "http" or not u.hostname:
        raise ValueError("Utiliser une URL HTTP MJPEG locale.")
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=6)
    try:
        conn.connect()
        conn.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 131072)
        path = u.path if u.path not in ("", "/") else "/video"
        conn.request("GET", path + ("?" + u.query if u.query else ""))
        r = conn.getresponse()
        if r.status != 200 or "multipart" not in r.getheader("Content-Type", "").lower():
            raise RuntimeError(f"HTTP {r.status} : flux MJPEG requis")
        buf = bytearray()
        deadline = clock()
        while not stop.is_set():
            chunk = r.read1(32768)
            if not chunk:
                raise EOFError("Flux interrompu")
            if cap:
                # Charge the bytes read to a cumulative schedule. On Windows, using
                # Event.wait for each chunk can round short delays up to 15.6 ms.
                deadline = max(deadline, clock()-.04) + len(chunk)*8/(cap*1e6)
                if deadline > clock():
                    sleep(max(0, deadline-clock()))
            buf.extend(chunk)
            if len(buf) > 16_000_000:
                raise ValueError("Aucune image JPEG exploitable")
            while True:
                first = buf.find(b"\xff\xd8")
                end = buf.find(b"\xff\xd9", first + 2) if first >= 0 else -1
                if end < 0:
                    break
                frame = bytes(buf[first:end+2])
                del buf[:end+2]
                yield frame, clock()
    finally:
        conn.close()


def resize(frame):
    h, w = frame.shape[:2]
    width = min(max(w, 640), 960)
    return cv.resize(frame, (width, round(h*width/w))) if width != w else frame


def receive(url, cap, stop, events, latest):
    try:
        for i, (jpeg, received) in enumerate(jpeg_stream(url, cap, stop)):
            frame = cv.imdecode(np.frombuffer(jpeg, np.uint8), cv.IMREAD_COLOR)
            decoded = clock()
            if frame is None:
                continue
            # Inference reads only the newest frame. Decode the optical code independently.
            latest[0] = i, frame
            code = decode(frame)
            events.put(("frame", i, received, decoded, len(jpeg), frame.shape[:2], code))
    except Exception as exc:
        events.put(("error", str(exc)))


def inference(detector, stop, latest, events):
    prev = -1
    try:
        while not stop.is_set():
            item = latest[0]
            if item is None or prev == item[0]:
                sleep(0.002)
                continue
            prev, frame = item
            t = clock()
            detector.detect_mobile(resize(frame))
            events.put(("ai", prev, t, clock()))
    except Exception as exc:
        events.put(("error", str(exc)))


def panel(code, text, status, color=(178,235,125)):
    img = np.full((425, 960, 3), (48, 33, 19), np.uint8)
    img[84:344] = target(code)[:, :, None]
    cv.putText(img, "VibraRover   /   "+text, (32, 51), cv.FONT_HERSHEY_SIMPLEX, .83, (250,247,240), 2, cv.LINE_AA)
    cv.putText(img, status, (32, 395), cv.FONT_HERSHEY_SIMPLEX, .76, color, 2, cv.LINE_AA)
    return img


def align(url, signal):
    """Check framing only. Require an explicit start signal and a readable marker."""
    if signal.exists():
        raise FileExistsError("Choisir un nouveau fichier de départ.")
    stop = Event()
    state = [None]
    marker = 18432

    def reader():
        while not stop.is_set():
            try:
                last = -1
                for jpeg, received in jpeg_stream(url, 0, stop):
                    if received - last < .1:
                        continue
                    last = received
                    frame = cv.imdecode(np.frombuffer(jpeg, np.uint8), cv.IMREAD_COLOR)
                    if frame is not None:
                        state[0] = (received, decode(frame))
            except (OSError, EOFError, RuntimeError, http.client.HTTPException) as exc:
                print("Preview:", exc, flush=True)
                stop.wait(2)

    worker = Thread(target=reader, daemon=True)
    worker.start()
    begin = clock()
    history = []
    previous = last_status = None
    try:
        while True:
            sample = state[0]
            if sample is None or clock()-sample[0] > 2:
                history.clear()
                status = "Connecting to IP Webcam..."
            else:
                if sample != previous:
                    history.append(sample[1])
                    history = history[-10:]
                    previous = sample
                valid = [v for v in history if v is not None and marker <= v < marker+256]
                if len(valid) >= 7 and len(set(valid)) >= 2:
                    status = "READY   /   Keep the phone still"
                else:
                    status = "Live   /   Fit both squares and the full strip in the camera"
            ready = status.startswith("READY")
            if status != last_status:
                print(status, flush=True)
                last_status = status
            if ready and signal.is_file():
                return True
            code = marker + int((clock()-begin)*5) % 256
            color = (178,235,125) if ready else (83,190,255)
            cv.imshow(WIN, panel(code, "Alignment   /   PAUSED", status, color))
            if cv.waitKey(40) in (27, ord("q")) or cv.getWindowProperty(WIN, cv.WND_PROP_VISIBLE) < 1:
                return False
    finally:
        stop.set()
        worker.join(timeout=7)


def trial(url, cap, rep, seconds, detector, warmup=5):
    stop, events, latest = Event(), SimpleQueue(), [None]
    workers = [Thread(target=receive, args=(url, cap, stop, events, latest), daemon=True),
               Thread(target=inference, args=(detector, stop, latest, events), daemon=True)]
    stamps, rows, ai = [], [], {}
    start = None
    begin = clock()
    limit = f"{cap:g} Mbit/s" if cap else "sans limite"
    for worker in workers:
        worker.start()
    try:
        while True:
            n = len(stamps)
            if n >= 65536:
                raise RuntimeError("Durée maximale dépassée")
            now = clock()
            if start is None:
                title = "Alignement"
                status = "Cadrer les deux carres et la bande centrale"
                if now - begin > 45:
                    raise RuntimeError("Mire non reconnue. Vérifier le cadrage et la mise au point.")
            else:
                remaining = start + seconds - now
                if remaining <= 0:
                    break
                title = f"Serie {rep}   /   {limit}   /   {remaining:.0f} s"
                status = "Mesure en cours    -    Garder le telephone immobile"
                if rows and now - rows[-1][1] > 7:
                    raise RuntimeError("Plus de trames")
            img = panel(n, title, status)
            stamps.append(clock())
            cv.imshow(WIN, img)
            while not events.empty():
                event, *data = events.get()
                if event == "error":
                    raise RuntimeError(data[0])
                if event == "ai":
                    ai[data[0]] = data[1:]
                    continue
                i, received, decoded, size, shape, code = data
                if code is None or code >= len(stamps) or stamps[code] > received:
                    code = None
                rows.append((i, received, decoded, size, shape, code))
                if start is None and sum(x[-1] is not None for x in rows[-12:]) >= 6:
                    start = clock() + warmup
                    print(f"LOCK {rep=} {cap=} {shape=} warmup={warmup} s", flush=True)
            if cv.waitKey(max(1, round(1000*(stamps[-1]+.048-clock())))) in (27, ord("q")) or cv.getWindowProperty(WIN, cv.WND_PROP_VISIBLE) < 1:
                raise KeyboardInterrupt
    finally:
        stop.set()
        for worker in workers:
            worker.join(timeout=7)
    while not events.empty():
        event, *data = events.get()
        if event == "ai":
            ai[data[0]] = data[1:]
        if event == "error":
            raise RuntimeError(data[0])
    result = []
    previous = -1
    for i, received, decoded, size, (h, w), code in rows:
        if not start <= received < start + seconds:
            continue
        row = dict(rep=rep, cap_mbps=cap, duration_s=seconds, frame=i,
                   t_s=round(received-start, 6), width=w, height=h, jpeg_bytes=size,
                   decode_ms=round((decoded-received)*1000, 3))
        if code is not None and previous <= code < len(stamps)-1:
            previous = code
            # Centre de l'intervalle de présentation demandé, sur l'horloge du PC.
            mid = (stamps[code]+stamps[code+1])/2
            if mid <= received:
                row.update(marker=code, step_ms=round(1000*(stamps[code+1]-stamps[code]), 3),
                           stream_ms=round(1000*(decoded-mid), 3))
        if i in ai:
            t, done = ai[i]
            row.update(wait_ms=round((t-decoded)*1000,3), ai_ms=round((done-t)*1000,3))
            if "stream_ms" in row:
                row["total_ms"] = round(1000*(done-mid), 3)
        result.append(row)
    return result


def collect(args):
    out = ROOT / "execution" / ("calibrage_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    out.mkdir(parents=True)
    print(out, flush=True)
    cv.setNumThreads(6)
    detector = Detector(MODEL, hole_threshold=175)
    detector.detect_mobile(np.zeros((540,960,3), np.uint8))
    rng = random.Random(42)
    caps = args.caps.copy()
    plan = []
    for rep in range(1, args.reps+1):
        if rep > 1:
            rng.shuffle(caps)
        plan.extend((rep, cap) for cap in caps)
    meta = dict(start=datetime.now().astimezone().isoformat(), platform=platform.platform(),
                python=sys.version, opencv=cv.__version__, numpy=np.__version__,
                model=MODEL.name, sha256=hashlib.sha256(MODEL.read_bytes()).hexdigest(),
                plan=plan, duration=args.seconds, warmup=args.warmup, threads=cv.getNumThreads(),
                method="HTTP MJPEG, plafond de lecture local, dernière image, detect_mobile")
    (out / "session.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for rep, cap in plan:
        rows = trial(args.url, cap, rep, args.seconds, detector, args.warmup)
        if not rows:
            raise RuntimeError("Aucune mesure")
        path = out / f"r{rep}_{cap:g}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, list(dict.fromkeys(k for r in rows for k in r)))
            writer.writeheader()
            writer.writerows(rows)
        stream = [r["stream_ms"] for r in rows if "stream_ms" in r]
        mbps = sum(r["jpeg_bytes"] for r in rows)*8e-6/args.seconds
        print(f"{path.name} {len(rows)} frames {mbps:.2f} Mbps {len(stream)} valid "
              f"median {np.median(stream) if stream else '-'} ms", flush=True)
        if len(stream) < len(rows)*.5:
            print("WARNING: less than 50% readable; check the trial before analysis.", flush=True)


def run(args):
    cv.namedWindow(WIN, cv.WINDOW_NORMAL | cv.WINDOW_KEEPRATIO)
    cv.resizeWindow(WIN, 1200, 532)
    cv.moveWindow(WIN, 28, 55)
    cv.setWindowProperty(WIN, cv.WND_PROP_TOPMOST, 1)
    try:
        if args.wait_for is None or align(args.url, args.wait_for):
            collect(args)
    finally:
        cv.destroyAllWindows()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--wait-for", type=Path, help="Attendre la création de ce fichier et un cadrage stable.")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--caps", type=float, nargs="+", default=[0, 10, 20, 40])
    parser.add_argument("--reps", type=int, default=3)
    opts = parser.parse_args()
    if min(opts.caps) < 0 or min(opts.reps,opts.seconds) < 1 or opts.warmup < 0:
        parser.error("Paramètres invalides")
    run(opts)
