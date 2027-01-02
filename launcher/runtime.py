"""Process boundaries for the launcher. Never send motor commands from here."""
import hashlib
from http.client import HTTPException
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".demo-env"
BIN = Path("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQUIREMENTS = ROOT / "temps_reel/requirements.txt"
TEAM_MODEL = ROOT / "vision/models/yolov8n.onnx"
DEMO_MODEL = ROOT / "vision/models/yolov8n-demo.onnx"
DEMO_URL = ("https://huggingface.co/inference4j/yolov8n/resolve/"
            "5037c8c176f2b1d1ffd704ac8f20573cda95a638/model.onnx")
DEMO_SHA = "65158dad735be799c2466fa15e260c09558080bd530b42a8d0c3d1b419afd8b5"
DEMO_SIZE = 12834838
SIM = "temps_reel/simuler.py"
PROBE = """import cv2, numpy, onnxruntime, sys
from importlib.metadata import version
from pathlib import Path
for line in Path(sys.argv[1]).read_text(encoding='utf8').splitlines():
    name, expected = line.split('==')
    if version(name) != expected: sys.exit(1)
"""


class SetupError(RuntimeError):
    pass


def compatible(exe):
    if not exe.is_file():
        return False
    try:
        return subprocess.run([exe, "-B", "-c", PROBE, REQUIREMENTS], cwd=ROOT,
                              capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def find_python():
    for exe in dict.fromkeys([ENV / BIN, ROOT / ".camera-env" / BIN, Path(sys.executable)]):
        if compatible(exe):
            return exe
    return None


def prepare_python(report):
    exe = find_python()
    if exe:
        return exe
    if not (3, 10) <= sys.version_info[:2] <= (3, 13):
        raise SetupError("Utilisez Python 3.10 à 3.13 en 64 bits. Version conseillée : 3.12.")
    exe = ENV / BIN
    if ENV.exists() and not (ENV / "pyvenv.cfg").is_file():
        raise SetupError("Le dossier .demo-env existe déjà. Renommez-le avant de réessayer.")
    try:
        if not exe.is_file():
            report("Création de l’environnement Python…")
            subprocess.run([sys.executable, "-m", "venv", ENV], cwd=ROOT, check=True)
        report("Installation de NumPy, OpenCV et ONNX Runtime…")
        subprocess.run([exe, "-m", "pip", "install", "--disable-pip-version-check",
                        "--only-binary=:all:", "-r", REQUIREMENTS], cwd=ROOT, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SetupError("Installation impossible. Vérifiez Internet, pip et venv. Voir le terminal.") from exc
    if not compatible(exe):
        raise SetupError("Imports impossibles. Vérifiez Python 64 bits et les bibliothèques OpenCV.")
    return exe


def download_demo(report):
    if DEMO_MODEL.is_file() and DEMO_MODEL.stat().st_size == DEMO_SIZE:
        if hashlib.sha256(DEMO_MODEL.read_bytes()).hexdigest() == DEMO_SHA:
            return DEMO_MODEL
    report("Téléchargement de YOLOv8n pour la simulation…")
    DEMO_MODEL.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with urlopen(DEMO_URL, timeout=30) as response, tempfile.NamedTemporaryFile(
                dir=DEMO_MODEL.parent, delete=False) as output:
            temp = Path(output.name)
            digest = hashlib.sha256()
            size = 0
            while chunk := response.read(256 * 1024):
                size += len(chunk)
                if size > DEMO_SIZE:
                    raise SetupError("Taille du modèle inattendue. Téléchargement rejeté.")
                output.write(chunk)
                digest.update(chunk)
        if size != DEMO_SIZE or digest.hexdigest() != DEMO_SHA:
            raise SetupError("Le contrôle SHA-256 a échoué. Téléchargement rejeté.")
        temp.replace(DEMO_MODEL)
    except (OSError, HTTPException) as exc:
        raise SetupError("YOLO indisponible. Reconnectez Internet ou installez l’export de l’équipe.") from exc
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return DEMO_MODEL


def model_for(mode, report):
    if TEAM_MODEL.is_file():
        return TEAM_MODEL
    if mode == "rover":
        raise SetupError("Rover : installez l’export de l’équipe dans vision/models/yolov8n.onnx.")
    return download_demo(report)


def camera_source(value):
    value = value.strip()
    if value.isascii() and value.isdigit() and len(value) <= 2:
        return value
    try:
        url = urlsplit(value)
        if (url.scheme in ("http", "https", "rtsp") and url.hostname
                and url.username is None and url.port != 0
                and not any(c.isspace() for c in value)):
            if url.scheme in ("http", "https") and url.path in ("", "/"):
                return url._replace(path="/video").geturl()
            return value
    except ValueError:
        pass
    raise SetupError("Indiquez une URL vidéo sans identifiants ou un indice de webcam (0 à 99).")


def webots():
    if found := shutil.which("webots"):
        return Path(found)
    folders = [Path(os.environ["WEBOTS_HOME"])] if os.environ.get("WEBOTS_HOME") else []
    program = Path(os.environ.get("ProgramFiles", "C:/Program Files"))
    folders += [program / "Webots", program / "Cyberbotics/Webots",
                ROOT / ".validation/webots-runtime", Path("/usr/local/webots"),
                Path("/Applications/Webots.app/Contents/MacOS")]
    return next((base / name for base in folders for name in (
        "msys64/ucrt64/bin/webots.exe", "msys64/mingw64/bin/webots.exe", "webots.exe", "webots"
    ) if (base / name).is_file()), None)


def check(report=print):
    py = find_python()
    report(f"Python {sys.version.split()[0]} · environnement : {py or 'à préparer'}")
    files = [SIM, "temps_reel/fusion_vision.json", "temps_reel/rover.py",
             "uno/modeles/golden_raw.csv", "webots/simulation/worlds/VibraRover_Six_Blocs.wbt"]
    files += ["uno/arduino/VibraRoverUno/" + name for name in
              ("model.h", "obstacle_model.h", "hole_model.h")]
    missing = [name for name in files if not (ROOT / name).is_file()]
    report("Fichiers manquants : " + ", ".join(missing) if missing else "Fichiers de simulation présents")
    report("Webots : " + str(webots() or "facultatif, introuvable"))
    model = TEAM_MODEL if TEAM_MODEL.is_file() else DEMO_MODEL
    if model.is_file() and py:
        if model == DEMO_MODEL and hashlib.sha256(model.read_bytes()).hexdigest() != DEMO_SHA:
            raise SetupError("Modèle de démonstration altéré. Relancez --prepare.")
        probe = """import sys, onnxruntime as ort, numpy as np
s = ort.InferenceSession(sys.argv[1], providers=['CPUExecutionProvider'])
x = s.get_inputs()[0]
y = s.run(None, {x.name: np.zeros((1,3,640,640), dtype=np.float32)})[0]
assert y.shape == (1,84,8400) and np.isfinite(y).all()
"""
        if subprocess.run([py, "-B", "-c", probe, model], cwd=ROOT).returncode:
            raise SetupError("Export YOLO incompatible. Voir vision/PROTOCOLE.md.")
        report(f"Inférence caméra vérifiée · {model.name}")
    else:
        report("Caméra : lancez python run.py --prepare avant la démo hors ligne.")
    report("Export du rover : " + ("présent" if TEAM_MODEL.is_file() else "absent, facultatif"))
    return 0 if py and not missing else 1


def launch(mode, source="", report=print):
    if mode == "check":
        return check(report)
    if mode == "webots":
        app = webots()
        if not app:
            raise SetupError("Webots introuvable. Installez-le ou définissez WEBOTS_HOME.")
        return subprocess.call([app, "--mode=realtime",
                                ROOT / "webots/simulation/worlds/VibraRover_Six_Blocs.wbt"], cwd=ROOT)
    if mode == "camera":
        source = camera_source(source)
    if mode == "rover":
        model_for(mode, report)
    report("Vérification de l’environnement…")
    py = prepare_python(report)
    command = [py, "-B"]
    env = os.environ.copy()
    env.pop("VIBRAROVER_FUSION_SOURCE", None)
    if mode == "prepare":
        model_for(mode, report)
        return check(report)
    if mode == "test":
        results = [subprocess.call(command + ["-m", "unittest", "discover", "-s", suite],
                                   cwd=ROOT, env=env) for suite in ("launcher/tests", "temps_reel", "webots/tests")]
        return int(any(results))
    if mode == "rover":
        report("Terminez la connexion dans le terminal. Entrée = observation.")
        command += ["temps_reel/rover.py"]
    elif mode == "camera":
        model = model_for(mode, report)
        env["VIBRAROVER_FUSION_SOURCE"] = source
        command += [SIM, "--continu", "--modele-vision", model, "--csv",
                    ROOT / "temps_reel/logs/camera.csv"]
        report("Ouverture de la caméra… Q pour revenir.")
    elif mode in ("demo", "headless"):
        command += [SIM]
        if mode == "headless":
            command += ["--sans-fenetre"]
        report("Simulation en cours · Q pour revenir au lanceur.")
    else:
        raise ValueError(mode)
    return subprocess.call(command, cwd=ROOT, env=env)
