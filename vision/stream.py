"""Latest-frame capture with an interruptible reconnect loop for live sources."""
from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import monotonic

import cv2
import numpy as np

from camera import CameraError, open_camera


@dataclass(frozen=True)
class Frame:
    sequence: int
    generation: int
    decoded: float
    image: np.ndarray


class Stream:
    """Only the reader owns VideoCapture. Never queue frames behind inference."""

    def __init__(self, source, opener=open_camera, retry=0.25):
        self._source = source
        self._open = opener
        self._retry = retry
        self._stop = Event()
        self._lock = Lock()
        self._frame = None
        self._thread = Thread(target=self._read, daemon=True, name="camera")
        self._thread.start()

    def latest(self):
        with self._lock:
            return self._frame

    def close(self):
        self._stop.set()
        with self._lock:
            self._frame = None
        self._thread.join(timeout=5.5)

    def _read(self):
        sequence = generation = 0
        delay = self._retry
        while not self._stop.is_set():
            capture = None
            try:
                capture = self._open(self._source)
                generation += 1
                while not self._stop.is_set():
                    ok, image = capture.read()
                    if (not ok or image is None or image.ndim != 3 or image.shape[2] != 3
                            or min(image.shape[:2]) < 32 or image.dtype != np.uint8):
                        break
                    sequence += 1
                    with self._lock:
                        if self._stop.is_set():
                            return
                        self._frame = Frame(sequence, generation, monotonic(), image)
                    delay = self._retry
            except (CameraError, cv2.error, OSError):
                pass
            finally:
                with self._lock:
                    self._frame = None
                if capture is not None:
                    capture.release()
            self._stop.wait(delay)
            delay = min(4.0, delay * 2)
