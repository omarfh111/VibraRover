import json
from math import nan
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulation/controllers/vibrarover"))
from contract import CLASSES, WINDOW_SAMPLES, FEATURE_NAMES, featurize
from hazard_tree import predict_hazard
from navigation import COMPACT_ROUND_COURSE, Navigator
from rover_logic import Odometry, WHEEL_RADIUS_M, terrain_speed


class ContractTests(unittest.TestCase):
    def test_notebook_uses_the_same_code(self):
        contract = (ROOT / "simulation/controllers/vibrarover/contract.py").read_text()
        nb = json.loads((ROOT / "training/VibraRover_entrainement_Kaggle.ipynb").read_text(encoding="utf-8"))
        self.assertTrue(any("".join(cell["source"]).rstrip() == contract.rstrip() for cell in nb["cells"]))

    def test_constant_window(self):
        features = featurize([(0.0, 0.0, 9.81, 0.125)] * WINDOW_SAMPLES)
        self.assertEqual(len(features), len(FEATURE_NAMES))
        self.assertEqual(features[:-1], [0.0] * 9)
        self.assertAlmostEqual(features[-1], 0.125)
        with self.assertRaises(ValueError):
            featurize([])

    def test_population_statistics(self):
        values = [0.0, 2.0] * (WINDOW_SAMPLES // 2)
        features = featurize([(x, 0.0, 9.81, 0.125) for x in values])
        self.assertEqual(features[:3], [1.0, 2.0, 2.0])


class RoverPolicyTests(unittest.TestCase):
    def test_obstacle_prioritizes_a_pivot_over_every_surface(self):
        for surface in (*CLASSES, None):
            nav = Navigator()
            motion = nav.update(surface, Odometry(), 0.21, 0.8, 0.8, 0.0)
            self.assertEqual(motion.phase, "decale")
            self.assertLess(motion.left, 0.0)
            self.assertGreater(motion.right, 0.0)
            self.assertAlmostEqual(motion.left + motion.right, 0.0)
            self.assertEqual(motion.led, surface == "rugueux")

    def test_invalid_distance_prevents_motion(self):
        motion = Navigator().update("lisse", Odometry(), nan, 0.8, 0.8, 0.0)
        self.assertEqual((motion.left, motion.right), (0.0, 0.0))
        self.assertEqual(motion.state, "CAPTEUR INDISPONIBLE")

    def test_picks_clearer_side(self):
        nav = Navigator()
        motion = nav.update("lisse", Odometry(), 0.21, 0.3, 0.8, 0.0)
        self.assertEqual(nav.side, -1)
        self.assertGreater(motion.left, 0.0)
        self.assertLess(motion.right, 0.0)

    def test_first_route_blocked_at_entry_tries_other_side(self):
        nav = Navigator()
        odom = Odometry()
        nav.update("rugueux", odom, 0.21, 0.8, 0.8, 0.0)
        odom.yaw = 1.57
        motion = nav.update("rugueux", odom, 0.15, 0.8, 0.8, 1.0)
        self.assertEqual(motion.state, "CONTOURNEMENT DROITE")
        self.assertEqual(nav.attempted, {-1, 1})
        odom.yaw = -1.57
        motion = nav.update("rugueux", odom, 0.15, 0.8, 0.8, 2.0)
        self.assertEqual(motion.phase, "bloque")
        self.assertEqual((motion.left, motion.right), (0.0, 0.0))

    def test_roughness_slows_and_lights_led(self):
        normal = terrain_speed("lisse")
        rough = terrain_speed("rugueux")
        self.assertGreater(normal[1], rough[1])
        nav = Navigator()
        self.assertFalse(nav.update("lisse", Odometry(), 0.8, 0.8, 0.8, 0.0).led)
        self.assertTrue(nav.update("rugueux", Odometry(), 0.8, 0.8, 0.8, 0.0).led)

    def test_odometry(self):
        odom = Odometry()
        speed = odom.update(1.0, 1.0, 0.1)
        self.assertAlmostEqual(odom.x, WHEEL_RADIUS_M)
        self.assertAlmostEqual(odom.y, 0.0)
        self.assertAlmostEqual(speed, WHEEL_RADIUS_M / 0.1)

    def test_yaw_follows_gyroscope_when_wheels_slip(self):
        odom = Odometry()
        odom.update(-1.0, 1.0, 0.10, yaw_rate=0.40)
        self.assertAlmostEqual(odom.yaw, 0.04)
        self.assertAlmostEqual(odom.x, 0.0)


class HazardTreeTests(unittest.TestCase):
    def test_tree_classes_and_priority(self):
        self.assertEqual(predict_hazard(600, 75), "LIBRE")
        self.assertEqual(predict_hazard(120, 75), "OBSTACLE")
        self.assertEqual(predict_hazard(600, 250), "TROU")
        self.assertEqual(predict_hazard(120, 250), "TROU")

    def test_compact_round_course_sizes_its_detour_to_hazard(self):
        hole_nav = Navigator(COMPACT_ROUND_COURSE)
        block_nav = Navigator(COMPACT_ROUND_COURSE)
        default_nav = Navigator()
        odom = Odometry(x=0.7)
        hole_nav.update("lisse", odom, 0.8, 0.9, 0.9, 0.0, ground=0.30)
        block_nav.update("lisse", odom, 0.22, 0.9, 0.9, 0.0)
        default_nav.update("lisse", odom, 0.22, 0.9, 0.9, 0.0)
        self.assertAlmostEqual(hole_nav.pending[0].y, 0.37)
        self.assertAlmostEqual(hole_nav.pending[2].x - hole_nav.pending[1].x, 0.09)
        self.assertAlmostEqual(block_nav.pending[0].y, 0.52)
        self.assertAlmostEqual(default_nav.pending[0].y, 0.66)
        self.assertAlmostEqual(default_nav.pending[1].x - block_nav.pending[1].x, 0.10)

    def test_hole_triggers_turn_even_when_front_is_clear(self):
        nav = Navigator()
        motion = nav.update("lisse", Odometry(x=1.0), 0.8, 0.9, 0.9, 0.0, ground=0.28)
        self.assertEqual((motion.phase, motion.detected, motion.active), ("decale", "TROU", "TROU"))
        self.assertLess(motion.left * motion.right, 0.0)
        self.assertAlmostEqual(nav.obstacle_edge_x, 1.225)

class ModelTests(unittest.TestCase):
    def test_golden_vectors(self):
        from int8_model import Int8Model, interpreter_class

        try:
            interpreter_class()
        except RuntimeError:
            self.skipTest("Optional TFLite runtime not installed.")
        for directory in (ROOT / "simulation/model", ROOT / "validation/v0"):
            with self.subTest(export=directory.name):
                self.check_export(Int8Model(directory), directory)

    def check_export(self, model, directory):
        vectors = json.loads((directory / "golden_vectors.json").read_text())
        self.assertEqual({entry["true_label"] for entry in vectors}, set(CLASSES))
        for entry in vectors:
            q, logits, predicted = model.infer(entry["features_raw"])
            self.assertEqual(q.tolist(), entry["features_int8"])
            self.assertEqual(logits.tolist(), entry["logits_int8"])
            self.assertEqual(predicted, entry["expected_label_int8"])


if __name__ == "__main__":
    unittest.main()
