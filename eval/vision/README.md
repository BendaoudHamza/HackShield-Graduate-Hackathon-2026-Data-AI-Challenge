# Vision evaluation: VehiDE damage detector

This folder holds the code and results for the damage detector: a fine-tuned YOLO26s compared with a zero-shot
YOLO-World baseline on VehiDE.

| File | Role |
|---|---|
| `vehide_to_yolo.py` | VehiDE VIA annotations to YOLO boxes, train/val/test split |
| `eval_detectors.py` | Evaluates both detectors on the same test split, writes `detector_metrics.json` |
| `build_notebook.py` | Builds `vehide_yolo_kaggle.ipynb` from the scripts above |
| `measure_latency.py` | CPU latency of the detector as the pipeline runs it, writes `latency.json` |
| `../../config/vision_thresholds.yaml` | Per-class confidence thresholds used in the pipeline (hand-set priors) |
| `results/detector_metrics.json` | Test metrics for both detectors (source of every number below) |
| `results/train/` | Training curves and settings (`results.csv`, `results.png`, `train_args.yaml`, val-split PR curve and confusion matrix) |
| `results/test_finetuned/`, `results/test_zeroshot/` | Test-split P, R, F1 and PR curves and confusion matrices |

No dataset image is stored here: batch mosaics, prediction samples and the label sanity image stay out of Git.

## Headline (test split, 2,322 images)

| Detector | mAP50 | mAP50-95 | Precision | Recall |
|---|---|---|---|---|
| **YOLO26s fine-tuned on VehiDE** | **0.503** | **0.321** | **0.643** | **0.488** |
| YOLO-World v2 small, zero-shot (prompts = class names) | 0.008 | 0.003 | 0.029 | 0.121 |

Fine-tuning gives about 60 times the zero-shot mAP50. An open-vocabulary detector does not know what a dent or a
tear looks like on a car body.

## Per-class AP50 (test split)

| Class | VehiDE label | Fine-tuned | Zero-shot |
|---|---|---|---|
| broken glass | `vo_kinh` | 0.815 | 0.015 |
| missing part | `mat_bo_phan` | 0.697 | 0.032 |
| broken lamp | `be_den` | 0.586 | 0.007 |
| puncture | `thung` | 0.485 | 0.000 |
| tear | `rach` | 0.320 | 0.001 |
| scratch | `tray_son` | 0.313 | 0.001 |
| dent | `mop_lom` | 0.303 | 0.003 |

Broken glass, missing parts and broken lamps have clear shapes and are detected reliably. Dents, tears and scratches
are thin or low-contrast with vague edges, and score about 0.3.

## Split protocol (D-06)

- **test** = VehiDE's official validation annotations (`0Val_via_annos.json`). Never used for training, early
  stopping or model selection.
- **train / val** = VehiDE's train annotations (`0Train_via_annos.json`), split 90/10 by an MD5 hash of the file
  name. The split is stable across runs and does not depend on file order.
- Any image listed in both annotation files is removed from train/val, so it can appear only in test.
- Images are resized to a longest side of 640 px. The split has 7 classes and 36,044 boxes.

### Test image count: 2,322, not 2,324

The official validation annotations list **2,324** images. **2** of them could not be decoded and were never
written to the YOLO folder, so the detectors were evaluated on **2,322** images.

- In total, 16 VehiDE images are unreadable. 13,945 annotated images (VehiDE's published size) minus 16 gives
  13,929 written images: 10,481 train, 1,126 val, 2,322 test, as the Kaggle conversion log reports.
- The `dataset_summary.json` in the run export reports 10,494 / 1,127 / 2,324. It was written by the converter
  before commit `f57b573`, when `images_per_split` still counted unreadable files. The current converter counts
  only written images.

## Training

| Setting | Value |
|---|---|
| Base model | `yolo26s.pt` (Ultralytics, COCO-pretrained) |
| Image size, batch | 640, 32 |
| Hardware | Kaggle, 2 x T4 |
| Budget | `time=4.5` h, `patience=15` |
| Best epoch | **77** (val mAP50 0.523, mAP50-95 0.344) |
| Stopped at | **epoch 92** (early stopping, 15 epochs with no gain) |
| Wall time | 2 h 41 min |

Val mAP50 (0.52) and test mAP50 (0.50) are close, so model selection on the val split did not overfit.

## In the pipeline

`vericlaim/specialists/vision_yolo.py` runs the detector on raster photos, after the EXIF, pHash and quality-gate
steps of the image agent.

- **Load checks.** The weights must exist and match `models/weights.sha256`, and Ultralytics must be installed
  (`pip install -e ".[vision]"`). If any check fails, the photo is recorded as "not analysed" and the stage message
  says why. The reason is also stored on the evidence and in `run.json`.
- **Fixed settings.** CPU, imgsz 640 (the training size), no test-time augmentation, no half precision, NMS IoU 0.7,
  at most 300 detections, detections sorted. The same image always gives the same evidence.
- **Evidence.** There is one evidence per photo (`support` = `strong` / `weak` / `none`). There is also one evidence
  per kept detection, with `source="vision"` (D-17), class, confidence, box, the threshold used and the model's
  SHA-256.
- **What counts as support (D-10, D-14, D-24).** A photo shows damage only if at least one detection reaches its
  class threshold.
  - Scratch-only photos are **weak** evidence. They do not count as the photo modality for an automatic decision,
    so the file goes to human review.
  - A photo with no detection above threshold is missing support, never a contradiction.
- **Not taken from the detector:** the car zone (the zone-mismatch fraud signal keeps its current source) and the
  damage severity.

### Per-class thresholds: hand-set priors, not tuned values

| Class | Threshold |
|---|---|
| broken glass, missing part, broken lamp, puncture | 0.25 (Ultralytics default) |
| dent | 0.40 |
| scratch, tear | 0.50 |

These are **priors set by hand**, not values tuned on any split. In the internal-val confusion matrix
(`results/train/confusion_matrix_normalized.png`, the 10% val split of the train annotations), scratch takes about
55% of background false positives, dent 18% and tear 13%. So the classes most often fired on background get higher
thresholds. The test results in `results/test_*` were not used. The values live in `config/vision_thresholds.yaml`,
are frozen at the `rules-freeze` tag, and any later change needs a DECISIONS.md entry.

### CPU latency

Measured with `measure_latency.py` (results in `latency.json`): 50 timed runs after 2 warm-up runs. Each run is one
`detect()` call (read image, preprocess, forward pass, NMS, thresholds). The one-time model load per batch is not
included.

| | Mean | p95 |
|---|---|---|
| Per image, full `detect()` | **83.9 ms** | **95.3 ms** |
| Inference only | 76.6 ms | 87.6 ms |

- **Images:** there are no local non-dataset photos, so the runs cycle over the **2 images bundled with Ultralytics**
  (`bus.jpg`, `zidane.jpg`), 25 runs each.
- **Hardware:** an 8-thread Intel laptop CPU (torch 2.15 CPU build, 7 threads). The numbers will differ on another
  machine.

## Known limits

- **The learning rate never decayed and mosaic was never switched off.** With `time=` set, Ultralytics recomputes
  the epoch count from the time budget, and the schedule targets that larger number. Early stopping ended the run at
  epoch 92 with the learning rate still around 0.0126, before the last-10-epochs phase where mosaic is turned off.
  The `epochs: 80` in `train_args.yaml` is not what ran. A short fine-tune from `best.pt` (low LR, mosaic off) would
  probably add a few mAP points.
- **Scratch is the main false-positive class.** In the test confusion matrix, 55% of false detections on background
  are labelled scratch (18% dent). Downstream, treat a low-confidence scratch as weak evidence.
- **The detector gives the damage type, not the car zone.** It does not say whether a dent is on the front bumper or
  the rear door. Matching damage to the declared impact zone needs another step.
- **Zero-shot prompts were the 7 class names; a class-agnostic comparison was not run.**
- **The test-split latencies are GPU latencies.** About 9 ms of inference per image on a Kaggle T4 at 640 px, for
  both detectors. For CPU latency, see above (about 84 ms per image).

## Data and licence

VehiDE comes from Kaggle (`hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`). The Kaggle page tags it
Apache 2.0, but its images are Flickr/Shutterstock copyright, for non-commercial research and education only. The
dataset URL, the papers to cite, the licence terms and the usage limits of the trained weights are in
[models/MODEL_CARD.md](../../models/MODEL_CARD.md). No VehiDE image is stored in this repository.
