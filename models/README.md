# models

> Status: weights trained (`notebooks/train_vehide_yolov8_seg.ipynb`, metrics in `results/yolo-vehide-summary.json`). The `.pt` file is not versioned: get it from the team.

## Purpose

Local storage for model weights used at inference time: `vehide-yolov8-seg.pt`, YOLOv8s-seg fine-tuned on VehiDE (7 car-damage classes).

## Inputs/Outputs

- **Input**: `best.pt` exported by the training notebook, renamed `vehide-yolov8-seg.pt`.
- **Output**: weights loaded by the image agent from `YOLO_WEIGHTS_PATH` (default `models/vehide-yolov8-seg.pt`).

## How it works

Copy the trained file here. `/health` then reports `resources.yolo_weights: true`, and the image agent loads it once per process (cached by path and modification time).

## Design choices

- `*.pt` files are git-ignored (size, about 25 MB). Embedding and reranker models are downloaded by Hugging Face into its own cache, not here.
- The model's Vietnamese class codes are translated to English damage classes by the image agent (`VEHIDE_CLASSES` in `backend/vericlaim/agents/image.py`).

## Error handling

Missing weights: the image agent reports `extraction_failed` ("damage model unavailable") for each real photo and the pipeline continues; no automatic payment is made on a claim with a failed agent. A corrupt file gives "damage model could not be loaded".

## How to run/test

```powershell
cd backend
python -m vericlaim.agents.check_image path\to\photo.jpg      # evidences, or the error state
python -c "from ultralytics import YOLO; print(YOLO('../models/vehide-yolov8-seg.pt').names)"
```

## Limitations

Weights must be shared out of band (team drive or a GitHub release). The jury can retrain them with the notebook on a Kaggle GPU (about 1 h 30 min for 20 epochs on a T4).
