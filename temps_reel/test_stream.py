import sys
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vision"))
from stream import CameraError, Stream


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
            first.release.assert_called_once()
            reconnect.set()
            self.assertGreater(wait_for(3).generation, old.generation)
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
