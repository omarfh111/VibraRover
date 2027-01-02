import itertools
from pathlib import Path
import struct
import tempfile
import unittest
from dataclasses import replace
from hmac import digest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from bilan_rover import summarize
from dashboard import button_key, lane_display, render, AMBER, GREEN
from live import analyse, confirm_feedback, MobileDetector, run_live
from stream import Frame
from fusion import FusionInput, FusionModel
from modeles_uno import HEADERS, ROOT, UnoModels, features, replay_passes
from rover import Rover, Sample, Link, crc8, decode
from steering import CLEAR, FORWARD, LEFT, RIGHT, STOP
from vision import Detection


GOOD = Sample(15, 600, 65535, 0, 9, 0, 0)


class PhysicalTests(unittest.TestCase):
    def test_observation_summary_counts_distinct_images_after_reconnect(self):
        first = dict(t_ms="50", frame="7", generation="1", traitement_ms="40",
                     fusion="-", armement="False", erreur_camera="")
        result = summarize([first, dict(first, fusion="AVANCER"),
                            dict(first, generation="2", traitement_ms="60"),
                            dict(first, frame="", erreur_camera="FLUX INTERROMPU", t_ms="350")])
        self.assertEqual(result, dict(duree_ms=350, images=2, images_avec_fusion=1,
                                      traitement_median_ms=50., traitement_p95_ms=59.,
                                      lignes_armees=0, lignes_erreur_camera=1))

    def setUp(self):
        self.link = Mock()
        self.link.read.return_value = GOOD
        self.r = Rover(self.link, enable=True, flat=True)
        self.image = np.zeros((360, 640, 3), dtype=np.uint8)

    def step(self, tick, lag=.01, **kw):
        obs = SimpleNamespace(generation=1, stamp=tick/10, items=(), image=self.image,
                              visible=(True, True, True), margins=(0, 0))
        return self.r.step(tick/10+lag, 1, obs, **kw)

    def start(self):
        for i in range(1, 8):
            self.step(i)
        self.r.arm(.72)
        self.step(8)

    def test_default_and_missing_ground_lock(self):
        for enabled, flat in [(False, True), (True, False)]:
            self.r = Rover(self.link, enabled, flat)
            self.start()
            self.assertEqual(self.r.sent, (0, 0))
            self.assertFalse(self.r.until)

    def test_one_wheel_pulse_times_out_without_forward_fallback(self):
        for side, expected in ((LEFT, (0, 85)), (RIGHT, (85, 0))):
            self.r = Rover(self.link, True, True)
            for tick in range(1, 7):
                self.step(tick)
            self.assertTrue(self.r.request_turn(side, .62))
            self.step(7)
            self.assertEqual(self.r.sent, expected)
            self.assertFalse(self.r.request_turn(side, .72))
            for tick in range(8, 13):
                self.step(tick)
            self.assertEqual(self.r.sent, (0, 0))
            self.assertIsNone(self.r.turn)
            self.assertFalse(self.r.request_turn(side, 1.22))

    def test_turn_requires_confirmed_direction_and_expires_on_echo_loss(self):
        item = Detection("obstacle", (30, 140, 250, 180), "test")
        for i in range(1, 4):
            obs = SimpleNamespace(generation=1, stamp=i/10, items=(item,), image=self.image,
                                  visible=(True, True, True), margins=(0, 0))
            self.r.step(i/10+.01, 1, obs)
            hue = lane_display(self.r, True, 1, CLEAR)[1]
            self.assertEqual(hue, AMBER if i < 3 else GREEN)
        self.assertFalse(self.r.turn_allowed(LEFT))
        self.assertTrue(self.r.request_turn(RIGHT, .32))
        self.r.step(.33, 1, obs)
        self.assertEqual(self.r.sent, (85, 0))
        self.link.read.return_value = replace(GOOD, front=0)
        self.r.step(.34, 1, obs)
        self.assertEqual(self.r.sent, (0, 0))
        self.assertIsNone(self.r.turn)
        self.link.read.return_value = GOOD
        for i in range(4, 8):
            self.step(i)
            self.assertEqual(self.r.sent, (0, 0))

    def test_turn_never_queued_on_unready_or_stale_data(self):
        for sample, enabled, flat, press in (
                (GOOD, False, True, .62), (GOOD, True, False, .62),
                (replace(GOOD,flags=1), True, True, .62),
                (replace(GOOD,flags=25), True, True, .62),
                (GOOD, True, True, .79)):
            self.r = Rover(self.link, enabled, flat)
            self.link.read.return_value = sample
            for i in range(1, 7):
                self.step(i)
            self.assertFalse(self.r.request_turn(LEFT, press))
            self.assertFalse(self.r.until)

    def test_physical_dashboard(self):
        self.start()
        row = dict(camera_fps=15., detection_fps=10., age_ms=None, **self.r.status())
        self.assertEqual(render(self.r, row).shape, (690, 1180, 3))

    def test_flip_precedes_inference(self):
        self.image[0:48, :48] = 220
        model = Mock()
        model.detect_mobile.return_value = ()
        obs = analyse(model, Frame(1, 1, .1, self.image), rotated=True)
        self.assertTrue(np.array_equal(obs.image, self.image[::-1, ::-1]))
        self.assertIs(model.detect_mobile.call_args.args[0], obs.image)

    def test_confirm_feedback_and_gate(self):
        self.r.planner.locked = True
        self.assertIn("0/5", confirm_feedback(self.r, self.r, .01))
        for i in range(1, 6):
            self.step(i)
        self.assertIn("Voie confirmee", confirm_feedback(self.r, self.r, .52))
        self.assertFalse(self.r.planner.locked)
        self.assertEqual(self.r.sent, (0, 0))

    def test_physical_controls_while_camera_offline(self):
        self.r = Rover(self.link)
        self.assertIsNone(button_key(900, 320))
        self.assertIsNone(button_key(850, 615))  # motor activation is keyboard only
        with tempfile.TemporaryDirectory() as root, patch("live.Stream") as stream, \
                patch("live.cv2.namedWindow"), patch("live.cv2.resizeWindow"), \
                patch("live.cv2.setMouseCallback") as callback, patch("live.cv2.imshow"), \
                patch("live.cv2.waitKey") as keys, patch("live.cv2.getWindowProperty", return_value=1), \
                patch("live.cv2.destroyAllWindows"), patch("dashboard.render", wraps=render) as ui:
            stream.return_value.latest.return_value = None
            stream.return_value.error = ""
            def click(x, key=-1):
                callback.call_args.args[1](1, x, 658, 0, None)
                return key
            actions = iter([lambda: ord("P"), lambda: click(200), lambda: ord("C"),
                            lambda: click(850, ord("a")), lambda: ord("R"),
                            lambda: ord("a"), lambda: click(55), lambda: click(1005)])
            keys.side_effect = lambda _: next(actions)()
            run_live(SimpleNamespace(source="test", modele_vision=None, attente=False,
                                     csv=Path(root)/"log.csv"), self.r)
            rows = [call.args[1] for call in ui.call_args_list]
            self.assertIn("enregistree", rows[1]["feedback"])
            self.assertEqual(rows[2]["rotation_deg"], 180)
            self.assertIn("0/5", rows[3]["feedback"])
            self.assertTrue(rows[4]["urgence"])
            self.assertFalse(rows[5]["urgence"])
            self.assertIn("Observation", rows[6]["feedback"])
            self.assertEqual(len(list((Path(root)/"captures").glob("*.png"))), 2)
            self.assertTrue(all(call.args == (0, 0) for call in self.link.command.call_args_list))

    def test_dark_camera_and_close_sonar(self):
        obs = analyse(MobileDetector(), Frame(1, 1, .1, self.image))
        self.assertTrue(obs.dark)
        self.assertEqual(self.r.step(.15, 1, obs).reason, "IMAGE TROP SOMBRE")
        self.link.read.return_value = replace(GOOD, front=25)
        self.assertEqual(self.r.step(.16, 1, obs).reason, "OBSTACLE <= 25 MM")
        self.assertEqual(self.r.sent, (0, 0))
        self.assertFalse(self.r.confirm(.17))

    def test_clear_confirmation_with_repeated_expiry(self):
        self.r = Rover(self.link)  # observation only
        self.r.planner.locked = True
        for i in range(1, 6):
            self.assertEqual(self.step(i, .141).reason, "VERIFIER LA VOIE")
            self.assertEqual(self.r.planner.empty, i)
            if i < 5:
                self.assertFalse(self.r.confirm(i/10+.145))
            self.assertEqual(self.step(i, .188).reason, "IMAGE PERIMEE")
            self.assertEqual(self.r.planner.empty, i)
            self.assertFalse(self.r.confirm(i/10+.189))
        self.step(6, .141)
        self.assertFalse(self.r.confirm(.790))  # expires between render and keypress
        self.step(7, .141)
        self.assertTrue(self.r.confirm(.845))
        for i in range(8, 12):
            self.assertEqual(self.step(i, .141).action, STOP)
            self.step(i, .188)
        self.assertEqual(self.step(12, .141).action, FORWARD)
        self.assertEqual(self.r.sent, (0, 0))
        self.assertTrue(all(call.args == (0, 0) for call in self.link.command.call_args_list))

    def test_expiry_still_disarms_and_vetoes_reset_progress(self):
        self.start()
        self.assertEqual(self.step(8, .185).action, STOP)
        self.assertFalse(self.r.until)
        self.assertEqual(self.r.sent, (0, 0))
        self.step(9, .12)
        self.assertEqual(self.r.sent, (0, 0))
        self.step(10, .19)  # a new inference arriving late
        self.assertEqual(self.r.planner.empty, 0)
        self.step(11, .14)
        self.step(11, .26)  # long gap
        self.assertEqual(self.r.planner.empty, 0)
        self.step(13, .14)
        self.link.read.return_value = replace(GOOD, front=0)
        self.assertEqual(self.step(13, .19).reason, "ECHO PERDU")
        self.assertEqual(self.r.planner.empty, 0)

    def test_lease_and_expiry(self):
        self.start()
        self.assertEqual(self.r.sent, (120, 120))
        for i in range(9, 38):
            self.step(i)
        self.assertEqual(self.r.sent, (120, 120))
        self.step(38)
        self.assertEqual(self.r.sent, (0, 0))

    def test_front_cutoff_mm(self):
        self.start()
        self.link.read.return_value = replace(GOOD, front=26)
        self.assertNotEqual(self.step(9).reason, "OBSTACLE <= 25 MM")
        for tick, distance in enumerate((25, 24, 20, 0), 10):
            with self.subTest(distance=distance):
                self.link.read.return_value = replace(GOOD, front=distance)
                expected = "OBSTACLE <= 25 MM" if distance else "ECHO PERDU"
                self.assertEqual(self.step(tick).reason, expected)
                self.assertEqual(self.r.sent, (0, 0))
                self.assertFalse(self.r.until)

    def test_safety_veto_and_no_restart(self):
        for sample in (None, replace(GOOD, front=0), replace(GOOD, front=25),
                       replace(GOOD, flags=8), replace(GOOD, flags=25),
                       replace(GOOD, ground=0), replace(GOOD, ground=142),
                       replace(GOOD, ground=115, flags=13)):
            self.r = Rover(self.link, True, True)
            self.link.read.return_value = GOOD
            self.start()
            self.link.read.return_value = sample
            self.assertEqual(self.step(9).action, STOP)
            self.link.read.return_value = GOOD
            for i in range(10, 18):
                self.step(i)
            self.assertEqual(self.r.sent, (0, 0))
            self.assertFalse(self.r.until)

    def test_image_and_operator_stops(self):
        for opt in (dict(lag=.3), dict(paused=True), dict(emergency=True)):
            self.r = Rover(self.link, True, True)
            self.start()
            self.assertEqual(self.step(9, **opt).action, STOP)
            self.assertFalse(self.r.until)

    def test_missing_ground_all_branches(self):
        model = FusionModel()
        for flags in itertools.product((False, True), repeat=5):
            kinds = frozenset(k for k, on in zip(("obstacle", "hole", "rim"), flags) if on)
            for mm in (270, 540):
                x = FusionInput(kinds, mm, None, flags[3], flags[4])
                possible = {model.predict(replace(x, ground_mm=g)) for g in range(55, 135)}
                self.assertEqual(model.predict(x),
                                 max(possible, key=("AVANCER","RALENTIR","VERIFIER").index))

    def test_firmware_models_match_golden_versions(self):
        for name in ("model.h", "hole_model.h", "obstacle_model.h", "vibra_features.h"):
            self.assertEqual((HEADERS/name).read_text(encoding="utf8"),
                             (HEADERS.parent/"RoverDrive"/name).read_text(encoding="utf8"))

    def test_five_models_in_observation(self):
        weights = ROOT / "vision/models/yolov8n.onnx"
        if not weights.is_file():
            self.skipTest("Installer les poids YOLOv8n pour tester les cinq modèles")
        from simulation import render_scene

        detector = MobileDetector(weights, fast_cpu=True)
        self.assertIsNotNone(detector.model)
        models = UnoModels()
        window = [(*xyz, 155) for xyz in replay_passes()["LISSE"][:50]]
        terrain = models.terrain(features(window))
        self.assertEqual(terrain, 0)
        rover = Rover(self.link)
        for tick, (scene, front, ground, rise, expected) in enumerate((
            ("vide", 650, 75, 0, "AVANCER"),
            ("trous", 650, 75, 0, "RALENTIR"),
            ("obstacles", 280, 75, 0, "VERIFIER"),
            ("vide", 650, 115, 40, "-"),
        ), 1):
            with self.subTest(scene=scene, ground=ground):
                image, _ = render_scene(0, scene, 640, 360)
                obs = analyse(detector, Frame(tick, 1, tick / 10, image))
                flags = 9 | (models.obstacle(front, 0) << 1) | (models.hole(ground, rise) << 2)
                self.link.read.return_value = Sample(tick, front, ground, terrain, flags, 0, 0)
                motion = rover.step(tick / 10 + .01, 1, obs)
                self.assertEqual(rover.action, expected)
                if ground == 115:
                    self.assertEqual(motion.reason, "DANGER SOL / MESURE")
                self.assertEqual(rover.sent, (0, 0))
                self.link.command.assert_called_with(0, 0)

    def test_udp_packets(self):
        key, poll, challenge = bytes(range(16)), b"12345678", b"abcdefgh"
        raw = struct.pack("<BBHHBBBB", 165, 15, 600, 65535, 0, 9, 0, 0)
        data = poll+challenge+raw+bytes([crc8(raw)])
        packet = data+digest(key, data, "sha256")
        self.assertEqual(decode(packet, key, poll), (GOOD, challenge))
        self.assertIsNone(decode(packet, key, b"replayed"))
        self.assertIsNone(decode(packet, key[::-1], poll))
        damaged = data[:-1]+bytes([data[-1]^1])
        self.assertIsNone(decode(damaged+digest(key, damaged, "sha256"), key, poll))
        with patch("rover.socket.socket") as sock:
            link = Link("127.0.0.1", key)
            link.poll, link.sent = poll, 1.
            link.sock.recv.side_effect = [packet, BlockingIOError(), BlockingIOError()]
            self.assertEqual(link.read(1.03), GOOD)
            link.command(80, 0)
            body = challenge + bytes([80, 0])
            link.sock.send.assert_any_call(body+digest(key, body, "sha256"))
            self.assertIsNone(link.read(1.25))
