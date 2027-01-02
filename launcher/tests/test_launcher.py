"""Verify command boundaries without hardware, network access or GUI."""
import hashlib
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from launcher import runtime as rt


class LauncherTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.team = Path(folder.name) / "team.onnx"
        self.demo = Path(folder.name) / "demo.onnx"
        self.fetch = self.stub(rt, "urlopen")
        self.stub(rt, "TEAM_MODEL", self.team)
        self.stub(rt, "DEMO_MODEL", self.demo)
        self.stub(rt, "prepare_python", return_value="python")
        self.call = self.stub(rt.subprocess, "call", return_value=0)

    def stub(self, *args, **kwargs):
        target = patch.object(*args, **kwargs)
        self.addCleanup(target.stop)
        return target.start()

    def launch(self, mode, source=""):
        return rt.launch(mode, source, report=lambda _: None)

    @patch.dict(os.environ, VIBRAROVER_FUSION_SOURCE="0")
    def test_bench_does_not_inherit_camera(self):
        self.launch("headless")
        self.assertEqual(self.call.call_args.args[0], ["python", "-B", rt.SIM, "--sans-fenetre"])
        self.assertNotIn("VIBRAROVER_FUSION_SOURCE", self.call.call_args.kwargs["env"])
        self.fetch.assert_not_called()

    def test_camera_only_uses_simulator(self):
        self.team.write_bytes(b"team")
        for source, expected in (("0", "0"), ("http://phone:8080/", "http://phone:8080/video"),
                                 ("rtsp://phone:9000/live", "rtsp://phone:9000/live")):
            self.launch("camera", source)
            command = self.call.call_args.args[0]
            self.assertEqual(command[2:6], [rt.SIM, "--continu", "--modele-vision", self.team])
            self.assertEqual(self.call.call_args.kwargs["env"]["VIBRAROVER_FUSION_SOURCE"], expected)
        self.fetch.assert_not_called()

    def test_reject_bad_sources(self):
        for source in ("", "-1", "http://user:pw@phone", "http://host:99999", "file:///local"):
            with self.assertRaises(rt.SetupError):
                self.launch("camera", source)
        self.call.assert_not_called()

    def test_rover_never_falls_back_to_camera_download(self):
        self.demo.write_bytes(b"demo")
        with self.assertRaises(rt.SetupError):
            self.launch("rover")
        self.fetch.assert_not_called()
        self.call.assert_not_called()

    def test_physical_mode_leaves_prompts_to_original_driver(self):
        self.team.write_bytes(b"team")
        self.launch("rover")
        self.assertEqual(self.call.call_args.args[0], ["python", "-B", "temps_reel/rover.py"])

    def test_validate_before_install_and_reuse_offline(self):
        self.stub(rt, "DEMO_SIZE", 4)
        self.stub(rt, "DEMO_SHA", hashlib.sha256(b"demo").hexdigest())
        self.fetch.side_effect = [io.BytesIO(b"bad!"), io.BytesIO(b"demo")]
        with self.assertRaises(rt.SetupError):
            self.launch("camera", "0")
        self.assertFalse(self.demo.exists())
        self.call.assert_not_called()
        for _ in range(2):
            self.launch("camera", "0")
            self.assertIn(self.demo, self.call.call_args.args[0])
        self.assertEqual(self.fetch.call_count, 2)
        self.assertFalse(self.team.exists())
