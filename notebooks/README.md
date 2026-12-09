# notebooks

> Status: placeholder.

## Purpose

Exploration and training notebooks, mainly the **YOLOv8-seg training on VehiDE** run on a Kaggle GPU (owner: Labib), plus result analysis.

## Inputs/Outputs

- **Inputs**: the VehiDE dataset (downloaded on Kaggle or into `data/vehide/`), `results/` metrics.
- **Outputs**: trained weights (copied to `models/`), training curves and metrics (summarized in `results/`).

## How it works

The training notebook converts VehiDE annotations to YOLO segmentation format, fine-tunes a pretrained YOLOv8-seg checkpoint on GPU, then exports `best.pt`. That file is renamed `vehide-yolov8-seg.pt` and placed in `models/`.

## Design choices

Training runs on Kaggle (free GPU). Inference runs on CPU locally, so the demo needs no GPU.

## Error handling

Not applicable (notebooks are not part of the runtime). Notebooks should be committed with outputs cleared, except key figures.

## How to run/test

Open in Jupyter or Kaggle. Locally: `pip install -e "backend[ml]"` plus `jupyter`.

## Limitations

Training is not reproducible bit-for-bit (GPU non-determinism). The seed and hyper-parameters are logged.
