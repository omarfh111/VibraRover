import sys
import time
import unittest
from email.message import Message
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vision"))
from stream import CameraError, PhoneMJPEG, Stream


class PhoneTests(unittest.TestCase):
    def setUp(self):
        self.jpeg = cv2.imencode(".jpg", np.full((40, 60, 3), 128, np.uint8))[1].tobytes()

    def part(self, jpeg):
        return (b"\r\n--Test123\r\nContent-Type: image/jpeg\r\nContent-Length: "
                + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg)

    def camera(self, data, chunk=65536):
        raw = BytesIO(data)
        response = Mock(headers=Message())
        response.headers["Content-Type"] = "multipart/x-mixed-replace;boundary=Test123"
        response.read1.side_effect = lambda size: raw.read(min(size, chunk))
        return PhoneMJPEG(Mock(), response)

    def test_fragmented_and_coalesced_frames(self):
        for chunk in (7, 65536):
            cam = self.camera(self.part(self.jpeg)*2, chunk)
            for _ in range(2):
                ok, image = cam.read()
                self.assertTrue(ok)
                self.assertEqual(image.shape, (40, 60, 3))
            with self.assertRaises(CameraError):
                cam.read()
            cam.release()
            cam.connection.close.assert_called_once()
            cam.response.close.assert_called_once()

    def test_broken_frames_are_never_published(self):
        frame = self.part(self.jpeg)
        for data in (frame[:-5], self.part(self.jpeg[:-2]), self.part(self.jpeg[2:]),
                     self.part(self.jpeg[:-12]+frame), frame.replace(b"Test123", b"wrong"),
                     frame.replace(b"Content-Length: ", b"Content-Length: 999999999")):
            with self.assertRaises(CameraError):
                self.camera(data).read()


class StreamTests(unittest.TestCase):
    def test_recovery_clears_old_frame_and_changes_generation(self):
        image = np.zeros((40, 60, 3), np.uint8)
        opened, disconnect, reconnect, done = (Event() for _ in range(4))
        first, second = Mock(), Mock()

        def fail():
            disconnect.wait(3)
            raise OSError("lost")

        def next_camera():
            opened.set()
            reconnect.wait(3)
            return second

        def read_second():
            done.wait(3)
            return False, None

        first.read.side_effect = lambda sequence=iter([1, 2]): (
            (True, image) if next(sequence, None) else fail())
        second.read.side_effect = lambda sequence=iter([1]): (
            (True, image) if next(sequence, None) else read_second())
        sources = iter([None, first, None, second])

        def opener(_):
            entry = next(sources, None)
            if entry is None:
                raise CameraError("offline")
            return next_camera() if entry is second else entry

        stream = Stream("test", opener, retry=.005)
        try:
            def wait_for(sequence):
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    current = stream.latest()
                    if current and current.sequence == sequence:
                        return current
                    time.sleep(.005)
                self.fail("No fresh frame")

            old = wait_for(2)
            disconnect.set()
            self.assertTrue(opened.wait(2))
            self.assertIsNone(stream.latest())
            self.assertEqual(stream.error, "FLUX INTERROMPU")
            first.release.assert_called_once()
            reconnect.set()
            self.assertGreater(wait_for(3).generation, old.generation)
            self.assertEqual(stream.error, "")
        finally:
            disconnect.set()
            reconnect.set()
            done.set()
            stream.close()
        second.release.assert_called_once()
        self.assertIsNone(stream.latest())

    def test_shutdown_interrupts_backoff(self):
        attempted = Event()

        def offline(_):
            attempted.set()
            raise CameraError("offline")

        stream = Stream("test", offline, retry=20)
        self.assertTrue(attempted.wait(1))
        start = time.monotonic()
        stream.close()
        self.assertLess(time.monotonic()-start, 1)
