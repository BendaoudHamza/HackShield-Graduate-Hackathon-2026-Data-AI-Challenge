# Models

## `damage_yolo11s.pt`: car damage detector

| | |
|---|---|
| Architecture | Ultralytics YOLO11s (detection), about 9.4 M parameters, 19 MB |
| Pretraining | COCO (`yolo11s.pt` from Ultralytics) |
| Fine-tuning data | VehiDE, *Automatic Vehicle Damage Detection* dataset, Apache 2.0, from [Kaggle (hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection)](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) |
| Classes (7) | `scratch`, `dent`, `crack`, `missing_part`, `broken_lamp`, `puncture`, `broken_glass` ([training/classes.json](../training/classes.json)) |
| Training | imgsz 640, 40 epochs, batch 16, AdamW, seed 42, patience 10, one GPU |
| Splits | train 11 621 images (official train file); the official validation file is split with a fixed seed into val 1 162 and test 1 162 |

The images are not in the repository; the download steps are in [data/vehide/README.md](../data/vehide/README.md).

### Reproduce

| Step | Script |
|---|---|
| VehiDE annotations to YOLO format, seeded val/test split | [training/vehide_to_yolo.py](../training/vehide_to_yolo.py) |
| Training | [training/train_yolo.py](../training/train_yolo.py) |
| Box-level test metrics (`results/vision/test_metrics.json`) | [training/eval_yolo.py](../training/eval_yolo.py) |
| Image-level metrics and CPU latency | [eval/vision_metrics.py](../eval/vision_metrics.py) |

The training curves (`results.png`, `results.csv`), test confusion matrices (`test_confusion_matrix.png`, `test_confusion_matrix_normalized.png`) and test PR / F1 curves (`test_BoxPR_curve.png`, `test_BoxF1_curve.png`) are in [results/vision/](../results/vision/); they are plots only, no photo.

### Test results (1 162 test images, never used for training or model selection)

Box level, from the Ultralytics validator at IoU 0.5:

| | mAP50 | mAP50-95 | Precision | Recall |
|---|---:|---:|---:|---:|
| all classes | **0.476** | **0.301** | 0.565 | 0.466 |
| scratch | 0.298 | 0.168 | 0.432 | 0.305 |
| dent | 0.311 | 0.137 | 0.506 | 0.282 |
| crack | 0.275 | 0.168 | 0.432 | 0.279 |
| missing_part | 0.634 | 0.463 | 0.638 | 0.623 |
| broken_lamp | 0.525 | 0.295 | 0.654 | 0.520 |
| puncture | 0.451 | 0.267 | 0.503 | 0.461 |
| broken_glass | 0.838 | 0.608 | 0.791 | 0.791 |

Image level, at the pipeline's confidence threshold of 0.25 (1 161 images; one test JPEG cannot be
decoded). This is how the pipeline uses the detector: it asks "is there damage, and of which kinds?",
not "is every box placed exactly?".

| | Precision | Recall | F1 |
|---|---:|---:|---:|
| damage present (any detection) | 1.000 | 0.898 | 0.946 |
| scratch present | 0.852 | 0.707 | 0.773 |
| dent present | 0.864 | 0.494 | 0.628 |
| crack present | 0.831 | 0.514 | 0.635 |
| missing_part present | 0.852 | 0.779 | 0.814 |
| broken_lamp present | 0.885 | 0.677 | 0.767 |
| puncture present | 0.701 | 0.617 | 0.657 |
| broken_glass present | 0.930 | 0.874 | 0.901 |

Every VehiDE test photo shows damage, so "damage present" precision cannot measure false alarms on
undamaged cars. The useful number is the recall: about 1 photo in 10 with real damage gets no
detection at all. Small scratches are the most common miss.

### CPU latency

Separate benchmark of this model: mean **85 ms**, p95 **106 ms** per photo (50 test photos after 3 warm-up runs, imgsz 640, 8 torch
threads, Intel CPU). This includes decoding and resizing the full-resolution JPEG. It was measured
while a GPU training run was using the same machine, so it may be pessimistic. Loading the model the
first time takes a few seconds; the pipeline caches it. Details: `results/vision/latency_cpu.json`.
The three-model comparison below uses its own protocol (5 warm-up runs): 0.103 s mean for this model.

### How the pipeline uses it

[vericlaim/vision.py](../vericlaim/vision.py) runs the model on CPU by default. Set
`VERICLAIM_DEVICE` (for example `0`) to use a GPU. Each raster photo becomes one `ev-image-*`
evidence with the detections (class, confidence, box, area as a % of the photo) and:

- **severity**:
  - `severe` if the boxes cover at least 25% of the photo, or there is a `missing_part` or `broken_glass`, or there are at least 4 regions;
  - `minor` if there are only scratches covering less than 5%;
  - `moderate` otherwise;
  - `none` if nothing is detected.
- **image_region**: the position of the largest box in the photo (for example `center-bottom`).
  This is a position in the photo, not a car part. VehiDE has no part labels, so the photo cannot
  confirm the declared damage zone.
- **confidence**: the highest detection confidence. If there is no detection, it is a fixed 0.5,
  because the detector misses many boxes and seeing nothing is weak evidence.

If the model file or `ultralytics` is missing, photos are marked "vision model unavailable" and no
image evidence is produced. The claim then goes to human review under C-03, and the trace records it.

Everything rendered for people (the app's photo card, the annotated copies) has the VehiDE plate
stamp blurred. The detector reads the original pixels. See [docs/privacy.md](../docs/privacy.md).
The demo app loads and warms up the model once at start; `trace.json` reports the model load time
separately from the per-photo inference time (`vision.timing`).

## Detector comparison: why YOLO11s @ 640 is the shipped model

Two larger settings were trained with the same splits and the same script
([training/train_yolo.py](../training/train_yolo.py), 40 epochs each): YOLO11s at imgsz 896 and
YOLO11m at imgsz 896. All three were evaluated on the same 1,162 test images.

| Test split, 1,162 photos | mAP50 | mAP50-95 | Precision | Recall | CPU mean / p95 per photo | GPU | Size |
|---|---:|---:|---:|---:|---:|---:|---:|
| **YOLO11s @ 640 (shipped)** | 0.476 | **0.301** | 0.565 | **0.466** | **0.103 / 0.120 s** | 4.7 ms | 19 MB |
| YOLO11s @ 896 | **0.478** | 0.295 | **0.588** | 0.456 | 0.174 / 0.219 s | 8.7 ms | 19 MB |
| YOLO11m @ 896 | 0.471 | 0.292 | 0.574 | 0.444 | 0.455 / 0.504 s | 19.8 ms | 40.5 MB |

| mAP50 per class | scratch | dent | crack | missing part | broken lamp | puncture | broken glass |
|---|---:|---:|---:|---:|---:|---:|---:|
| YOLO11s @ 640 | 0.298 | **0.311** | 0.275 | **0.634** | **0.525** | 0.451 | **0.838** |
| YOLO11s @ 896 | 0.309 | **0.311** | **0.301** | 0.613 | 0.522 | **0.463** | 0.825 |
| YOLO11m @ 896 | **0.331** | 0.284 | 0.285 | 0.606 | 0.519 | 0.456 | 0.818 |

CPU latency for the comparison: Ultralytics predict, batch 1, 5 warm-up runs, then 50 test images, `device=cpu`, Intel Core i5 (13th gen), the same protocol for the three models. This is a separate measurement from the 85 ms benchmark above (3 warm-up runs,
`latency_cpu.json`); compare models only with this table.

**Decision: keep YOLO11s @ 640.** Same overall accuracy, the best box precision (mAP50-95) and the best results on large damage (missing part, broken glass), which drives the severity checks; and the fastest on CPU (0.103 s per photo vs 0.174 s and 0.455 s).

**Finding:** 896 px input helps thin or small damage (YOLO11s @ 896: crack +2.6, puncture +1.2, scratch +1.1 mAP50 points; YOLO11m @ 896 is the best on scratches, +3.3) but loses on large damage (missing part -2.1 to -2.8, broken glass -1.3 to -2.0) and costs more CPU time. The bigger model did not help overall.

The test numbers of the shipped model come from `results/vision/test_metrics.json`; those of the two
896 px runs from the Ultralytics validator on the same split (output folders
`runs/detect/runs/vehide/yolo11s_896_test` and `yolo11m_896_test`, not committed). All are collected
in [results/vision/model_comparison.json](../results/vision/model_comparison.json). The 896 px
weights are not committed; `damage_yolo11s.pt` is unchanged.
