# VibraRover vision training output

This folder contains the completed Kaggle run, its held-out test results, and the exported obstacle detector for the Windows phone-camera demo. The detector draws bounding boxes and returns confidence scores for one class, `obstacle`.

## Architecture

```mermaid
flowchart LR
    A["ODSR-IHS images and bounding boxes"] --> B["Convert labels to one obstacle class"]
    B --> C["Fine-tune pretrained YOLO11n in Kaggle"]
    C --> D["Select best checkpoint on validation"]
    D --> E["Export fixed-size ONNX model"]
    D --> F["Evaluate PyTorch and ONNX on held-out images"]
    E --> F
    E --> G["Windows CPU inference with ONNX Runtime"]
    H["iPhone camera via Camo or a direct stream"] --> G
    G --> I["Obstacle boxes, confidence and timing"]
```

The run fine-tuned `yolo11n.pt` for 30 epochs on a Kaggle Tesla T4 with 320 × 320 inputs, batch size 16, and seed 42. The training model has 2.59 million parameters. The deployment export uses ONNX opset 17, batch size 1, and a fixed 320 × 320 RGB input. On the PC, the exported launcher reads frames from the camera source, runs the detector, and draws the predicted boxes. The current repository launcher can use this same checkpoint for the live direction preview. [YOLO11 architecture](https://docs.ultralytics.com/models/yolo11/) · [Walk-mode setup](../WORKFLOW_AND_SOURCES.md#hand-moved-phone-test-on-a-flat-floor)

## Held-out test results

The run used the published ODSR-IHS splits and removed one exact duplicate. It retained **4,799 training images, 240 validation images, and 960 test images**. Both model formats were evaluated on the same 960 test images. [ODSR-IHS dataset and paper](https://github.com/lvyongshjd/A-new-benchmark-dataset-for-sweeping-robot)

| Model | Precision | Recall | mAP@0.50 | mAP@0.50–0.95 |
| --- | ---: | ---: | ---: | ---: |
| PyTorch | 82.38% | 71.48% | 81.46% | 64.03% |
| ONNX | 82.38% | 71.48% | 81.46% | 64.03% |

The two formats agree to the precision shown. The complete values are in [metrics.json](vision_detector/metrics.json). The exported run contains no labeled phone-camera test split, so the table describes the public ODSR-IHS test images.

## CPU benchmark

The Kaggle CPU benchmark used ONNX Runtime, 120 decoded test images, and a detection confidence threshold of 0.30 after warm-up. It measured **51.84 model calls per second**, with a **median of 18.60 ms** and a **p95 of 22.78 ms** per call. These times cover the model call on already decoded frames. The Windows launcher reports its own processed FPS when the phone stream is connected.

## Run on Windows

From `vision/output/vision_detector`, use the project virtual environment. Run the first two commands if you are setting it up on a new PC.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe phone_detect.py --weights best.onnx --source 0
```

Replace `0` with the Windows camera index assigned to Camo, or pass the phone app's direct stream URL. Press **Q** or **Esc** to close the preview. See the [full workflow](../WORKFLOW_AND_SOURCES.md) for the live test matrix and Git contribution guidance.

## Artifacts

| File | Contents |
| --- | --- |
| [rover-vroom.ipynb](rover-vroom.ipynb) | Executed Kaggle notebook with training logs and prediction previews |
| [best.pt](vision_detector/best.pt) | Best PyTorch checkpoint selected on validation |
| [best.onnx](vision_detector/best.onnx) | CPU-ready model for the detector launcher |
| [metrics.json](vision_detector/metrics.json) | Test metrics, CPU timing, and package versions |
| [dataset_manifest.json](vision_detector/dataset_manifest.json) | Dataset source, split membership, and image hashes |
| [phone_detect.py](vision_detector/phone_detect.py) and [requirements.txt](vision_detector/requirements.txt) | Windows launcher and dependencies |
