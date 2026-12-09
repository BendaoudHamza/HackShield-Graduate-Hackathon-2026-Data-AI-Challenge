# models

> Status: placeholder. Weights are not versioned.

## Purpose

Local storage for model weights used at inference time, mainly `vehide-yolov8-seg.pt` (YOLOv8-seg fine-tuned on VehiDE).

## Inputs/Outputs

- **Input**: weights exported by the training notebook (`notebooks/`).
- **Output**: weights loaded by the image agent from `YOLO_WEIGHTS_PATH` (default `models/vehide-yolov8-seg.pt`).

## How it works

Copy the trained file here. The backend `/health` endpoint reports `resources.yolo_weights: true` once it is present.

## Design choices

`*.pt` files are git-ignored (size). Embedding and reranker models are downloaded by Hugging Face into its own cache, not here.

## Error handling

If the weights are missing, the image agent runs in degraded mode (no image evidence, `low_quality` state) and the pipeline continues.

## How to run/test

```powershell
python -c "from ultralytics import YOLO; YOLO('models/vehide-yolov8-seg.pt')"
```

## Limitations

Weights must be shared out of band (Kaggle output, team drive).
