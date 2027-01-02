"""Keep auto startup honest and avoid hiding bad INT8 artifacts."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "simulation/controllers/vibrarover"))
from int8_model import RuntimeUnavailable, load_model_for_mode


class StartupTests(unittest.TestCase):
    def test_auto_prefers_installed_runtime(self):
        with patch("int8_model.Int8Model") as create:
            self.assertEqual(load_model_for_mode(Path("."), "auto"), ("int8", create.return_value, None))
            create.assert_called_once()

    def test_auto_demo_when_runtime_is_missing(self):
        with patch("int8_model.Int8Model", side_effect=RuntimeUnavailable("no runtime")):
            self.assertEqual(load_model_for_mode(Path("."), "auto"), ("demo", None, "no runtime"))
            with self.assertRaises(RuntimeUnavailable):
                load_model_for_mode(Path("."), "int8")

    def test_corrupt_model_is_not_silently_ignored(self):
        with patch("int8_model.Int8Model", side_effect=ValueError("bad model")):
            with self.assertRaises(ValueError):
                load_model_for_mode(Path("."), "auto")

    def test_explicit_demo_never_loads_tensorflow(self):
        with patch("int8_model.Int8Model") as create:
            self.assertEqual(load_model_for_mode(Path("."), "demo"), ("demo", None, None))
            create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
