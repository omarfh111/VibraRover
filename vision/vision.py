"""Detection d'obstacles et d'ouvertures sombres pour VibraRover."""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class Detection:
    kind: str
    bbox: tuple[int, int, int, int]
    label: str
    score: float | None = None


# Ordre des classes COCO etabli par les poids YOLOv8n.
COCO_LABELS = (
    "personne", "velo", "voiture", "moto", "avion", "bus", "train", "camion",
    "bateau", "feu de circulation", "borne incendie", "panneau stop", "parcmetre",
    "banc", "oiseau", "chat", "chien", "cheval", "mouton", "vache", "elephant",
    "ours", "zebre", "girafe", "sac a dos", "parapluie", "sac a main", "cravate",
    "valise", "frisbee", "skis", "snowboard", "ballon", "cerf-volant",
    "batte de baseball", "gant de baseball", "skateboard", "planche de surf",
    "raquette", "bouteille", "verre a vin", "tasse", "fourchette", "couteau",
    "cuillere", "bol", "banane", "pomme", "sandwich", "orange", "brocoli",
    "carotte", "hot-dog", "pizza", "beignet", "gateau", "chaise", "canape",
    "plante en pot", "lit", "table", "toilettes", "televiseur", "ordinateur",
    "souris", "telecommande", "clavier", "telephone", "micro-ondes", "four",
    "grille-pain", "evier", "refrigerateur", "livre", "horloge", "vase",
    "ciseaux", "peluche", "seche-cheveux", "brosse a dents",
)


class Detector:
    object_threshold = .35

    def __init__(
        self,
        model_path: str | Path | None = None,
        hole_threshold: int = 65,
        *,
        fast_cpu: bool = False,
    ):
        if not 0 <= hole_threshold <= 255:
            raise ValueError("Le seuil des zones sombres doit etre compris entre 0 et 255.")
        self.hole_threshold = hole_threshold
        self.input_name = None
        if model_path and fast_cpu:
            try:
                import onnxruntime as ort
            except ImportError:
                print("ONNX Runtime indisponible, utilisation de OpenCV.")
            else:
                # Leave CPU time for camera decoding, telemetry and rendering.
                options = ort.SessionOptions()
                options.intra_op_num_threads = min(4, max(1, cv2.getNumberOfCPUs()))
                options.add_session_config_entry("session.intra_op.allow_spinning", "0")
                self.model = ort.InferenceSession(str(model_path), options,
                                                  providers=["CPUExecutionProvider"])
                self.input_name = self.model.get_inputs()[0].name
                return
        self.model = cv2.dnn.readNetFromONNX(str(model_path)) if model_path else None

    def detect(self, frame: np.ndarray) -> list[Detection]:
        detections = self._recognize_objects(frame) if self.model is not None else []
        for obstacle in self._find_colored_obstacles(frame):
            if not any(_overlap_fraction(obstacle.bbox, item.bbox) > 0.50 for item in detections):
                detections.append(obstacle)
        return [*detections, *self._find_dark_openings(frame)]

    def detect_mobile(self, frame: np.ndarray) -> list[Detection]:
        """Détecte dans l'image courante, sans référence de piste."""
        height, width = frame.shape[:2]
        gray = cv2.medianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 5)
        openings = []
        thresholds = [*range(47, self.hole_threshold, 12), self.hole_threshold]
        for threshold in thresholds:
            openings.extend(self._opening_contours(gray, threshold, min_contrast=22))
        result = []
        for candidate in sorted(openings, key=lambda item: item.bbox[2] * item.bbox[3], reverse=True):
            if not any(_overlap_fraction(candidate.bbox, item.bbox) > 0.55 for item in result):
                result.append(candidate)
        for candidate in self._find_rim_candidates(gray):
            if not any(_overlap_fraction(candidate.bbox, item.bbox) > 0.55 for item in result):
                result.append(candidate)
        objects = self._recognize_objects(frame) if self.model is not None else []
        for item in objects:
            x, y, w, h = item.bbox
            if 0.15 * width <= x + w / 2 <= 0.85 * width and y + h >= 0.56 * height:
                if item.score >= 0.45:
                    result.append(item)
        return result

    @staticmethod
    def _find_rim_candidates(gray: np.ndarray) -> list[Detection]:
        """Repère les rebords elliptiques, sans conclure sur la profondeur."""
        height, width = gray.shape
        edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 12, 36)
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, _kernel(3))
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        candidates = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if (len(contour) < 35 or min(w, h) < 18 or y + h < 0.48 * height
                    or x < 3 or y < 3 or x + w > width - 3 or y + h > height - 3
                    or not 0.004 * width * height <= w * h <= 0.22 * width * height):
                continue
            (cx, cy), (axis1, axis2), angle = cv2.fitEllipse(contour)
            if min(axis1, axis2) < 14 or min(axis1, axis2) / max(axis1, axis2) < 0.25:
                continue
            points = contour[:, 0, :] - (cx, cy)
            theta = np.deg2rad(angle)
            u = (points[:, 0] * np.cos(theta) + points[:, 1] * np.sin(theta)) / (axis1 / 2)
            v = (-points[:, 0] * np.sin(theta) + points[:, 1] * np.cos(theta)) / (axis2 / 2)
            consistent = np.abs(np.hypot(u, v) - 1) <= 0.10
            sectors = np.floor((np.arctan2(v[consistent], u[consistent]) + np.pi) * (6 / np.pi))
            if np.mean(consistent) >= 0.83 and len(np.unique(sectors % 12)) >= 10:
                candidates.append(Detection("rim", (x, y, w, h), "Rebord a verifier"))
        return candidates

    def _recognize_objects(self, frame: np.ndarray) -> list[Detection]:
        height, width = frame.shape[:2]
        input_size = 640
        scale = input_size / max(width, height)
        resized_width = max(1, round(width * scale))
        resized_height = max(1, round(height * scale))
        left = (input_size - resized_width) // 2
        top = (input_size - resized_height) // 2
        image = np.full((input_size, input_size, 3), 114, np.uint8)
        image[top:top + resized_height, left:left + resized_width] = cv2.resize(
            frame, (resized_width, resized_height)
        )
        blob = cv2.dnn.blobFromImage(image, 1 / 255, swapRB=True)
        if self.input_name is not None:
            predictions = self.model.run(None, {self.input_name: blob})[0][0].T
        else:
            self.model.setInput(blob)
            predictions = self.model.forward()[0].T
        class_ids = np.argmax(predictions[:, 4:], axis=1)
        scores = predictions[np.arange(len(predictions)), class_ids + 4]
        boxes, labels, confidences = [], [], []
        for index in np.flatnonzero(scores >= self.object_threshold):
            cx, cy, box_width, box_height = predictions[index, :4]
            x1 = max(0, round((cx - box_width / 2 - left) / scale))
            y1 = max(0, round((cy - box_height / 2 - top) / scale))
            x2 = min(width, round((cx + box_width / 2 - left) / scale))
            y2 = min(height, round((cy + box_height / 2 - top) / scale))
            if x2 <= x1 or y2 <= y1:
                continue
            boxes.append((x1, y1, x2 - x1, y2 - y1))
            labels.append(COCO_LABELS[class_ids[index]])
            confidences.append(float(scores[index]))
        if not boxes:
            return []
        keep = cv2.dnn.NMSBoxes(boxes, confidences, self.object_threshold, 0.45)
        return [
            Detection("obstacle", boxes[i], labels[i], confidences[i])
            for i in np.asarray(keep).ravel()
        ]

    def _find_colored_obstacles(self, frame: np.ndarray) -> list[Detection]:
        height, width = frame.shape[:2]
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (0, 85, 65), (179, 255, 255))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, _kernel(3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, _kernel(7))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        results = []
        frame_area = width * height
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if not 0.0035 * frame_area <= area <= 0.22 * frame_area:
                continue
            if y + h < 0.42 * height or w * h > 0.30 * frame_area:
                continue
            edges = sum((x <= 1, y <= 1, x + w >= width - 1, y + h >= height - 1))
            if edges >= 2:
                continue
            if area < 0.35 * w * h or min(w, h) < 12:
                continue
            results.append(Detection("obstacle", (x, y, w, h), "Obstacle possible"))
        return results

    def _find_dark_openings(self, frame: np.ndarray) -> list[Detection]:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.medianBlur(gray, 5)
        return self._opening_contours(gray, self.hole_threshold, min_contrast=30)

    @staticmethod
    def _opening_contours(gray: np.ndarray, threshold: int, min_contrast: int) -> list[Detection]:
        height, width = gray.shape
        dark = cv2.inRange(gray, 0, threshold)
        dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, _kernel(5))
        contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        frame_area = width * height
        results = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            area = cv2.contourArea(contour)
            if not 0.0025 * frame_area <= area <= 0.16 * frame_area:
                continue
            if x <= 1 or y <= 1 or x + w >= width - 1 or y + h >= height - 1:
                continue
            if y + h < 0.42 * height or not 0.4 <= w / h <= 5:
                continue
            hull_area = cv2.contourArea(cv2.convexHull(contour))
            if area < 0.50 * w * h or area < 0.80 * hull_area:
                continue
            # Une ouverture doit avoir un interieur sombre et un pourtour plus clair.
            # On calcule le contraste localement pour ignorer les coins et cadres noirs.
            margin = max(3, round(min(w, h) * 0.11))
            left, top = max(0, x - margin), max(0, y - margin)
            right, bottom = min(width, x + w + margin), min(height, y + h + margin)
            patch = gray[top:bottom, left:right]
            interior = np.zeros(patch.shape, np.uint8)
            cv2.drawContours(interior, [contour - (left, top)], -1, 255, cv2.FILLED)
            ring = cv2.subtract(cv2.dilate(interior, _kernel(2 * margin + 1)), interior)
            inside_values = patch[interior != 0]
            ring_values = patch[ring != 0]
            if not ring_values.size or np.median(ring_values) - np.median(inside_values) < min_contrast:
                continue
            results.append(Detection("hole", (x, y, w, h), "Trou possible"))
        return results


def _kernel(size: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def _overlap_fraction(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[0] + a[2], b[0] + b[2])
    y2 = min(a[1] + a[3], b[1] + b[3])
    overlap = max(0, x2 - x1) * max(0, y2 - y1)
    return overlap / min(a[2] * a[3], b[2] * b[3])
