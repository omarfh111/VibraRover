from pathlib import Path
import sys
import unittest
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vision"))
from mobile import MobileDetector, resize_image
from vision import Detection


class MobileTests(unittest.TestCase):
    def setUp(self):
        self.detector = MobileDetector()

    def test_live_cpu_keeps_yolo_coordinates_and_confidence(self):
        from unittest.mock import Mock
        image = np.zeros((360, 640, 3), np.uint8)
        predictions = np.zeros((1, 84, 2), np.float32)
        predictions[0, :5, 0] = (320, 320, 100, 80, .90)
        self.detector.model = Mock()
        self.detector.model.forward.return_value = predictions
        expected = self.detector._recognize_objects(image)
        self.assertEqual(expected[0].bbox, (270, 140, 100, 80))
        self.detector.input_name = "images"
        self.detector.model.run.return_value = [predictions]
        self.assertEqual(self.detector._recognize_objects(image), expected)
        inputs = self.detector.model.run.call_args.args[1]
        np.testing.assert_array_equal(inputs["images"], self.detector.model.setInput.call_args.args[0])

    def test_uneven_interior_on_coloured_surfaces(self):
        for color in [(205, 60, 60), (60, 75, 226), (196, 63, 157)]:
            for x in (140, 335, 482):
                with self.subTest(color=color, x=x):
                    frame = np.full((360, 640, 3), color, np.uint8)
                    cv2.ellipse(frame, (x, 230), (91, 37), 0, 0, 360, (48,)*3, -1)
                    cv2.ellipse(frame, (x, 246), (66, 21), 0, 0, 360, (94,)*3, -1)
                    items = self.detector.detect_mobile(frame)
                    self.assertEqual([i.kind for i in items], ["hole"])
                    bx, _, w, h = items[0].bbox
                    self.assertAlmostEqual(bx+w/2, x, delta=4)
                    self.assertGreater(h, 65)

    def test_thin_sloped_border_is_uncertain_not_a_hole(self):
        for h in (4, 8, 10):
            frame = np.full((360, 640, 3), 178, np.uint8)
            points = [(120, 360-h), (500, 362-h), (500, 359), (120, 359)]
            cv2.fillConvexPoly(frame, np.array(points), (12,)*3)
            self.assertEqual([i.kind for i in self.detector.detect_mobile(frame)], ["unknown"])

    def test_bright_interior_requires_adaptive_threshold(self):
        for color in [(90, 80, 250), (253, 95, 86), (120, 249, 80)]:
            for x in (225, 370):
                frame = np.full((360, 640, 3), color, np.uint8)
                cv2.ellipse(frame, (x, 211), (183, 74), 0, 0, 360, (75, 80, 122), -1)
                cv2.ellipse(frame, (x, 240), (116, 45), 0, 0, 360, (160, 177, 191), -1)
                holes = [d.bbox for d in self.detector.detect_mobile(frame) if d.kind == "hole"]
                self.assertEqual(len(holes), 1)
                left, top, width, height = holes[0]
                self.assertAlmostEqual(left+width/2, x, delta=5)
                self.assertGreater(top+height, 280)

    def test_bright_flat_panel_and_highlights_do_not_make_openings(self):
        frame = np.full((360, 640, 3), (242, 115, 82), np.uint8)
        cv2.rectangle(frame, (110, 190), (431, 300), (186, 174, 156), -1)
        cv2.circle(frame, (527, 239), 48, (248, 248, 248), -1)
        self.assertFalse(any(d.kind == "hole" for d in self.detector.detect_mobile(frame)))

    def test_borders_seams_shadows_and_flat_floor(self):
        for level in (70, 145, 220):
            gray = np.full((360, 640), level, np.uint8)
            gray[:, :70] = 5
            gray[-9:, :] = 15
            cv2.line(gray, (160, 280), (620, 243), 10, 7)
            cv2.ellipse(gray, (350, 190), (80, 37), 0, 0, 360, level-14, -1)
            frame = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
            self.assertEqual(self.detector.detect_mobile(frame), [])

    def test_opening_at_different_scales_and_clipping(self):
        for w, h in [(640, 360), (320, 480), (480, 360)]:
            for x in (.25, .5, .75):
                for y in (.68, .97, 1.06, 1.12):
                    with self.subTest(w=w, x=x, y=y):
                        frame = np.full((h, w, 3), 185, np.uint8)
                        cv2.ellipse(frame, (int(w*x), int(h*y)), (int(.18*w), int(.15*h)),
                                    0, 0, 360, (46, 46, 46), -1)
                        items = self.detector.detect_mobile(frame)
                        self.assertEqual([d.kind for d in items], ["hole"])
                        bx, by, bw, bh = items[0].bbox
                        self.assertAlmostEqual(bx+bw/2, w*x, delta=.03*w)
                        if y > .9:
                            self.assertGreaterEqual(by+bh, h-2)

    def test_outer_lane_and_colour_without_coco(self):
        frame = np.full((360, 640, 3), 170, np.uint8)
        cv2.rectangle(frame, (500, 160), (620, 295), (15, 120, 235), -1)
        self.assertEqual(self.detector.detect_mobile(frame)[0].kind, "obstacle")
        self.detector.model = object()
        obj = Detection("obstacle", (560, 160, 66, 150), "test", .9)
        self.detector._recognize_objects = lambda frame: [obj]
        self.assertEqual(self.detector.detect_mobile(frame), [obj])
        self.assertEqual(resize_image(np.zeros((960, 480, 3), np.uint8)).shape, (480, 240, 3))

    def test_large_vertical_foreground_without_yolo(self):
        for x, color in [(0, (40, 187, 60)), (290, (190, 95, 44))]:
            frame = np.full((360, 640, 3), 145, np.uint8)
            frame[:, x:x+315] = color
            items = self.detector.detect_mobile(frame)
            self.assertEqual([i.kind for i in items], ["obstacle"])
            self.assertEqual(items[0].bbox, (x, 0, 315, 360))
        frame[:] = 145
        frame[160:] = color
        self.assertEqual(self.detector.detect_mobile(frame), [])

    def test_low_score_needs_ground_contact_and_area_regardless_of_class(self):
        frame = np.full((360, 640, 3), 145, np.uint8)
        self.detector.model = object()
        box = (55, 70, 160, 240)
        for name in ("chaise", "velo"):
            self.detector._recognize_objects = lambda frame: [
                Detection("obstacle", box, name, .31),
                Detection("obstacle", box, name, .29),
                Detection("obstacle", (0, 15, 240, 100), name, .42),
                Detection("obstacle", (120, 310, 20, 22), name, .45)]
            self.assertEqual(self.detector.detect_mobile(frame),
                             [Detection("obstacle", box, "Obstacle possible", .31)])

    def test_uncertain_class_keeps_obstacle_geometry(self):
        frame = np.full((360, 640, 3), 145, np.uint8)
        self.detector.model = object()
        for box, score in (((590, 310, 50, 50), .56), ((590, 345, 50, 15), .9)):
            self.detector._recognize_objects = lambda frame: [
                Detection("obstacle", box, "bateau", score)]
            self.assertEqual(self.detector.detect_mobile(frame),
                             [Detection("obstacle", box, "Obstacle possible", score)])

    def test_tall_dark_corner_is_not_a_hole(self):
        frame = np.full((360, 640, 3), 160, np.uint8)
        cv2.ellipse(frame, (630, 360), (240, 240), 0, 0, 360, (40, 40, 40), -1)
        self.assertEqual(self.detector.detect_mobile(frame), [])
        frame[:] = 160
        cv2.ellipse(frame, (630, 360), (110, 80), 0, 0, 360, (40, 40, 40), -1)
        self.assertEqual(self.detector.detect_mobile(frame)[0].kind, "unknown")

    def test_small_or_straight_side_fragments_remain_uncertain(self):
        for w, h in [(640, 360), (320, 240)]:
            frame = np.full((h, w, 3), 175, np.uint8)
            cv2.ellipse(frame, (w//24, h*2//3), (w//14, h//25), 0, 0, 360, (48,)*3, -1)
            for mirror in (frame, cv2.flip(frame, 1)):
                self.assertEqual([d.kind for d in self.detector.detect_mobile(mirror)], ["unknown"])
            frame[:] = 175
            points = np.array([(0, h//2), (w//3, h//2), (w//5, 3*h//4), (0, 3*h//4)])
            cv2.fillConvexPoly(frame, points, (48,)*3)
            for mirror in (frame, cv2.flip(frame, 1)):
                self.assertEqual([d.kind for d in self.detector.detect_mobile(mirror)], ["unknown"])

    def test_small_compact_opening_and_elongated_shadow(self):
        frame = np.full((360, 640, 3), 160, np.uint8)
        cv2.ellipse(frame, (230, 215), (75, 12), 0, 0, 360, (55, 55, 55), -1)
        cv2.ellipse(frame, (400, 230), (12, 7), 0, 0, 360, (55, 55, 55), -1)
        items = self.detector.detect_mobile(frame)
        self.assertEqual(len(items), 1)
        self.assertGreater(items[0].bbox[0], 380)
        self.assertEqual(items[0].kind, "hole")
