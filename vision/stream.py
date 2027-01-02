"""Latest-frame capture with an interruptible reconnect loop for live sources."""
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from threading import Event, Lock, Thread
from time import monotonic
from urllib.parse import urlsplit

import cv2
import numpy as np

from camera import CameraError, open_camera


class PhoneMJPEG:
    """Read IP Webcam multipart frames without FFmpeg probing or video buffering."""

    def __init__(self, connection, response):
        self.connection = connection
        self.response = response
        boundary = response.headers.get_boundary()
        if not boundary or not boundary.isascii() or len(boundary) > 128:
            raise CameraError("Separateur MJPEG invalide")
        self.boundary = b"--" + boundary.encode("ascii")
        self.buffer = bytearray()

    def release(self):
        self.response.close()
        self.connection.close()

    def _fill(self, deadline):
        chunk = self.response.read1(65536)
        if monotonic() >= deadline:
            raise CameraError("Image trop lente")
        if not chunk:
            raise CameraError("Flux interrompu")
        self.buffer.extend(chunk)

    def read(self):
        # Never join two truncated JPEGs, even when a TCP read spans several parts.
        deadline = monotonic() + 1.
        buf = self.buffer
        while (end := buf.find(b"\r\n\r\n")) < 0:
            if len(buf) > 8192:
                raise CameraError("En-tete MJPEG invalide")
            self._fill(deadline)
        headers = buf[:end].strip().splitlines()
        lengths = [line.partition(b":")[2].strip() for line in headers
                   if line.lower().startswith(b"content-length:")]
        if (end > 8192 or not headers or headers[0] != self.boundary
                or len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 8):
            raise CameraError("En-tete MJPEG invalide")
        size = int(lengths[0])
        if not 4 <= size <= 8_000_000:
            raise CameraError("Taille JPEG invalide")
        del buf[:end+4]
        while len(buf) < size:
            self._fill(deadline)
        jpeg = buf[:size]
        del buf[:size]
        if (not jpeg.startswith(b"\xff\xd8") or not jpeg.endswith(b"\xff\xd9")
                or b"\r\n" + self.boundary in jpeg):
            raise CameraError("Image JPEG incomplete")
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        return image is not None, image


def open_live(source):
    if not isinstance(source, str) or not source.startswith(("http://", "https://")):
        return open_camera(source)
    url = urlsplit(source)
    if url.path.rstrip("/") != "/video" or url.username is not None or not url.hostname:
        return open_camera(source)
    connection = HTTPSConnection if url.scheme == "https" else HTTPConnection
    conn = connection(url.hostname, url.port, timeout=1.)
    try:
        conn.request("GET", url.path + ("?" + url.query if url.query else ""))
        response = conn.getresponse()
        if response.status != 200:
            raise CameraError(f"HTTP {response.status}")
        if response.headers.get_content_type() == "multipart/x-mixed-replace":
            return PhoneMJPEG(conn, response)
        response.close()
    except Exception:
        conn.close()
        raise
    conn.close()
    return open_camera(source)


@dataclass(frozen=True)
class Frame:
    sequence: int
    generation: int
    decoded: float
    image: np.ndarray


class Stream:
    """Only the reader owns the camera. Never queue frames behind inference."""

    def __init__(self, source, opener=open_live, retry=0.25):
        self._source = source
        self._open = opener
        self._retry = retry
        self._stop = Event()
        self._lock = Lock()
        self._frame = None
        self._error = ""
        self._thread = Thread(target=self._read, daemon=True, name="camera")
        self._thread.start()

    def latest(self):
        with self._lock:
            return self._frame

    @property
    def error(self):
        with self._lock:
            return self._error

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
            error = "IMAGE INVALIDE"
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
                        self._error = ""
                        self._frame = Frame(sequence, generation, monotonic(), image)
                    delay = self._retry
            except TimeoutError:
                error = "DELAI VIDEO DEPASSE"
            except (CameraError, cv2.error, OSError, HTTPException):
                error = "FLUX INTERROMPU"
            finally:
                with self._lock:
                    self._frame = None
                    self._error = error
                if capture is not None:
                    capture.release()
            self._stop.wait(delay)
            delay = min(4.0, delay * 2)
