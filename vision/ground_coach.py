"""Ground-referenced suggestions for a hand-moved phone on a flat test floor."""

from dataclasses import dataclass
from math import atan2, degrees, radians, tan

import cv2
import numpy as np


MARKER_MM = 65
MARKERS = {0: (25, 38), 1: (120, 38), 2: (25, 158), 3: (120, 158)}
CORNER_OFFSETS = np.array(((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), dtype=float)
HEADINGS = (0, -15, 15, -22.5, 22.5, -30, 30, -45, 45)


def marker_dictionary():
    return cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)


def write_board(path):
    from PIL import Image, ImageDraw, ImageFont

    pixels_per_mm = 12
    board = Image.new("L", (210 * pixels_per_mm, 297 * pixels_per_mm), 255)
    draw = ImageDraw.Draw(board)
    font = ImageFont.load_default(size=36)
    draw.text((25 * pixels_per_mm, 18 * pixels_per_mm),
              "VibraRover floor reference | Print at 100% | Black square: 65 mm", fill=0, font=font)
    dictionary = marker_dictionary()
    for marker_id, (x, y) in MARKERS.items():
        marker = cv2.aruco.generateImageMarker(dictionary, marker_id, MARKER_MM * pixels_per_mm)
        board.paste(Image.fromarray(marker), (x * pixels_per_mm, y * pixels_per_mm))
    board.save(path, resolution=pixels_per_mm * 25.4)


@dataclass
class FloorPose:
    matrix: np.ndarray
    rotation: np.ndarray
    translation: np.ndarray
    center: np.ndarray
    forward: np.ndarray

    def ground_hit(self, pixel):
        ray = self.rotation.T @ np.linalg.solve(self.matrix, (*pixel, 1.0))
        if ray[2] <= 0 or -self.center[2] / ray[2] > 3.0:
            return None
        offset = -self.center[2] * ray[:2] / ray[2]
        right = np.array((-self.forward[1], self.forward[0]))
        return np.array((offset @ right, offset @ self.forward))

    def ground_pixel(self, point):
        lateral, forward = point
        right = np.array((-self.forward[1], self.forward[0]))
        world = self.center[:2] + lateral * right + forward * self.forward
        return self.floor_pixel(world)

    def floor_pixel(self, world):
        camera = self.rotation @ np.array((*world, 0.0)) + self.translation
        if camera[2] <= 0:
            return None
        pixel = self.matrix @ camera
        return tuple(np.rint(pixel[:2] / pixel[2]).astype(int))


@dataclass
class Guidance:
    label: str
    note: str
    ahead_cm: int | None
    guide: tuple | None = None


class GroundCoach:
    def __init__(self, fov=70.0, marker_cm=6.5, rover_cm=24.0, lookahead_cm=80.0,
                 camera_height_cm=None, camera_tilt=30.0, margin_cm=8.0, stop_cm=10.0, turn_cm=35.0):
        self.fov = fov
        self.clearance = (rover_cm / 2 + margin_cm) / 100
        self.lookahead = lookahead_cm / 100
        self.stop_distance = stop_cm / 100
        self.turn_distance = turn_cm / 100
        self.camera_height_cm = camera_height_cm
        self.camera_tilt = camera_tilt
        scale = marker_cm / (MARKER_MM * 100)
        self.page = np.array(((0, 0), (210, 0), (210, 297), (0, 297))) * scale
        self.marker_points = {
            marker_id: (np.array((x, y, 0)) + MARKER_MM * CORNER_OFFSETS) * scale
            for marker_id, (x, y) in MARKERS.items()
        }
        self.detector = None if camera_height_cm is not None else cv2.aruco.ArucoDetector(marker_dictionary())
        self.pending = None
        self.confirmed_frames = 0

    def camera_matrix(self, shape):
        height, width = shape[:2]
        focal = width / (2 * tan(radians(self.fov) / 2))
        return np.array(((focal, 0, width / 2), (0, focal, height / 2), (0, 0, 1)))

    def calibrate_tilt(self, shape, pixel_y, forward_cm):
        matrix = self.camera_matrix(shape)
        ray_angle = atan2(pixel_y - matrix[1, 2], matrix[1, 1])
        tilt = degrees(atan2(self.camera_height_cm, forward_cm) - ray_angle)
        if not -15 <= tilt <= 65:
            return None
        self.camera_tilt = tilt
        self.pending = None
        self.confirmed_frames = 0
        return tilt

    def assumed_floor(self, shape):
        """Use a user-measured height and pitch in a phone-relative floor frame."""
        tilt = radians(self.camera_tilt)
        sine, cosine = np.sin(tilt), np.cos(tilt)
        rotation = np.array(((1, 0, 0), (0, sine, cosine), (0, -cosine, sine)))
        center = np.array((0, 0, -self.camera_height_cm / 100))
        return FloorPose(self.camera_matrix(shape), rotation, -rotation @ center, center, np.array((0., -1.)))

    def track_floor(self, frame):
        if self.detector is None:
            return self.assumed_floor(frame.shape), ()
        corners, ids, _ = self.detector.detectMarkers(frame)
        if ids is None:
            return None, ()
        visible = {
            int(marker_id): points.reshape(4, 2) for marker_id, points in zip(ids.ravel(), corners)
            if marker_id in self.marker_points and cv2.contourArea(points) >= 120
        }
        if len(visible) < 2:
            return None, tuple(visible.values())

        matrix = self.camera_matrix(frame.shape)
        world = np.concatenate([self.marker_points[marker] for marker in visible])
        pixels = np.concatenate(list(visible.values()))
        found, rvecs, tvecs, errors = cv2.solvePnPGeneric(world, pixels, matrix, None, flags=cv2.SOLVEPNP_IPPE)
        if found:
            for angles, position, error in zip(rvecs, tvecs, errors.ravel()):
                rotation, _ = cv2.Rodrigues(angles)
                translation = position.ravel()
                center = -rotation.T @ translation
                optical_axis = rotation[2]
                forward = optical_axis[:2]
                depths = (world @ rotation.T + translation)[:, 2]
                if (-2.5 < center[2] < -0.08 and 0.12 < optical_axis[2] < 0.94
                        and error <= 3.0 and np.all(depths > 0)):
                    pose = FloorPose(matrix, rotation, translation, center, forward / np.linalg.norm(forward))
                    return pose, tuple(visible.values())
        return None, tuple(visible.values())

    def choose_heading(self, pose, obstacles, shape, headings):
        """Test straight segments against projected obstacle footprints and visible floor."""
        height, width = shape[:2]
        for degrees in headings:
            angle = radians(degrees)
            forward = np.array((np.sin(angle), np.cos(angle)))
            side = np.array((forward[1], -forward[0]))
            end = self.lookahead * forward
            edges = (pose.ground_pixel(end + self.clearance * side),
                     pose.ground_pixel(end - self.clearance * side))
            if any(pixel is None or not (0 <= pixel[0] < width and 0 <= pixel[1] < height) for pixel in edges):
                continue
            along = np.clip(obstacles @ forward, 0, self.lookahead)
            distances = np.linalg.norm(obstacles - along[:, None] * forward, axis=1)
            if np.all(distances > self.clearance):
                return degrees, (pose.ground_pixel(end * 0.45), pose.ground_pixel(end))
        return None, None

    def choose_scan(self, pose, obstacles, ahead, shape):
        """Find a visible gap to look toward when no driving segment fits."""
        if np.any(np.linalg.norm(obstacles, axis=1) <= self.clearance):
            return None

        height, width = shape[:2]
        step = 0.01
        limit = ahead * tan(radians(self.fov) / 2) * 1.5
        offsets = np.arange(-limit, limit + step, step)
        nearby = obstacles[np.abs(obstacles[:, 1] - ahead) <= self.clearance, 0]
        gap_size = max(0.04, self.clearance * 0.55)
        gaps = []
        for sign in (-1, 1):
            candidates = offsets[offsets * sign >= self.clearance / 2]
            visible = []
            for offset in candidates:
                pixel = pose.ground_pixel((offset, ahead))
                if (pixel is not None and 2 <= pixel[0] < width - 2 and 2 <= pixel[1] < height - 2
                        and np.all(np.abs(nearby - offset) > step)):
                    visible.append(offset)
            for gap in np.split(visible, np.where(np.diff(visible) > step * 1.5)[0] + 1):
                if len(gap) * step >= gap_size:
                    gaps.append((len(gap), sign, float(np.mean(gap))))
        if not gaps:
            return None

        _, sign, offset = max(gaps)
        angle = degrees(atan2(abs(offset), ahead))
        return sign * max(10, min(45, 5 * round(angle / 5)))

    def update(self, frame, boxes):
        pose, markers = self.track_floor(frame)
        heading, guide, ahead_cm = None, None, None
        pivot = False
        unavailable = "HOLD"
        note = "Keep at least two floor markers visible"
        if pose is not None:
            footprints = []
            unavailable = "NO ROUTE"
            note = "No clear heading in view"
            sheet = None
            if markers:
                page = tuple(pose.floor_pixel(point) for point in self.page)
                if all(point is not None for point in page):
                    sheet = np.asarray(page, dtype=np.float32)
            for left, top, right, bottom in boxes:
                if bottom < frame.shape[0] * 0.25:
                    continue
                if sheet is not None and is_floor_reference((left, top, right, bottom), sheet, markers):
                    continue
                span = [pose.ground_hit((x, bottom)) for x in (left, right)]
                if any(point is None for point in span):
                    continue
                if np.linalg.norm(span[0] - span[1]) > 3 or min(point[1] for point in span) > 2.5:
                    continue
                count = max(2, int(np.ceil(np.linalg.norm(span[0] - span[1]) / 0.025)) + 1)
                footprints.extend(np.linspace(*span, count))

            obstacles = np.asarray(footprints).reshape(-1, 2)
            front = (np.abs(obstacles[:, 0]) <= self.clearance) & (obstacles[:, 1] >= 0)
            ahead = np.min(obstacles[front, 1], initial=np.inf)
            if np.isfinite(ahead):
                ahead_cm = round(100 * ahead)
            if ahead <= self.stop_distance:
                unavailable = "STOP"
                note = f"Obstacle within {self.stop_distance * 100:g} cm ahead"
            elif ahead <= self.turn_distance:
                heading, guide = self.choose_heading(pose, obstacles, frame.shape, HEADINGS[1:])
                if heading is None:
                    heading = self.choose_scan(pose, obstacles, ahead, frame.shape)
                    pivot = heading is not None
            else:
                heading, guide = self.choose_heading(pose, obstacles[:0], frame.shape, HEADINGS[:1])

        candidate = (heading, pivot)
        if candidate != self.pending:
            self.pending = candidate
            self.confirmed_frames = 0
        self.confirmed_frames += 1
        if heading is None:
            return Guidance(unavailable, note, ahead_cm), markers
        if self.confirmed_frames < 3:
            return Guidance("HOLD", "Checking the next heading", ahead_cm), markers
        if heading == 0:
            return Guidance("CLEAR", f"No blocking detection within {self.turn_distance * 100:g} cm", ahead_cm, guide), markers
        label = "LEFT" if heading < 0 else "RIGHT"
        note = f"Pivot {abs(heading):g} deg and recheck" if pivot else f"Turn {abs(heading):g} deg"
        return Guidance(label, note, ahead_cm, guide), markers


def is_floor_reference(box, sheet, markers):
    left, top, right, bottom = box
    area = (right - left) * (bottom - top)
    if area <= 0:
        return False
    rectangle = np.array(((left, top), (right, top), (right, bottom), (left, bottom)), dtype=np.float32)
    inside_sheet, _ = cv2.intersectConvexConvex(rectangle, sheet)
    if inside_sheet < 0.65 * area:
        return False
    covered_markers = 0
    for marker in markers:
        intersection, _ = cv2.intersectConvexConvex(rectangle, marker)
        if intersection >= 0.85 * cv2.contourArea(marker):
            covered_markers += 1
    return covered_markers >= 2 or (covered_markers == 1 and inside_sheet >= 0.9 * area)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate the printable A4 floor-reference board.")
    parser.add_argument("output", help="Destination PDF path")
    write_board(parser.parse_args().output)
