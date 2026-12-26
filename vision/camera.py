"""Open a webcam, a phone video stream, or a prerecorded video."""

import os
from pathlib import Path
from urllib.parse import urlsplit

import cv2


class CameraError(RuntimeError):
    """A video source could not be opened."""


def open_camera(source: int | str = 0) -> cv2.VideoCapture:
    """Return an open capture. The caller is responsible for releasing it."""
    if isinstance(source, str):
        source = source.strip()
        if source.removeprefix("-").isascii() and source.removeprefix("-").isdigit():
            source = int(source)

    if isinstance(source, int):
        if source < 0:
            raise CameraError("L'indice de la caméra doit être positif ou nul.")

        backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF) if os.name == "nt" else (cv2.CAP_ANY,)
        for backend in backends:
            capture = cv2.VideoCapture(source, backend)
            if capture.isOpened():
                return capture
            capture.release()

        raise CameraError(
            f"Caméra {source} inaccessible. Vérifiez l'autorisation caméra, "
            "fermez les applications qui l'utilisent ou essayez un autre indice."
        )

    if not source:
        raise CameraError("Indiquez un indice de caméra, une URL vidéo ou un fichier.")

    if "://" in source:
        try:
            url = urlsplit(source)
            valid_url = url.scheme in {"http", "https", "rtsp"} and bool(url.hostname)
        except ValueError:
            valid_url = False
        if not valid_url:
            raise CameraError("L'adresse doit être une URL vidéo HTTP, HTTPS ou RTSP valide.")

        capture = cv2.VideoCapture(
            source,
            cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000],
        )
        error_message = (
            "Flux vidéo inaccessible. Vérifiez que le téléphone et le PC peuvent "
            "communiquer et utilisez l'URL du flux vidéo direct (MJPEG ou RTSP)."
        )
    else:
        path = Path(source).expanduser()
        if not path.is_file():
            raise CameraError(f"Fichier vidéo introuvable : {path}")
        capture = cv2.VideoCapture(str(path))
        error_message = f"Le fichier vidéo ne peut pas être lu : {path}"

    if capture.isOpened():
        return capture

    capture.release()
    raise CameraError(error_message)
