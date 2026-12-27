"""Inférence sur PC du modèle de fusion exporté en JSON."""

import json
from dataclasses import dataclass
from pathlib import Path

FEATURES = ("vision_obstacle", "vision_ouverture", "vision_rebord", "avant_mm", "sol_mm",
            "approche_arbre", "terrain_prudent")
ARTIFACT = Path(__file__).with_name("fusion_vision.json")


@dataclass(frozen=True)
class FusionInput:
    vision_kinds: frozenset[str]
    front_mm: int
    ground_mm: int
    approach_hint: bool
    smooth_terrain: bool

    def vector(self):
        return (
            int("obstacle" in self.vision_kinds), int("hole" in self.vision_kinds),
            int("rim" in self.vision_kinds), self.front_mm, self.ground_mm,
            int(self.approach_hint), int(not self.smooth_terrain),
        )


class FusionModel:
    def __init__(self, path=ARTIFACT):
        artifact = json.loads(path.read_text(encoding="utf-8"))
        if artifact["schema"] != 1 or artifact["features"] != list(FEATURES):
            raise ValueError("Contrat du modèle de fusion incompatible")
        self.nodes = artifact["nodes"]

    def predict(self, observation):
        values = observation.vector()
        index = 0
        for _ in self.nodes:
            node = self.nodes[index]
            if "action" in node:
                return node["action"]
            index = node["left"] if values[node["feature"]] <= node["threshold"] else node["right"]
        raise ValueError("Arbre de fusion invalide")
