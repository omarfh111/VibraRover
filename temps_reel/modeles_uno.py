"""Relecture des arbres int8 provenant des en-têtes Arduino versionnés."""

import csv
import re
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADERS = ROOT / "uno" / "arduino" / "VibraRoverUno"
EXAMPLES = ROOT / "uno" / "modeles"
TERRAIN = ("LISSE", "RUGUEUX", "SOUPLE", "AUTRE")


def read_array(path, name):
    match = re.search(rf"\b{name}\[\]\s+\w+\s*=\s*\{{([\d,\s]+)\}}",
                      path.read_text(encoding="utf-8"))
    if match is None:
        raise ValueError(f"Table {name} introuvable dans {path.name}")
    return tuple(int(value) for value in match[1].split(","))


def clamp(value):
    return max(-128, min(127, value))


def trunc_div(value, divisor):
    return value // divisor if value >= 0 else -((-value) // divisor)


def predict(tree, inputs):
    index = 0
    for _ in range(len(tree)):
        feature = tree[index]
        if feature & 128:
            return feature & 3
        cut = tree[index + 1]
        cut = cut if cut < 128 else cut - 256
        index = index + 3 if inputs[feature] <= cut else tree[index + 2]
    raise ValueError("Arbre incorrect : aucun nœud terminal atteint")


def features(samples):
    if len(samples) != 50:
        raise ValueError("La fenêtre de l'Uno contient 50 échantillons")
    values = []
    for axis in range(3):
        axis_values = [row[axis] for row in samples]
        mean_delta = (sum(abs(b - a) for a, b in zip(axis_values, axis_values[1:])) + 24) // 49
        values.extend((max(axis_values) - min(axis_values), mean_delta))
    return (*values, (sum(row[3] for row in samples) + 25) // 50)


class UnoModels:
    def __init__(self):
        self.scale = read_array(HEADERS / "model.h", "modelScale")
        self.terrain_tree = read_array(HEADERS / "model.h", "modelTree")
        self.obstacle_tree = read_array(HEADERS / "obstacle_model.h", "tree")
        self.hole_tree = read_array(HEADERS / "hole_model.h", "tree")

    def terrain(self, values):
        quantized = tuple(clamp((value >> self.scale[2 * i]) - self.scale[2 * i + 1] - 128)
                          for i, value in enumerate(values))
        return predict(self.terrain_tree, quantized)

    def obstacle(self, distance, closing):
        return bool(predict(self.obstacle_tree, (clamp(distance // 16 - 128),
                                                 clamp(trunc_div(closing, 4)))))

    def hole(self, ground, rise):
        return bool(predict(self.hole_tree, (clamp(ground // 2 - 128), clamp(trunc_div(rise, 2)))))


class TerrainWindow:
    def __init__(self):
        self.samples = deque(maxlen=50)
        self.number = 0

    def push(self, sample, pwm):
        self.samples.append((*sample, pwm))
        self.number += 1
        if self.number >= 50 and self.number % 25 == 0:
            return features(self.samples)
        return None


def replay_passes():
    """Un passage brut synthétique livré par classe, à 100 Hz."""
    result = {name: [] for name in TERRAIN}
    with (EXAMPLES / "golden_raw.csv").open(encoding="utf-8", newline="") as file:
        for passage, _, x, y, z, _ in list(csv.reader(file))[1:]:
            for name in result:
                if passage == f"demo_test_{name}_00":
                    result[name].append(tuple(map(int, (x, y, z))))
    if any(len(rows) < 50 for rows in result.values()):
        raise ValueError("Passages de démonstration manquants ou trop courts.")
    return result
