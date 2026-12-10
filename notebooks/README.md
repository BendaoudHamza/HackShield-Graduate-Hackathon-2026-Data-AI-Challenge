# notebooks

> Status: **training done** (Labib): `train_vehide_yolov8_seg.ipynb`, run on a Kaggle T4 GPU. Summary in [results/yolo-vehide-summary.json](../results/yolo-vehide-summary.json).

## Purpose

Exploration and training notebooks, mainly the **YOLOv8-seg training on VehiDE** run on a Kaggle GPU (owner: Labib), plus result analysis.

## Inputs/Outputs

- **Inputs**: the VehiDE dataset (downloaded on Kaggle or into `data/vehide/`), `results/` metrics.
- **Outputs**: trained weights (copied to `models/`), training curves and metrics (summarized in `results/`).

## How it works

`train_vehide_yolov8_seg.ipynb` downloads VehiDE with `kagglehub`, converts the VIA polygon annotations to YOLO segmentation format (official train / val split: 11 607 / 2 322 images, 7 classes), fine-tunes `yolov8s-seg` (640 px, 20 epochs, batch 8, seed 7, early-stopping patience 5), then exports `best.pt`. That file is renamed `vehide-yolov8-seg.pt` and placed in `models/`.

Result on the validation split (masks): mAP50 0.420, mAP50-95 0.228 (boxes: mAP50 0.452). Inference: 4.8 ms per image on a T4.

## Design choices

Training runs on Kaggle (free GPU). Inference runs on CPU locally, so the demo needs no GPU.

## Error handling

Not applicable (notebooks are not part of the runtime). Notebooks should be committed with outputs cleared, except key figures.

## How to run/test

Open in Jupyter or Kaggle. Locally: `pip install -e "backend[ml]"` plus `jupyter`.

## Limitations

- Training is not reproducible bit-for-bit (GPU non-determinism). The seed and hyper-parameters are logged.
- The validation split is also used to pick the best checkpoint: there is no separate test split, so the metrics are slightly optimistic.
- The validation mAP was still rising at epoch 20: the model is not converged, more epochs would likely help.
