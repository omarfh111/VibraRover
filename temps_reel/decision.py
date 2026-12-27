"""Arbitrage de démonstration entre mesures locales et avis de la caméra."""

from collections import deque
from dataclasses import dataclass

from fusion import FusionInput, FusionModel


@dataclass(frozen=True)
class Decision:
    pwm: int
    reason: str
    source: str
    led: bool = False


class Supervisor:
    def __init__(self, models):
        self.models = models
        self.fusion = FusionModel()
        self.front_history = deque(maxlen=5)
        self.ground_history = deque(maxlen=3)
        self.front_blocked = True
        self.hole_reason = "SOL NON CONFIRME"
        self.clear_ground = 0

    def sample_ranges(self, front_mm, ground_mm):
        if front_mm is None:
            self.front_history.clear()
            self.front_blocked = True
        else:
            self.front_history.append(front_mm)
            if front_mm <= 200:
                self.front_blocked = True
            elif front_mm >= 230:
                self.front_blocked = False
        if ground_mm is None:
            self.ground_history.clear()
            self.hole_reason = "SOL NON CONFIRME"
            self.clear_ground = 0
            return
        self.ground_history.append(ground_mm)
        if ground_mm >= 135:
            self.hole_reason = "TROU MESURE"
            self.clear_ground = 0
        elif len(self.ground_history) == 3 and self.models.hole(ground_mm, ground_mm - self.ground_history[0]):
            self.hole_reason = "TROU PAR ARBRE"
            self.clear_ground = 0
        elif ground_mm <= 100:
            self.clear_ground += 1
            if self.clear_ground >= 3:
                self.hole_reason = None
        else:
            self.clear_ground = 0

    def decide(self, terrain, imu_ok, vision_kinds, age_ms):
        if not imu_ok:
            return Decision(0, "IMU PERDUE", "Capteur")
        if not self.ground_history:
            return Decision(0, "MESURE DU SOL PERDUE", "Capteur")
        if self.hole_reason:
            source = "Arbre int8" if self.hole_reason == "TROU PAR ARBRE" else "Capteur"
            return Decision(0, self.hole_reason, source)
        if not self.front_history:
            return Decision(0, "ECHO PERDU", "Capteur")
        if self.front_blocked:
            return Decision(0, "OBSTACLE A 20 CM", "Capteur")
        if not 0 <= age_ms <= 500:
            return Decision(0, "ATTENTE IMAGE CAMERA", "Securite vision")
        front = self.front_history[-1]
        approach = (self.models.obstacle(front, self.front_history[0] - front)
                    if len(self.front_history) == 5 else front <= 350)
        action = self.fusion.predict(FusionInput(
            frozenset(vision_kinds), front, self.ground_history[-1], approach, terrain == "LISSE",
        ))
        pwm, reason = {
            "AVANCER": (155, "AVANCE"),
            "RALENTIR": (95, "PRUDENCE VISION" if vision_kinds else "ALLURE REDUITE"),
            "VERIFIER": (0, "ARRET POUR VERIFICATION"),
        }[action]
        # Le modèle appris peut renforcer la prudence. Il ne lève pas un arrêt
        # local et ne peut pas accélérer quand l'arbre d'approche est actif.
        if pwm == 155 and (approach or terrain != "LISSE"):
            pwm, reason = 95, "ALLURE REDUITE"
        return Decision(pwm, reason, "Fusion vision + capteurs", terrain == "RUGUEUX" and pwm > 0)
