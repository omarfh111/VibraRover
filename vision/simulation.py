"""Scènes synthétiques reproductibles pour tester la détection VibraRover."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from math import sin
from pathlib import Path

import cv2
import numpy as np


SCENARIOS = ("mixte", "obstacles", "trous", "vide", "ombre")


@dataclass(frozen=True)
class Truth:
    kind: str
    bbox: tuple[int, int, int, int]
    label: str


def render_scene(
    frame_index: int = 0,
    scenario: str = "mixte",
    width: int = 960,
    height: int = 540,
) -> tuple[np.ndarray, list[Truth]]:
    """Rend une image BGR sans annotations et les positions réelles des cibles."""
    if scenario not in SCENARIOS:
        raise ValueError(f"Scénario inconnu : {scenario}")
    if width < 160 or height < 90:
        raise ValueError("La taille minimale de la simulation est de 160 × 90 pixels.")

    frame = np.empty((height, width, 3), dtype=np.uint8)
    phase = frame_index / 42
    light = round(13 * sin(phase / 2))
    horizon = round(height * 0.35)
    for start, end, shades in ((0, horizon, (190, 167)), (horizon, height, (156, 197))):
        gradient = np.linspace(shades[0] + light, shades[1] + light, end - start)
        frame[start:end] = gradient[:, None, None] + np.array([0, 3, 7])

    def point(x: float, y: float) -> tuple[int, int]:
        return round(x * width), round(y * height)

    def polygon(vertices: list[tuple[float, float]], color: tuple[int, int, int]) -> np.ndarray:
        pixels = np.array([point(x, y) for x, y in vertices], dtype=np.int32)
        cv2.fillConvexPoly(frame, pixels, color, cv2.LINE_AA)
        return pixels

    def ellipse(
        x: float, y: float, rx: float, ry: float, color: tuple[int, int, int]
    ) -> tuple[int, int, int, int]:
        center = point(x, y)
        axes = point(rx, ry)
        cv2.ellipse(frame, center, axes, 0, 0, 360, color, -1, cv2.LINE_AA)
        return center[0] - axes[0], center[1] - axes[1], 2 * axes[0] + 1, 2 * axes[1] + 1

    grout = (143 + light, 146 + light, 149 + light)
    for x in (-0.55, -0.16, 0.25, 0.50, 0.75, 1.16, 1.55):
        cv2.line(frame, point(0.5 + (x - 0.5) * 0.15, 0.35), point(x, 1), grout, 1, cv2.LINE_AA)
    for y in (0.35, 0.42, 0.52, 0.66, 0.86):
        cv2.line(frame, point(0, y), point(1, y), grout, 1, cv2.LINE_AA)

    truth: list[Truth] = []
    drift = 0.029 * sin(phase)
    approach = 1 + 0.15 * sin(phase / 1.5)

    def box(
        x: float,
        y: float,
        label: str,
        faces: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
    ) -> None:
        x += drift
        w = 0.073 * approach
        h = 0.074 * approach
        ox = 0.034 * approach
        oy = 0.042 * approach
        ellipse(x + ox / 2, y + 0.007, w + ox / 2 + 0.022, 0.019, (127, 130, 134))
        front_left, front_right = (x - w, y), (x + w, y)
        top_left, top_right = (x - w, y - h), (x + w, y - h)
        depth_left, depth_right = (x - w + ox, y - h - oy), (x + w + ox, y - h - oy)
        depth_bottom = (x + w + ox, y - oy)
        top = polygon([top_left, top_right, depth_right, depth_left], faces[0])
        front = polygon([top_left, top_right, front_right, front_left], faces[1])
        side = polygon([top_right, depth_right, depth_bottom, front_right], faces[2])
        outline = np.concatenate((top, front, side))
        truth.append(Truth("obstacle", cv2.boundingRect(outline), label))

    if scenario in ("mixte", "obstacles"):
        box(0.24, 0.69, "Caisse bleue", ((220, 163, 77), (193, 115, 36), (154, 88, 27)))
        box(0.74, 0.75, "Caisse orange", ((70, 163, 236), (46, 124, 220), (32, 92, 176)))

    if scenario in ("mixte", "trous"):
        x = 0.49 - drift
        y = 0.83
        rx, ry = 0.087 * approach, 0.047 * approach
        ellipse(x, y, rx * 1.16, ry * 1.26, (130, 132, 137))
        ellipse(x, y - 0.002, rx * 1.08, ry * 1.12, (164, 170, 173))
        cavity = ellipse(x, y, rx, ry, (26, 30, 34))
        ellipse(x, y + ry * 0.34, rx * 0.76, ry * 0.50, (42, 46, 50))
        truth.append(Truth("hole", cavity, "Trou au sol"))

    if scenario == "trous":
        x, y = 0.74 + drift, 0.64
        polygon(
            [(x - 0.10, y), (x + 0.10, y), (x + 0.075, y + 0.095), (x - 0.075, y + 0.095)],
            (146, 152, 163),
        )
        ellipse(x, y, 0.10, 0.055, (178, 187, 193))
        cavity = ellipse(x, y, 0.082, 0.041, (22, 26, 30))
        truth.append(Truth("hole", cavity, "Interieur d'un bac vide"))

    if scenario == "ombre":
        polygon(
            [(0.0, 0.76), (0.65 + drift, 0.70), (0.80 + drift, 0.74), (0.0, 0.82)],
            (47, 50, 54),
        )

    return frame, truth


def draw_truth(frame: np.ndarray, targets: list[Truth]) -> np.ndarray:
    """Surimprime les cibles attendues pour inspecter la simulation seule."""
    result = frame.copy()
    for target in targets:
        x, y, w, h = target.bbox
        color = (255, 232, 125)
        cv2.rectangle(result, (x, y), (x + w - 1, y + h - 1), color, 2)
        cv2.putText(
            result, target.label, (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (24, 26, 29), 2,
            cv2.LINE_AA,
        )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulation visuelle de VibraRover")
    parser.add_argument("--scenario", choices=SCENARIOS, default="mixte")
    parser.add_argument("--frame", type=int, default=0, help="Index de la première image")
    parser.add_argument("--truth", action="store_true", help="Afficher les positions attendues")
    parser.add_argument("--output", type=Path, help="Enregistrer une image au lieu d'ouvrir la fenêtre")
    args = parser.parse_args()

    scenario = args.scenario
    index = args.frame
    show_truth = args.truth
    if args.output:
        frame, targets = render_scene(index, scenario)
        if show_truth:
            frame = draw_truth(frame, targets)
        success, encoded = cv2.imencode(args.output.suffix, frame)
        if not success:
            parser.error("Impossible d'encoder l'image de simulation.")
        args.output.write_bytes(encoded.tobytes())
        return

    print("1 Mixte | 2 Obstacles | 3 Trous | 4 Vide | 5 Ombre")
    print("Espace : pause | V : cibles attendues | Q ou Echap : quitter")
    window = "VibraRover - Simulation"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    paused = False
    try:
        while True:
            frame, targets = render_scene(index, scenario)
            if show_truth:
                frame = draw_truth(frame, targets)
            cv2.putText(
                frame, f"Scenario : {scenario}", (16, 34), cv2.FONT_HERSHEY_SIMPLEX,
                0.72, (35, 38, 42), 2, cv2.LINE_AA,
            )
            cv2.imshow(window, frame)
            key = cv2.waitKey(33) & 0xFF
            if key in (27, ord("q")) or cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                break
            if ord("1") <= key <= ord("5"):
                scenario = SCENARIOS[key - ord("1")]
            if key == ord("v"):
                show_truth = not show_truth
            if key == ord(" "):
                paused = not paused
            if not paused:
                index += 1
    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
