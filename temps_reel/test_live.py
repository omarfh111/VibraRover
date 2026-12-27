import json
import tempfile
import unittest
import time
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import cv2
import numpy as np

from live import Controller, Journal, analyse, run_live
from dashboard import render
from mobile import MobileDetector
from stream import Frame
from steering import RIGHT, STOP


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.c = Controller()
        self.image = np.full((360, 640, 3), 170, np.uint8)
        cv2.ellipse(self.image, (140, 338), (95, 60), 0, 0, 360, (28, 28, 28), -1)
        self.detector = MobileDetector()

    def move(self, seq, gen=1, **opts):
        t = seq * .1
        obs = analyse(self.detector, Frame(seq, gen, t, self.image))
        return self.c.step(t+.01, gen, obs, **opts)

    def test_reconnect_stale_and_pause(self):
        for i in range(1, 7):
            m = self.move(i)
        self.assertEqual(m.action, RIGHT)
        self.assertTrue(self.c.planner.locked)
        self.assertEqual(self.c.step(.7, None, None).action, STOP)
        old = analyse(self.detector, Frame(6, 1, .6, self.image))
        self.assertEqual(self.c.step(.71, 2, old).action, STOP)
        self.assertEqual(self.move(8, 2).action, STOP)
        self.assertEqual(self.move(9, 2).action, STOP)
        self.assertEqual(self.move(10, 2).action, RIGHT)
        self.assertEqual(self.move(11, 2, paused=True).action, STOP)
        self.assertEqual(self.move(12, 2).action, STOP)
        self.assertTrue(self.c.planner.locked)
        self.assertEqual(self.c.step(2, 1, old).action, STOP)

    def test_sensor_and_user_stop_from_turn(self):
        for kwargs in (dict(front=190),dict(ground=150),dict(imu=False),dict(emergency=True)):
            self.c = Controller()
            for seq in range(1, 8):
                m = self.move(seq)
            self.assertEqual(m.action, RIGHT)
            veto = self.move(8, **kwargs)
            self.assertEqual((veto.action, veto.left, veto.right), (STOP, 0, 0))

    def test_dashboard_and_rotating_status(self):
        self.c.step(0, None, None, paused=True)
        row = dict(camera_fps=0., detection_fps=0., age_ms=None)
        for preview in (None, self.image, self.image.transpose(1, 0, 2)):
            self.assertEqual(render(self.c, row, preview=preview).shape, (690, 1180, 3))
        with tempfile.TemporaryDirectory() as root:
            j = Journal(Path(root)/"demo.csv")
            try:
                j.append(row)
                j.rows = 10000
                j.append(dict(row, age_ms=42))
                self.assertEqual(json.loads(j.status.read_text())["age_ms"], 42)
                self.assertTrue(j.path.with_suffix(".previous.csv").exists())
            finally:
                j.close()

    def test_standby_never_submits_inference_or_records_source(self):
        with tempfile.TemporaryDirectory() as root, patch("live.Stream") as stream, \
                patch("live.MobileDetector") as model, patch("live.cv2") as ui:
            path = Path(root)/"status.csv"
            stream.return_value.latest.side_effect = lambda: Frame(1, 1, time.monotonic(), self.image)
            ui.waitKey.side_effect = [ord("e"), ord("r"), ord("q")]
            ui.getWindowProperty.return_value = 1
            ui.getNumberOfCPUs.return_value = 4
            run_live(SimpleNamespace(modele_vision=None, csv=path, attente=True, source="hidden"))
            model.return_value.detect_mobile.assert_not_called()
            self.assertNotIn("hidden", path.read_text())
            self.assertIn("ARRET URGENCE", path.read_text())
            self.assertTrue(json.loads(path.with_suffix(".json").read_text())["pause"])
            stream.return_value.close.assert_called_once()
