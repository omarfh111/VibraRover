"""Physical rover. The default mode transmits zero PWM only."""
import csv
from dataclasses import dataclass
from getpass import getpass
from hmac import compare_digest, digest
from ipaddress import IPv4Address
import secrets
import socket
import struct
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from decision import Decision
from fusion import FusionInput, FusionModel
from live import run_live
from modeles_uno import ROOT, TERRAIN
from steering import CLEAR, FORWARD, LEFT, RIGHT, Motion, Planner, clearance

CALIBRATION = ROOT / "vision/resultats/calibrage_20270101_163129/summary.csv"
PORT = 4210
STOP_MM = 25
ARM_SECONDS = 3.
TURN_SECONDS = .5
TURN_PWM = 85
MAX_CLEAR_GAP = .250  # Only for the history of distinct, previously fresh images.
TARGET_MS, COMMAND_RESERVE_MS, MAX_DECODE_AGE_MS = 800, 120, 200


def stream_budget():
    with CALIBRATION.open(encoding="utf-8-sig", newline="") as f:
        row = next(r for r in csv.DictReader(f) if r["rep"] == "all" and float(r["cap_mbps"]) == 0)
    return float(row["stream_p95_ms"])


def crc8(data):
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return crc


@dataclass(frozen=True)
class Sample:
    seq: int
    front: int
    ground: int  # 65535 = absent at build time, 0 = installed but failed
    terrain: int
    flags: int
    left: int
    right: int


def decode(packet, key, poll):
    if (len(packet) != 59 or packet[:8] != poll or
            not compare_digest(packet[27:], digest(key, packet[:27], "sha256"))):
        return None
    raw = packet[16:27]
    if raw[0] != 0xA5 or crc8(raw[:-1]) != raw[-1]:
        return None
    sample = Sample(*struct.unpack("<BHHBBBB", raw[1:-1]))
    if (sample.front > 4000 or (sample.ground > 900 and sample.ground != 65535)
            or sample.flags > 31 or max(sample.left, sample.right) > 120):
        return None
    return sample, packet[8:16]


class Link:
    """Nonblocking, authenticated request/response. No background drive heartbeat."""
    def __init__(self, host, key):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect((str(IPv4Address(host)), PORT))
        self.sock.setblocking(False)
        self.key = key
        self.poll = self.challenge = self.sample = None
        self.sent = self.stamp = -1.

    def _request(self, now):
        self.poll = secrets.token_bytes(8)
        self.sock.send(self.poll)
        self.sent = now

    def read(self, now):
        try:
            for _ in range(8):
                try:
                    packet = self.sock.recv(256)
                except BlockingIOError:
                    break
                if not self.poll or now-self.sent > .09:
                    continue
                result = decode(packet, self.key, self.poll)
                if result:
                    sample, self.challenge = result
                    self.poll = None
                    if not self.sample or sample.seq != self.sample.seq:
                        self.sample, self.stamp = sample, self.sent
            if self.challenge is None and (not self.poll or now-self.sent >= .09):
                self._request(now)
        except OSError:
            self.challenge = self.sample = self.poll = None
        return self.sample if 0 <= now-self.stamp <= .18 else None

    def command(self, left, right):
        if self.challenge is None:
            return
        payload = self.challenge + bytes((left, right))
        self.challenge = None
        try:
            self.sock.send(payload + digest(self.key, payload, "sha256"))
            self._request(time.monotonic())
        except OSError:
            self.sample = None

    def close(self):
        # Request fresh challenges for an explicit stop. The ESP and Uno
        # separately expire commands even if the application crashes.
        for _ in range(6):
            self.read(time.monotonic())
            self.command(0, 0)
            time.sleep(.015)
        self.sock.close()


class Rover:
    def __init__(self, link, enable=False, flat=False):
        self.link, self.enable, self.flat = link, enable, flat
        self.planner = Planner()
        self.fusion = FusionModel()
        self.transport_ms = stream_budget()
        # Historical P95 is a tuning reference. It cannot timestamp live captures.
        self.age_limit = min(MAX_DECODE_AGE_MS, TARGET_MS-self.transport_ms-COMMAND_RESERVE_MS)
        self.motion = Motion()
        self.ranges = (None, None)
        self.terrain = self.sample = self.generation = None
        self.until = 0.
        self.turn = None
        self.last_step = -1.
        self.last_arm_key = -1.
        self.can_arm = False
        self.sent = (0, 0)
        self.action = "-"

    def disarm(self):
        self.until = 0.
        self.turn = None
        self.can_arm = False
        self.sent = (0, 0)
        self.link.command(0, 0)

    def arm(self, now):
        # Do not let keyboard auto-repeat renew a timed movement.
        if self.enable and self.can_arm and not self.until and now-self.last_arm_key > .5:
            self.until = now + ARM_SECONDS
        self.last_arm_key = now

    def turn_allowed(self, side):
        return (self.enable and self.flat and self.can_arm and side in (LEFT, RIGHT)
                and self.motion.action in (side, FORWARD)
                and self.motion.lanes[0 if side == LEFT else 1] == CLEAR)

    def request_turn(self, side, now):
        # Only a new keypress can start a pulse. Never queue across a stop.
        repeated = now-self.last_arm_key <= .75
        self.last_arm_key = now
        if repeated or self.until or not self.turn_allowed(side):
            return False
        if (not 0 <= now-self.last_step <= .18 or self.planner.last is None
                or not 0 <= (now-self.planner.last)*1000 <= self.age_limit):
            return False
        self.turn = side
        self.until = now + TURN_SECONDS
        return True

    def confirm(self, now):
        # A keypress may arrive after the frame displayed by OpenCV expires.
        return (self.motion.reason == "VERIFIER LA VOIE"
                and self.planner.last is not None
                and 0 <= (now-self.planner.last)*1000 <= self.age_limit
                and self.planner.confirm(now))

    def step(self, now, generation, obs, *, emergency=False, paused=False):
        s = self.sample = self.link.read(now)
        self.ranges = ((s.front or None, None if s.ground == 65535 else s.ground) if s else (None, None))
        self.terrain = TERRAIN[s.terrain] if s and s.terrain < 4 else None
        self.action = "-"
        if self.generation != generation or now-self.last_step > .18:
            self.generation = generation
            self.planner.reset()
            self.disarm()
        self.last_step = now
        if emergency or paused:
            reason = "ARRET URGENCE" if emergency else "PAUSE"
        elif not s:
            reason = "ATTENTE ESP / UNO"
        elif not s.flags & 1 or self.terrain is None:
            reason = "ATTENTE IMU"
        elif not s.front or s.front <= STOP_MM:
            reason = "ECHO PERDU" if not s.front else f"OBSTACLE <= {STOP_MM} MM"
        elif s.ground == 0 or s.flags & 4 or 135 <= s.ground < 65535:
            reason = "DANGER SOL / MESURE"
        elif not s.flags & 8 or s.flags & 16:
            reason = "ATTENTE SECURITE UNO"
        elif obs is None or generation is None or obs.generation != generation:
            reason = "ATTENTE CAMERA"
        elif not 0 <= (now-obs.stamp)*1000 <= self.age_limit:
            reason = "IMAGE PERIMEE"
        elif getattr(obs, "dark", False):
            reason = "IMAGE TROP SOMBRE"
        else:
            reason = None

        # The dashboard polls faster than inference. Expiring an already
        # evaluated clear frame must stop output, but adds no new evidence.
        # An unseen late frame, sensor veto or long gap breaks the streak.
        if (reason == "IMAGE PERIMEE" and self.planner.empty
                and obs.stamp == self.planner.last and 0 <= now-obs.stamp <= MAX_CLEAR_GAP):
            self.motion = self.planner.motion = Motion(reason=reason)
        elif reason:
            # Preserve the sensor stop and never count a vetoed frame as clear.
            if (obs is not None and generation is not None and obs.generation == generation
                    and 0 <= (now-obs.stamp)*1000 <= self.age_limit and obs.items):
                _, _, edge, _ = clearance(obs.items, obs.image.shape, obs.visible, obs.margins)
                self.planner.remember_hazards(obs.items, obs.image.shape, obs.margins, edge)
            self.motion = self.planner.stop(reason)
        else:
            if self.planner.empty and obs.stamp-self.planner.last > MAX_CLEAR_GAP:
                self.planner.reset()
            kinds = frozenset(d.kind for d in obs.items)
            approach = bool(s.flags & 2)
            self.action = self.fusion.predict(FusionInput(
                kinds, s.front, self.ranges[1], approach, self.terrain == "LISSE"))
            speed = {"AVANCER": 120, "RALENTIR": 95, "VERIFIER": 0}[self.action]
            if approach or self.terrain != "LISSE":
                speed = min(speed, 95)
            if kinds & {"hole", "rim"}:
                speed = 0
                reason = "OUVERTURE / REBORD"
            base = Decision(speed, reason or self.action, "Fusion")
            self.motion = self.planner.decide(base, obs.stamp, now, obs.items,
                                               obs.image.shape, obs.visible, margins=obs.margins)
            # Planner may reuse a frame while new telemetry reduces the speed.
            if max(self.motion.left, self.motion.right) > speed:
                m = self.motion
                self.motion = Motion(m.action, min(m.left, speed), min(m.right, speed), base.reason, m.lanes)
        allowed = bool(s and (s.ground != 65535 or self.flat))
        self.can_arm = allowed and bool(self.motion.left or self.motion.right)
        if (not self.can_arm or now >= self.until
                or (self.turn and not self.turn_allowed(self.turn))):
            self.until = 0.
            self.turn = None
        if self.turn == LEFT:
            self.sent = (0, min(TURN_PWM, self.motion.right))
        elif self.turn == RIGHT:
            self.sent = (min(TURN_PWM, self.motion.left), 0)
        else:
            self.sent = (self.motion.left, self.motion.right) if self.until else (0, 0)
        self.link.command(*self.sent)
        return self.motion

    def status(self):
        s = self.sample
        return dict(armement=bool(self.until), virage=self.turn or "",
                    pret_uno=bool(s and s.flags & 8), zero_requis=bool(s and s.flags & 16),
                    avant_mm=self.ranges[0], sol_mm=self.ranges[1],
                    terrain=self.terrain, approche=bool(s.flags & 2) if s else None,
                    trou_stop=bool(s.flags & 4) if s and s.ground != 65535 else None,
                    fusion=self.action, consigne_g=self.sent[0], consigne_d=self.sent[1],
                    applique_g=s.left if s else None, applique_d=s.right if s else None,
                    flux_p95_reference_ms=round(self.transport_ms, 1))


def main():
    print("VibraRover | IP Webcam + ESP32 | Serial Monitor 115200 for pairing")
    source = input("IP Webcam URL (http://<phone-ip>:8080/video): ").strip()
    url = urlsplit(source)
    if url.scheme not in ("http", "https", "rtsp") or not url.hostname or url.username:
        raise SystemExit("Use a direct local stream URL without credentials.")
    host = input("ESP32 IP: ").strip()
    try:
        key = bytes.fromhex(getpass("Private pairing key (hidden): ").strip())
        if len(key) != 16:
            raise ValueError
        link = Link(host, key)
    except (ValueError, OSError):
        raise SystemExit("Check ESP32 IPv4 address and 32 hex key characters.")
    mode = input("Enter = monitor only | FLAT = supervised level floor | TOF = ground sensor: ").strip().upper()
    print(f"Mode: {mode if mode in ('FLAT', 'TOF') else 'OBSERVATION (PWM 0)'}")
    args = SimpleNamespace(source=source, attente=False, csv=ROOT/"temps_reel/logs/rover.csv",
                           modele_vision=ROOT/"vision/models/yolov8n.onnx")
    try:
        run_live(args, Rover(link, enable=mode in ("FLAT", "TOF"), flat=mode == "FLAT"))
    finally:
        link.close()


if __name__ == "__main__":
    main()
