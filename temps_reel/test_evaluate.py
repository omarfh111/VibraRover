import tempfile
from pathlib import Path
import unittest
from evaluate import read_labels, score


class EvaluationTests(unittest.TestCase):
    def test_each_detection_matches_at_most_once(self):
        box = (10, 20, 30, 40)
        far = (200, 30, 5, 10)
        counts = score([box, far], [box, box])
        self.assertEqual((counts["tp"], counts["fp"], counts["fn"]), (1, 1, 1))
        self.assertEqual(score([], [box, far])["false_alarms"], 1)
        self.assertEqual(score([box], [far])["tp"], 0)

    def test_missing_labels_are_not_negatives(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"label.txt"
            with self.assertRaises(FileNotFoundError):
                read_labels(path, 200, 100)
            path.write_text("")
            self.assertEqual(read_labels(path, 200, 100), [])
            path.write_text("0 .5 .5 .5 .2")
            self.assertEqual(read_labels(path, 200, 100), [(50, 40, 100, 20)])
            path.write_text("0 nan .5 .5 .2")
            with self.assertRaises(ValueError):
                read_labels(path, 200, 100)
