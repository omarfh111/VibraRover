# VibraRover — Opening & Shadow Risk Analyzer (Zero-Training, Pretrained)

A standalone, **zero-download, zero-training** PC analysis module built exclusively from pretrained models and libraries already inside this repository.

## Why This Approach?

- **Zero overlap with obstacle detection:** Instead of duplicating a YOLOv8 obstacle detector, this module focuses on **analyzing dark floor regions and candidate openings** to reduce false alarms caused by dark shadows or dark objects.
- **Respects project hardware & PC constraints:**
  - Arduino Uno R3 only has **2 KB SRAM / 32 KB Flash** (cannot run image AI).
  - The physical rover has **no depth camera or downward cliff sensors** (only the Webots `.wbt` simulation has virtual ground sensors).
  - No training or large GPU downloads required — runs immediately using the already-installed `Damacia\PC\.camera-env`.

## Pretrained Assets Reused (No New Downloads)

| Asset | Source in Repo | Role Here |
| --- | --- | --- |
| `yolov8n.onnx` (12.8 MB) | `Damacia/PC/vision/models/yolov8n.onnx` | Pretrained COCO context model — filters out dark regions that lie *inside* known objects (chair, backpack, person, etc.) |
| OpenCV Dark & Rim Detectors | `Damacia/PC/vision/vision.py` | Multi-threshold dark-opening contrast rings + elliptical rim candidates |
| `fusion_vision.json` | `Damacia/PC/temps_reel/fusion_vision.json` | Official project risk decision tree (`AVANCER` / `RALENTIR` / `VERIFIER`) |

## How It Works

1. **Normalize image** to `640×360` letterbox (matching `Damacia/PC/assistant_camera.py`).
2. **Propose dark openings & rims** with OpenCV (`detect_mobile()`).
3. **Filter false alarms via pretrained `YOLOv8n`**: if a dark region is ≥ 55% inside a recognized COCO object, tag it as **Filtered (inside object)** instead of a floor hole.
4. **Score remaining dark patches** with 4 transparent, zero-training cues:
   - Local contrast (`ring_median - inside_median`)
   - Boundary edge sharpness (85th-percentile Sobel gradient magnitude)
   - Darkness ratio (`% pixels < 65`) and interior uniformity
   - Elliptical rim support
5. **Compute navigation risk verdict** using `fusion_vision.json` over both conservative branches of unknown ground depth (`sol_mm ∈ {102, 103}`).

> **Limitation:** Monocular RGB images do **not** measure real physical depth or metric stopping distance. All outputs are **PC advisory assessments only**; physical stopping remains on the Arduino Uno R3 + `HC-SR04 ≤ 20 cm`.

## How to Run

### 1-click (Windows)
Double-click `run_analysis.cmd` (or drag and drop any `.jpg` / `.png` onto it).

### Command Prompt / PowerShell (from repo root)
```cmd
:: Built-in sample photo
.\Damacia\PC\.camera-env\Scripts\python.exe .\opening_risk_analyzer\analyze_image.py .\Damacia\PC\bus.jpg

:: Your own photo + JSON report
.\Damacia\PC\.camera-env\Scripts\python.exe .\opening_risk_analyzer\analyze_image.py "C:\path\to\photo.jpg" --json .\opening_risk_analyzer\last_report.json

:: Adjust dark sensitivity or simulated front HC-SR04 distance
.\Damacia\PC\.camera-env\Scripts\python.exe .\opening_risk_analyzer\analyze_image.py "C:\path\to\photo.jpg" --hole-threshold 120 --front-mm 280
```

Outputs are saved next to the input image as `<name>_risk_analysis.png`.

## What to Push to Git

Push **this folder** on a new branch (e.g., `feat/opening-risk-analyzer`). Do **not** push `Damacia/PC/.camera-env/` or `*.onnx` (both are ignored by `.gitignore`).

```cmd
git checkout -b feat/opening-risk-analyzer
git add .gitignore opening_risk_analyzer
git commit -m "Add zero-training pretrained opening/shadow risk analyzer"
git push -u origin feat/opening-risk-analyzer
```
