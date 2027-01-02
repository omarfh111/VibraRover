"""Offline regression for simultaneous sonar and visual stops."""
from types import SimpleNamespace
from unittest.mock import Mock
import unittest

import numpy as np

from rover import Rover, Sample
from vision import Detection


class HazardLockTests(unittest.TestCase):
    def test_central_hole_requires_confirmation_even_during_sonar_stop(self):
        for front in (600, 210, 0, None):
            with self.subTest(front_mm=front):
                link = Mock()
                rover = Rover(link, enable=True, flat=True)
                image = np.zeros((360, 640, 3), dtype=np.uint8)
                hole = Detection("hole", (235, 145, 180, 165), "test")

                def tick(i, distance=600, items=()):
                    flags = 9 if distance == 600 else 19
                    link.read.return_value = (None if distance is None else
                                              Sample(i, distance, 65535, 0, flags, 0, 0))
                    obs = SimpleNamespace(generation=1, stamp=i / 10, items=items,
                                          image=image, visible=(True, True, True),
                                          margins=(0, 0))
                    rover.step(i / 10 + .01, 1, obs)

                for i in range(1, 8):
                    tick(i)
                rover.arm(.73)
                tick(8)
                self.assertGreater(min(rover.sent), 0)
                tick(9, front, (hole,))
                self.assertEqual(rover.sent, (0, 0))
                for i in range(10, 25):
                    tick(i)
                    self.assertEqual(rover.sent, (0, 0))

                # A must remain ineffective until the operator confirms with C.
                rover.arm(2.43)
                tick(25)
                self.assertEqual(rover.sent, (0, 0), "A accepted before C")
                self.assertTrue(rover.confirm(2.52))
                for i in range(26, 31):
                    tick(i)
                rover.arm(3.05)
                tick(31)
                self.assertGreater(min(rover.sent), 0)


if __name__ == "__main__":
    unittest.main()
