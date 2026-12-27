# VibraRover obstacle detection workflow

This phase fine-tunes a one-class YOLO detector in Kaggle and runs the resulting model on a PC using a live phone camera. The output is a bounding box and confidence score for each detected obstacle. Direction selection is a later phase.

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

## Sources

- Lv et al., *Object Detection for Sweeping Robots in Home Scenes (ODSR-IHS): A Novel Benchmark Dataset*, IEEE Access, 2021. [Original paper](https://ieeexplore.ieee.org/document/9333554)
- ODSR-IHS dataset provenance, categories, and distribution. [Authors' repository](https://github.com/lvyongshjd/A-new-benchmark-dataset-for-sweeping-robot) · [Versioned data release](https://github.com/MORAN-ASLDK/Pubilc-datasets/releases/tag/v1.0)
- Ultralytics model and workflow references. [YOLO11](https://docs.ultralytics.com/models/yolo11/) · [Detection datasets](https://docs.ultralytics.com/datasets/detect/) · [Training](https://docs.ultralytics.com/modes/train/) · [Validation](https://docs.ultralytics.com/modes/val/) · [Live prediction](https://docs.ultralytics.com/modes/predict/)
- Desktop export and runtime. [Ultralytics export](https://docs.ultralytics.com/modes/export/) · [ONNX Runtime Python](https://onnxruntime.ai/docs/get-started/with-python.html)
- Kaggle configuration and output files. [Notebook documentation](https://www.kaggle.com/docs/notebooks)
