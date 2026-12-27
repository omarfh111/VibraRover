# VibraRover obstacle detection workflow

This workflow fine-tunes a one-class YOLO detector in Kaggle and runs the resulting model on a PC using a live phone camera. The output is a bounding box and confidence score for each detected obstacle. An optional PC preview uses those boxes to suggest a direction.

## Architecture

```mermaid
flowchart LR
    A["ODSR-IHS images and box annotations"] --> B["Prepare YOLO labels and dataset splits"]
    B --> C["Fine-tune YOLO11n in Kaggle"]
    C --> D["Evaluate best checkpoint on held-out images"]
    C --> E["Export PyTorch checkpoint and fixed-size ONNX model"]
    F["Team phone camera"] --> G["PC capture via local stream or webcam"]
    E --> H["PC YOLO inference"]
    G --> H
    H --> I["Bounding boxes, confidence and timing"]
```

The starting checkpoint is Ultralytics `yolo11n.pt`. The notebook adapts its detection head to class `0`, named `obstacle`. It uses 320-pixel model input and 30 training epochs by default. The detector treats each selected annotation as an object to locate. An obstacle box leaves the navigation system free to interpret its position and combine it with other sensor readings later. [YOLO11 architecture and weights](https://docs.ultralytics.com/models/yolo11/)

## Dataset and preparation

The authors describe ODSR-IHS as 6,000 images and 16,409 instances across 14 categories, captured from a sweeping-robot viewpoint in indoor scenes. Categories include slippers, cords, books, stools, and trash cans. The archive provides images and bounding-box annotations. The notebook downloads the published `robot6000.zip` and converts annotations to YOLO's normalized box format with a single class. [Dataset and class list](https://github.com/lvyongshjd/A-new-benchmark-dataset-for-sweeping-robot) · [Authors' ZIP](https://github.com/MORAN-ASLDK/Pubilc-datasets/releases/download/v1.0/robot6000.zip) · [YOLO detection label format](https://docs.ultralytics.com/datasets/detect/)

Use the training split to fit weights, validation to select the checkpoint and settings, and the held-out test split for the final public-dataset score. The notebook uses disjoint published split lists when all three are available. Otherwise it uses seeded groups of adjacent filenames. Those filename groups approximate capture order. The manifest records split membership and image hashes, and exact duplicates are removed across splits.

The released ZIP contained 6,000 matched image and annotation pairs. The conversion check retained 4,799 training, 240 validation, and 960 test images after dropping one exact duplicate. The manifest preserves counts of the original labels, including spelling variants in the source annotations. Training uses a single class.

The public benchmark measures performance on its own scenes and object categories. To include team data, attach it as a Kaggle input and set `PHONE_ROOT` to its dataset root. Use `images/train`, `images/val`, `images/test` and matching `labels` subdirectories. Keep whole recording sessions together, reserve separate sessions for test, and use empty label files for clear frames. The notebook scores phone test images separately. Cardboard boxes and bottles are outside the published category list. Label them as `obstacle` in team footage if they are part of the demo.

## Train and evaluate in Kaggle

1. Import [VibraRover_Obstacle_Detection_Kaggle.ipynb](VibraRover_Obstacle_Detection_Kaggle.ipynb) as a Kaggle Notebook. Turn on Internet so it can fetch the dependencies, data, and pretrained checkpoint. Select a GPU accelerator for training.
2. Run the cells from top to bottom. The dataset archive is about 1.1 GB. If the release is unreachable from Kaggle, download `robot6000.zip` from the authors and attach that file as an input. Review the printed dataset counts and compare the PyTorch and ONNX scores. The notebook records precision, recall, mAP@0.50 and mAP@0.50–0.95.
3. Download `vision_detector.zip` from the notebook output and extract it on the PC. The bundle contains `best.pt`, `best.onnx`, `phone_detect.py`, `requirements.txt`, `metrics.json` and `dataset_manifest.json`.

The notebook is intended to be the reproducible training entry point. Retain the generated metrics and manifest with each checkpoint used in a demonstration. [Kaggle notebook documentation](https://www.kaggle.com/docs/notebooks) · [Ultralytics training](https://docs.ultralytics.com/modes/train/) · [Ultralytics validation](https://docs.ultralytics.com/modes/val/)

## Run the phone feed on Windows

Open PowerShell in the extracted bundle folder. Create a local environment and install the runtime.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If the phone appears as a webcam on the PC, pass its camera index. Try `1` if `0` opens the PC's built-in webcam.

```powershell
.\.venv\Scripts\python.exe phone_detect.py --weights best.onnx --source 0
```

If your phone app serves a network stream, connect the phone and PC to the same local network. Supply the app's actual video endpoint, such as an HTTP MJPEG or RTSP stream. The address in this example is a placeholder.

```powershell
.\.venv\Scripts\python.exe phone_detect.py --weights best.onnx --source "http://192.168.1.25:8080/video"
```

The live app runs on the PC, so the local phone endpoint is entered there. Test with the phone mounted at rover height. Press Q or Esc to exit. Use `best.pt --device 0` if the PC has a CUDA-enabled PyTorch installation and a compatible GPU. Use `--imgsz 320` with the bundled fixed-size ONNX export. Adjust `--conf` after checking results on development footage, and record the value used. The live predictor requests the latest available stream frame to limit queueing when inference runs slower than capture. [Ultralytics live sources and inference arguments](https://docs.ultralytics.com/modes/predict/)

## Verify the live demo

| Scene | Expected detector behavior |
| --- | --- |
| Clear view with no target obstacle | Few or zero false detections |
| A slipper, book, or other covered object centered on the floor | A box follows the object as it approaches |
| The same object moved to the side | It remains detectable while visible |
| Two covered objects at different distances | Each visible object can receive its own box |
| A previously unseen object or low-light scene | Record misses or false detections as observed |

For a bounded local benchmark, use the same source, image size and device as the demo. A headless run can measure capture and processing throughput without the display.

```powershell
.\.venv\Scripts\python.exe phone_detect.py --weights best.onnx --source 0 --frames 150 --no-display
```

The launcher reports effective processed FPS and median and p95 model pipeline time, including preprocessing, inference and postprocessing. The Kaggle benchmark reports model-call time on decoded images. Test with the preview enabled as well, since display is part of the demonstration. To measure picture delay, film a running stopwatch and compare the displayed value with the current value on the stopwatch. Record the phone, PC, connection and settings alongside the measurements.

A Windows CPU smoke test used one training epoch on a small ODSR-IHS subset, evaluated the checkpoint and ONNX export, and ran the exported model on a video file. A separate headless check read 20 frames from a local HTTP MJPEG stream paced at approximately 20 FPS and processed them at 19.0 FPS. That test verifies the stream integration. The full Kaggle training results and speed on the team's phone connection are measured during the actual demonstration run.

## Git contribution evidence

Use each teammate's own account for commits and reviews covering dataset preparation, training and evaluation, live capture, and test results. Keep the notebook, workflow, reproducible configuration and selected result summaries in Git. Store raw footage and large checkpoints outside the source tree and refer to the corresponding run and checkpoint in the test summary.

## Preview direction decisions on the PC

Keep the trained model and environment from the Kaggle download. Run the updated launcher in this repository, with `decision_policy.py` beside it. From the extracted `vision_detector` folder on Windows, run the following and replace `0` with the working Camo camera index.

```powershell
.\.venv\Scripts\python.exe ..\robot\vision\phone_detect.py --weights best.onnx --source 0 --decisions
```

The preview divides the image into left, center, and right zones. It uses boxes whose bottom edge reaches the lower part of the image. The default boundary is 62% of the frame height, measured from the top. Use `--near-zone` to move it for a different camera angle. The overlay reports the fraction of each zone's horizontal width covered by qualifying boxes. Overlapping boxes contribute their combined span once. A zone reaches the blocked threshold at 20% coverage.

The policy prefers `STRAIGHT` when the center is below the threshold. With the center blocked, it suggests the side with less coverage if at least one side is below the threshold. When both sides are nearly tied, it keeps the current turn if possible or defaults to `RIGHT`. It suggests `STOP` immediately if the current direction becomes blocked and waits for three consecutive matching frames before showing a new movement suggestion. The preview uses image coordinates. Its coverage numbers do not measure physical clearance or distance, and the suggestions do not control motors.

| Demo scene | Expected suggestion after the scene stabilizes |
| --- | --- |
| Center open | `STRAIGHT` |
| Center blocked, left open, right blocked | `LEFT` |
| Center blocked, right open, left blocked | `RIGHT` |
| All three zones blocked | `STOP` |

Replay the same scenes using `--source` with a recorded clip path. Use `--no-display` for a headless run. The launcher prints the number of processed frames assigned to each suggestion when it exits.

## Hand-moved phone test on a flat floor

```mermaid
flowchart LR
    A["Live phone frame"] --> B["YOLO obstacle boxes"]
    C["Phone height and tilt, or printed reference"] --> D["Project box bases onto test surface"]
    B --> D
    D --> E["Check forward distance and clearance"]
    E --> F["Test angled paths and visible side gaps"]
    F --> G["Show turn angle, pivot to recheck, or stop"]
```

[phone_detect.py](phone_detect.py) handles capture, inference and drawing. [ground_coach.py](ground_coach.py) estimates the floor geometry and selects walk-mode cues. [decision_policy.py](decision_policy.py) supplies the simpler `--decisions` mode based on image coverage.

Print [the A4 floor reference](floor-reference.pdf) at **actual size (100%)**. Lay it flat off to one side of the test path with the entire sheet in view before you start. A black square should measure **6.5 cm** on each side. If the print was uniformly scaled, pass the measured size with `--marker-cm`. Place obstacles beside the sheet and keep at least two squares visible as you move. Keep the sheet itself free of obstacles. Boxes matching the printed markers remain visible in the preview but are ignored for steering. In Camo, use the rear camera in landscape and keep its lens and framing fixed. Hold the phone low and angle it down enough to see the floor.

From the extracted `vision_detector` folder, start the updated launcher and pass the camera index that worked with Camo.

```powershell
.\.venv\Scripts\python.exe ..\robot\vision\phone_detect.py --weights best.onnx --source 0 --walk-demo
```

The preview keeps the YOLO boxes and displays an action. At each frame, it estimates the phone pose relative to the floor and projects the bottom edges of the boxes onto that floor. The forward corridor uses half the virtual rover width plus a side margin. A projected obstacle inside that corridor triggers `STOP` at **10 cm** ahead (`--stop-cm`). Between **10 and 35 cm** ahead, the preview checks `±15°`, `±22.5°`, `±30°`, and `±45°` and displays `LEFT` or `RIGHT` if a candidate is visible and clears the projected obstacles. The turn threshold is configurable with `--turn-cm`. `CLEAR` means no blocking detection within the turn threshold. `NO ROUTE` means the available candidates did not pass, and `HOLD` means the app is waiting for calibration or a stable heading. The default virtual rover width is 24 cm, the side margin is 8 cm, and the test segment is 80 cm. Adjust these with `--rover-cm`, `--margin-cm`, and `--lookahead-cm`. [OpenCV marker pose estimation](https://docs.opencv.org/4.13.0/d5/d1f/calib3d_solvePnP.html)

The distance reports the closest projected obstacle edge in the forward corridor, measured forward from the point below the phone. It is an estimate. The PC assumes a 70° horizontal field of view unless you set `--fov`. Use a tape measure to compare several known distances in the same camera setup. The app models a flat visible floor and the obstacles YOLO detects. It does not infer floor edges, see through occlusions, or execute the suggested maneuver. The simpler `--decisions` mode still works without a printed sheet and displays image-only decisions.

If the full angled driving segment cannot fit in the current view, the app also checks the visible gaps to either side at the obstacle's estimated distance. A `LEFT` or `RIGHT` cue that says `Pivot … and recheck` asks you to turn the phone in place and reassess from the new view. That gap may be narrower than the virtual rover. `NO ROUTE` remains when there is insufficient space to pivot or neither side has a visible gap to look toward.

### Without a printed reference

Set the height of the phone lens above the floor and its downward pitch from horizontal. For example, from `Desktop\vision_detector` with a lens height of 55 cm and the phone pitched 30° downward, run:

```powershell
.\.venv\Scripts\python.exe ..\robot\vision\phone_detect.py --weights best.onnx --source 0 --walk-demo --camera-height-cm 55 --camera-tilt 30
```

Hold the phone level side to side. Walk along the flat floor and turn the phone left or right as you follow the cues, keeping the height and downward tilt roughly constant. The app treats those supplied values as fixed, so lifting the phone or changing its pitch changes the true scale without updating the estimate. Use the same lens and Camo crop throughout, and check the displayed distance against a known distance before the demo. For a freely hand-held test with no height or tilt setup, use `--decisions` for the box-based overlay without centimeter estimates.

For a near-floor phone, measure from the floor to the center of the active lens in the exact orientation you will use. With a 3 cm lens height and roughly 8° of downward tilt, start with `--camera-height-cm 3 --camera-tilt 8 --lookahead-cm 50`. At that height, small changes in camera pitch can noticeably change the distance estimate.

For a near-level phone, add `--calibrate-distance-cm 50` in place of `--camera-tilt`. On the floor or tabletop being modeled, mark a point 50 cm straight ahead of the point below the lens and click it in the preview near the image centerline. Calibration uses the supplied height and field of view to estimate pitch. It needs a new click after restarting the demo if the phone angle changes. To verify the stop distance, keep the bottom of the obstacle in view at 10 cm. A camera angle that crops out the contact point can prevent the stop cue from appearing.

To reproduce the tabletop configuration from the repository root, first create `.venv` inside `vision/output/vision_detector` and install its requirements if you have not already done so. Then substitute your lens height and camera index, and click the 50 cm reference. [Windows dependency setup](output/README.md#run-on-windows)

```powershell
.\vision\output\vision_detector\.venv\Scripts\python.exe .\vision\phone_detect.py --weights .\vision\output\vision_detector\best.onnx --source 0 --walk-demo --camera-height-cm 3 --calibrate-distance-cm 50 --lookahead-cm 50 --rover-cm 14 --margin-cm 3 --turn-cm 35 --stop-cm 10
```

### Decision checks

Controlled box layouts verified the cases below. A separate 12-frame replay checked that the updated launcher still loads the trained ONNX model and reports decision counts. Verify the cues again on a live tabletop feed before using them in the demo.

| Test layout | Expected cue |
| --- | --- |
| Obstacle 50 cm ahead | `CLEAR` with the default 35 cm turn threshold |
| Obstacle roughly 30–35 cm ahead with one open side | `LEFT` or `RIGHT` toward that side |
| Full driving segment fails, but a side gap is visible | `Pivot … and recheck` toward the gap |
| Both sides covered before the stop threshold | `NO ROUTE` |
| Obstacle in the forward corridor at about 10 cm | `STOP` immediately |

## Sources

- Lv et al., *Object Detection for Sweeping Robots in Home Scenes (ODSR-IHS): A Novel Benchmark Dataset*, IEEE Access, 2021. [Original paper](https://ieeexplore.ieee.org/document/9333554)
- ODSR-IHS dataset provenance, categories, and distribution. [Authors' repository](https://github.com/lvyongshjd/A-new-benchmark-dataset-for-sweeping-robot) · [Versioned data release](https://github.com/MORAN-ASLDK/Pubilc-datasets/releases/tag/v1.0)
- Ultralytics model and workflow references. [YOLO11](https://docs.ultralytics.com/models/yolo11/) · [Detection datasets](https://docs.ultralytics.com/datasets/detect/) · [Training](https://docs.ultralytics.com/modes/train/) · [Validation](https://docs.ultralytics.com/modes/val/) · [Live prediction](https://docs.ultralytics.com/modes/predict/)
- Desktop export and runtime. [Ultralytics export](https://docs.ultralytics.com/modes/export/) · [ONNX Runtime Python](https://onnxruntime.ai/docs/get-started/with-python.html)
- Kaggle configuration and output files. [Notebook documentation](https://www.kaggle.com/docs/notebooks)
