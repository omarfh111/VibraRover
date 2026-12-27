import csv
import unittest

import cv2

from decision import Supervisor
from modeles_uno import EXAMPLES, TerrainWindow, UnoModels
from simuler import Bench, Detector, render_scene


class CompatibilityTests(unittest.TestCase):
    def test_uno_exported_trees(self):
        models = UnoModels()
        for filename, predict, expected in (
            ("golden_vectors.csv", models.terrain, 192),
            ("obstacle_golden.csv", models.obstacle, 900),
            ("hole_golden.csv", models.hole, 900),
        ):
            with self.subTest(file=filename):
                with (EXAMPLES / filename).open(encoding="utf-8", newline="") as file:
                    cases = [tuple(map(int, row)) for row in list(csv.reader(file))[1:]]
                self.assertEqual(len(cases), expected)
                for *inputs, target in cases:
                    actual = predict(inputs) if filename == "golden_vectors.csv" else predict(*inputs)
                    self.assertEqual(actual, target)

    def test_windows_follow_uno_stride(self):
        window = TerrainWindow()
        computed = []
        for index in range(100):
            out = window.push((index, index * 2, -index), 95)
            if out is not None:
                computed.append((index + 1, out))
        features = (49, 1, 98, 2, 49, 1, 95)
        self.assertEqual(computed, [(50, features), (75, features), (100, features)])

    def test_camera_cannot_override_a_local_stop(self):
        controller = Supervisor(UnoModels())
        for _ in range(5):
            controller.sample_ranges(650, 75)
        self.assertEqual(controller.decide("LISSE", True, {"rim"}, 0).pwm, 95)
        self.assertEqual(controller.decide("LISSE", True, {"rim"}, 501).pwm, 0)
        for distance, ground in ((200, 75), (None, 75), (650, None), (650, 150)):
            controller.sample_ranges(distance, ground)
            with self.subTest(distance=distance, ground=ground):
                self.assertEqual(controller.decide("LISSE", True, set(), 0).pwm, 0)

    def test_changing_only_the_image_changes_the_action(self):
        controller = Supervisor(UnoModels())
        for _ in range(5):
            controller.sample_ranges(650, 75)
        detector = Detector(hole_threshold=175)
        for scenario, pwm in (("vide", 155), ("trous", 95)):
            frame, _ = render_scene(0, scenario, 640, 360)
            kinds = {item.kind for item in detector.detect_mobile(frame)}
            with self.subTest(scenario=scenario):
                motion = controller.decide("LISSE", True, kinds, 0)
                self.assertEqual((motion.pwm, motion.source), (pwm, "Fusion vision + capteurs"))
        for _ in range(5):
            controller.sample_ranges(280, 75)
        motion = controller.decide("LISSE", True, {"obstacle"}, 0)
        self.assertEqual((motion.pwm, motion.reason), (0, "ARRET POUR VERIFICATION"))

    def test_complete_replay(self):
        cv2.setNumThreads(1)
        bench = Bench()
        while bench.step():
            pass
        self.assertEqual(len(bench.rows), 1800)
        required = {
            ("OBSTACLE A 20 CM", "Capteur", 0),
            ("TROU PAR ARBRE", "Arbre int8", 0),
            ("TROU MESURE", "Capteur", 0),
            ("MESURE DU SOL PERDUE", "Capteur", 0),
            ("ECHO PERDU", "Capteur", 0),
            ("PRUDENCE VISION", "Fusion vision + capteurs", 95),
            ("ARRET POUR VERIFICATION", "Fusion vision + capteurs", 0),
            ("AVANCE", "Fusion vision + capteurs", 155),
        }
        self.assertTrue(required <= {(r["decision"], r["source"], r["pwm"]) for r in bench.rows})
        self.assertTrue(any(row["led"] and row["sol"] == "RUGUEUX" for row in bench.rows))
        self.assertTrue(any(row["scenario"] == "Camera deconnectee"
                            and row["vision"] == "indisponible" and row["pwm"] == 0
                            for row in bench.rows))
        self.assertGreater(bench.distance, 1.0)
        self.assertEqual((bench.rows[-1]["decision"], bench.rows[-1]["pwm"]),
                         ("PARCOURS TERMINE", 0))


if __name__ == "__main__":
    unittest.main()
