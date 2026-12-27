"""Load a notebook export, keep preprocessing identical, classify by argmax."""
import json
from pathlib import Path

from contract import CLASSES, FEATURE_NAMES, SAMPLE_HZ, STRIDE_SAMPLES, WINDOW_SAMPLES


class RuntimeUnavailable(RuntimeError):
    """Optional inference libraries are missing from the controller's Python."""


def load_model_for_mode(directory, mode):
    if mode == "demo":
        return "demo", None, None
    if mode not in ("auto", "int8"):
        raise ValueError(f"Mode Webots inconnu : {mode!r} (auto, demo ou int8)")
    try:
        return "int8", Int8Model(directory), None
    except RuntimeUnavailable as exc:
        if mode == "int8":
            raise
        return "demo", None, str(exc)


def interpreter_class():
    try:
        from ai_edge_litert.interpreter import Interpreter
        return Interpreter
    except ImportError:
        try:
            from tflite_runtime.interpreter import Interpreter
            return Interpreter
        except ImportError:
            try:
                from tensorflow.lite.python.interpreter import Interpreter
                return Interpreter
            except ImportError as exc:
                raise RuntimeUnavailable(
                    "Runtime LiteRT manquant dans le Python de Webots. "
                    "Installez ai-edge-litert ou tensorflow dans cet environnement."
                ) from exc


class Int8Model:
    def __init__(self, directory):
        try:
            import numpy as np
        except ImportError as exc:
            raise RuntimeUnavailable("NumPy manquant dans le Python de Webots.") from exc

        self.np = np
        directory = Path(directory)
        self.metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        m = self.metadata
        required = {
            "schema_version": 1, "classes": list(CLASSES), "feature_names": list(FEATURE_NAMES),
            "sample_hz": SAMPLE_HZ, "window_samples": WINDOW_SAMPLES, "stride_samples": STRIDE_SAMPLES,
        }
        for name, value in required.items():
            if m.get(name) != value:
                raise ValueError(f"Contrat modèle incompatible : {name}")
        self.origin = m["data_origin"]
        if self.origin not in {"synthetic", "real"}:
            raise ValueError("Origine des données inconnue")
        self.mean = np.asarray(m["normalization"]["mean"], dtype=np.float32)
        self.scale = np.asarray(m["normalization"]["scale"], dtype=np.float32)
        if (self.mean.shape != (len(FEATURE_NAMES),) or self.scale.shape != self.mean.shape
                or not np.isfinite(self.mean).all() or not np.isfinite(self.scale).all()
                or not (self.scale > 0).all()):
            raise ValueError("Normalisation invalide")
        self.interpreter = interpreter_class()(
            model_path=str(directory / "classifier_int8.tflite"), num_threads=1
        )
        self.interpreter.allocate_tensors()
        self.input_detail = self.interpreter.get_input_details()[0]
        self.output_detail = self.interpreter.get_output_details()[0]
        for name, detail, size in [
            ("input", self.input_detail, len(FEATURE_NAMES)),
            ("output", self.output_detail, len(CLASSES)),
        ]:
            scale, zero = detail["quantization"]
            if (detail["dtype"] != np.int8 or tuple(detail["shape"]) != (1, size) or scale <= 0
                    or m[name]["dtype"] != "int8" or abs(scale - m[name]["scale"]) > 1e-8
                    or zero != m[name]["zero_point"]):
                raise ValueError(f"Tenseur {name} incompatible avec les métadonnées int8")

    def infer(self, raw_features):
        np = self.np
        z = (np.asarray(raw_features, dtype=np.float32) - self.mean) / self.scale
        scale, zero = self.input_detail["quantization"]
        q = np.clip(np.rint(z / scale) + zero, -128, 127).astype(np.int8)
        self.interpreter.set_tensor(self.input_detail["index"], q.reshape(1, -1))
        self.interpreter.invoke()
        logits = self.interpreter.get_tensor(self.output_detail["index"])[0].copy()
        return q, logits, CLASSES[int(np.argmax(logits))]

    def predict(self, raw_features):
        return self.infer(raw_features)[2]
