# Model card: `vehide_yolo26s.pt`

Vehicle damage detector used by VeriClaim's vision specialist (`vericlaim/specialists/vision_yolo.py`).

| | |
|---|---|
| File | `models/vehide_yolo26s.pt` (20 MB), SHA-256 in `models/weights.sha256` |
| Architecture | YOLO26s (Ultralytics), object detection, 7 classes |
| Base weights | `yolo26s.pt` (Ultralytics, COCO-pretrained) |
| Fine-tuned on | VehiDE (see Data and licence) |
| Runtime | `pip install -e ".[vision]"`. Weights are read from `$VERICLAIM_YOLO_WEIGHTS`, else this file |

Check the file after a clone: `cd models && sha256sum -c weights.sha256`.

## Classes

The VehiDE labels are Vietnamese. The class index is the model's output id.

| Id | VehiDE label | English name | Training instances |
|---|---|---|---|
| 0 | `be_den` | broken lamp | 2,782 |
| 1 | `mat_bo_phan` | missing part | 2,818 |
| 2 | `mop_lom` | dent | 5,681 |
| 3 | `rach` | tear | 5,509 |
| 4 | `thung` | puncture | 2,423 |
| 5 | `tray_son` | scratch | 14,647 |
| 6 | `vo_kinh` | broken glass | 2,221 |

Instance counts cover all splits (36,044 boxes in total).

## Training

| Setting | Value |
|---|---|
| Data | VehiDE train annotations, split 90/10 into train / val by an MD5 hash of the file name (D-06) |
| Image size, batch | 640, 32 |
| Augmentation | Ultralytics defaults (mosaic 1.0, horizontal flip 0.5, HSV, RandAugment, erasing 0.4) |
| Optimizer | Ultralytics `auto`, AMP, seed 0, deterministic |
| Hardware | Kaggle, 2 x T4 |
| Budget | `time=4.5` h (overrides `epochs`), `patience=15` |
| Stopped at | Epoch 92 (early stopping), after 2 h 41 min |
| Best epoch | 77, kept as the weights (val mAP50 0.523, mAP50-95 0.344) |

Full settings are in `eval/vision/results/train/train_args.yaml`. Because of the time budget, the learning rate never
decayed to its final value and mosaic was never switched off (see `eval/vision/README.md`, Known limits).

## Evaluation

The test set is VehiDE's official validation annotations: **2,322 images**, never used for training or model
selection. Results come from `eval/vision/results/detector_metrics.json`.

| Detector | mAP50 | mAP50-95 | Precision | Recall |
|---|---|---|---|---|
| **This model** | **0.503** | **0.321** | **0.643** | **0.488** |
| YOLO-World v2 small, zero-shot | 0.008 | 0.003 | 0.029 | 0.121 |

Per-class AP50: broken glass 0.815, missing part 0.697, broken lamp 0.586, puncture 0.485, tear 0.320, scratch 0.313,
dent 0.303. Inference takes about 9 ms per image on a T4 GPU at 640 px, and about 84 ms per image (p95 95 ms) on
an 8-thread laptop CPU (`eval/vision/latency.json`).

In the pipeline, per-class thresholds from `config/vision_thresholds.yaml` apply (hand-set priors: 0.25, with dent
0.40 and scratch / tear 0.50). Scratch-only detections are weak evidence (D-24).

## Intended use

- **Use:** damage evidence for insurance claims that a human reviews. The detections (type, box, confidence) help an
  adjuster check that the photos match the declared damage.
- **Never the sole proof.** A detection, or its absence, does not decide a claim on its own. VeriClaim treats it as one
  cited piece of evidence among others, and every decision goes to human review.
- **Not covered:**
  - **Car zone:** the model gives the damage type, not where it is on the car.
  - **Repair cost:** it does not estimate cost.
  - **Tampered photos:** it does not detect edited or AI-generated photos.
  - **Different photo conditions:** it is not validated on photos unlike VehiDE (other countries, night, heavy rain,
    very low resolution).
- **Known weaknesses:**
  - Dents, tears and scratches score about 0.3 AP50.
  - Scratch is the main false-positive class: 55% of false detections on background are labelled scratch.

## Data and licence

- Dataset: VehiDE,
  https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection
  (licence field checked on 2026-12-09).
- Papers:
  - Huynh et al., KSE 2023, doi:10.1109/KSE59128.2023.10299490
  - Hoang et al., Journal of Information and Telecommunication, 2024, doi:10.1080/24751839.2024.2367387

**Licence and usage.** The Kaggle page tags VehiDE as Apache 2.0, but the uploader is not the paper's author, and the
dataset's provenance note says the images are Flickr/Shutterstock copyright, for non-commercial research and education
only. These weights are a derived work, shared for the AXA HackShield hackathon only (non-commercial, educational).
Not for production or commercial use; a production system would need licensed training data.

No VehiDE image is stored in this repository.
