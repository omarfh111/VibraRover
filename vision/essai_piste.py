"""Essai sur une piste fixe avec une référence capturée à vide."""

import cv2
import numpy as np

from vision import Detection


class EssaiPiste:
    def __init__(self, seuil_trou=175):
        if not 0 <= seuil_trou <= 255:
            raise ValueError("Le seuil d'ouverture doit etre entre 0 et 255.")
        self.reference = None
        self.fond = None
        self.recalibrer = False
        self.seuil_trou = seuil_trou

    @staticmethod
    def zone(frame):
        height, width = frame.shape[:2]
        return round(0.16 * width), round(0.42 * height), round(0.84 * width), round(0.95 * height)

    def calibrer(self, frame):
        self.reference = cv2.GaussianBlur(frame, (7, 7), 0)
        self.fond = self.apercu(frame)
        self.recalibrer = False

    @staticmethod
    def apercu(frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return cv2.resize(gray, (160, 90), interpolation=cv2.INTER_AREA)

    def aligner_reference(self, frame):
        apercu = self.apercu(frame)
        x, y, right, bottom = self.zone(apercu)
        outside = np.ones(apercu.shape, dtype=bool)
        outside[y:bottom, x:right] = False
        features = cv2.goodFeaturesToTrack(self.fond, 70, 0.02, 5,
                                           mask=outside.astype(np.uint8))
        shift = np.zeros(2)
        if features is not None:
            tracked, status, error = cv2.calcOpticalFlowPyrLK(self.fond, apercu, features, None)
            if tracked is not None and status is not None and error is not None:
                valid = (status.ravel() == 1) & (error.ravel() < 25)
                displacement = (tracked - features)[valid, 0]
                if len(displacement) >= 8:
                    shift = np.median(displacement, axis=0)
        if np.linalg.norm(shift) > 9:
            return None
        dx, dy = shift
        transform = np.float32([[1, 0, dx], [0, 1, dy]])
        ph, pw = apercu.shape
        shifted = cv2.warpAffine(self.fond, transform, (pw, ph), borderMode=cv2.BORDER_REPLICATE)
        difference = apercu.astype(np.int16) - shifted
        background = difference[outside]
        if np.mean(np.abs(background - np.median(background)) > 22) > 0.22:
            return None
        height, width = frame.shape[:2]
        if np.linalg.norm(shift) < 0.4:
            return self.reference
        transform[0, 2] *= width / pw
        transform[1, 2] *= height / ph
        return cv2.warpAffine(self.reference, transform, (width, height), borderMode=cv2.BORDER_REPLICATE)

    def trouver_ouverture(self, zone):
        gray = cv2.medianBlur(cv2.cvtColor(zone, cv2.COLOR_BGR2GRAY), 5)
        height, width = gray.shape
        low, high = np.percentile(gray, (10, 80))
        thresholds = {
            round(min(self.seuil_trou, low + (high - low) * fraction))
            for fraction in (0.30, 0.50, 0.70)
        }
        candidates = []
        for threshold in thresholds:
            mask = cv2.inRange(gray, 0, threshold)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for contour in contours:
                x, y, w, h = cv2.boundingRect(contour)
                area = cv2.contourArea(contour)
                if not (0.35 * width <= w <= 0.93 * width and 0.12 * height <= h <= 0.85 * height):
                    continue
                if min(x, y, width - x - w, height - y - h) < 3 or area < 0.60 * w * h:
                    continue
                interior = np.zeros(gray.shape, np.uint8)
                cv2.drawContours(interior, [contour], -1, 255, cv2.FILLED)
                radius = max(3, round(min(w, h) * 0.12))
                kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
                rim = cv2.subtract(cv2.dilate(interior, kernel), interior)
                contrast = np.median(gray[rim != 0]) - np.median(gray[interior != 0])
                if contrast >= 17:
                    candidates.append((area, (x, y, w, h)))
        return max(candidates, default=(0, None))[1]

    def detect(self, frame):
        if self.reference is None:
            return []
        x, y, right, bottom = self.zone(frame)
        zone = frame[y:bottom, x:right]
        aligned = self.aligner_reference(frame) if frame.shape == self.reference.shape else None
        self.recalibrer = aligned is None
        if self.recalibrer:
            return []
        smooth = cv2.GaussianBlur(zone, (7, 7), 0)
        differences = smooth.astype(np.int16) - aligned[y:bottom, x:right]
        exposure_shift = np.median(differences, axis=(0, 1))
        change = np.max(np.abs(differences - exposure_shift), axis=2)
        mask = (change >= 27).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        detections = []
        for contour in contours:
            if cv2.contourArea(contour) < mask.size * 0.012:
                continue
            left, top, width, height = cv2.boundingRect(contour)
            if (left <= 1 or top <= 1 or left + width >= mask.shape[1] - 1
                    or width >= 0.75 * mask.shape[1]):
                continue
            opening = self.trouver_ouverture(zone[top:top + height, left:left + width])
            if opening:
                hx, hy, hw, hh = opening
                detections.append(Detection("hole", (x + left + hx, y + top + hy, hw, hh),
                                            "Ouverture possible"))
            else:
                detections.append(Detection("obstacle", (x + left, y + top, width, height),
                                            "Obstacle sur la piste"))
        return detections
