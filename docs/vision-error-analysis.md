# Vision: error analysis, fixes and measured comparisons

This document records the machine-learning engineering loop for the damage detector:
baseline training → measured failures → diagnosed causes → fixes → re-evaluation.

## Protocol

- Dataset: VehiDE (Apache-2.0), VIA annotations converted to YOLO boxes.
- Classes (7): scratch, dent, tear, missing_part, broken_lamp, puncture, broken_glass.
- Split: 2,500 train / 400 validation (first run); validation images are annotated as
  damaged (VehiDE has no clean class, so false positives are not measurable).
- Model: YOLO11n (COCO-pretrained), imgsz 320, batch 16, CPU, 20 epochs.
- Metric: box mAP50 / mAP50-95, plus image-level detection rate at confidence thresholds.

## Run 1 (baseline)

| Metric | Value |
|---|---|
| mAP50 / mAP50-95 | **0.3138 / 0.1828** |
| Precision / recall | 0.405 / 0.343 |
| Image detection @ 0.25 | 237/400 (59.3 %) |
| Image detection @ 0.15 | 304/400 (76.0 %) |
| Image detection @ 0.10 | 340/400 (85.0 %) |

Per-class AP50: broken_glass 0.652 · missing_part 0.538 · broken_lamp 0.324 ·
puncture 0.297 · scratch 0.171 · dent 0.137 · tear 0.077.

## Diagnosis — why the weak classes fail

1. **Class imbalance.** Validation instances: scratch 443, dent 162, tear 99,
   missing_part 62, broken_lamp 55, puncture 48, broken_glass 59. The dominant classes
   dominate the loss; rare classes (tear, dent) have few gradients per epoch.
2. **Thin, elongated damage.** Tears and scratches are long thin polygons. Converting a
   polygon to an axis-aligned box adds a lot of background, and 320 px resolution loses
   the thin structures. Their AP50 (0.077, 0.171) reflects this, while compact classes
   (glass, missing part) score 0.54–0.65.
3. **Limited training budget.** 2,500 of 11,621 images and 20 epochs on CPU; the model
   underfits compared with published GPU trainings.
4. **Threshold mismatch.** 0.25 was too strict for a recall-oriented “damage present”
   detector: 0.15 raises image-level detection to 76 %, 0.10 to 85 %, at the cost of
   more boxes per image. Since every validation image is damaged, precision cannot be
   measured; 0.15 is chosen for the product path and documented as recall-oriented.
5. **Task difficulty difference.** The public two-class model (dents/scratches only)
   reaches 97.8 % image-level detection at 0.15 on the same split (377/400 at 0.25); it has more training data and
   an easier label space. It remains the recall default, our model the class-aware option.

## Fixes applied (run 2)

- **Class-aware sampling**: all images containing rare classes (tear, missing part,
  broken lamp, puncture, broken glass) first, then fill to 5,000; 4,902 usable images,
  12,958 boxes.
- **Longer training**: 25 epochs, same imgsz 320, CPU.
- **Threshold**: product default 0.15 (`IMAGE_DETECT_CONFIDENCE`), 0.10–0.25 documented.
- **Re-evaluation**: same 400-image validation split for a fair comparison.

## Run 2 (class-aware, 5,000 images, 25 epochs)

Attempted with class-aware sampling: 5,000 selected, 4,902 usable images, 12,958 boxes.
Training was **stopped after 2 epochs** because CPU throughput made the plan
infeasible:

| Measurement | Value |
|---|---|
| Epoch 1 time | 534 s (~8.9 min) |
| Epoch 2 time | 710 s (~11.8 min) |
| Projected 25 epochs | **~5 h** on the 4-core CPU |
| Epoch-2 mAP50 / mAP50-95 | 0.118 / 0.056 (below run 1 at the same point) |

**Root cause**: compute-bound, not a data bug. The first run trained 2,500 images at
~2.9 min/epoch early on; the sustained 5,000-image run on the same 4-core CPU ran 4×
slower per epoch (2× images × ~2× thermal/contention slowdown). The 1-epoch speed test
was measured on the smaller, colder workload and did not predict sustained throughput.

**Decision**: keep run 1 (20 epochs, mAP50 0.314) as the committed model, keep the
class-aware converter/balanced script for GPU users, and document the negative result.
The threshold fix (0.15) improves image-level detection from 59.3 % to 76.0 % without
retraining.

**Lessons**:
1. Measure sustained throughput on the exact workload, not a short warm-up.
2. Time-box long runs and evaluate the live `best.pt` early; stop when the trajectory
   cannot beat the incumbent.
3. CPU-only fine-tuning caps mAP in a hackathon window; the documented path for better
   accuracy is GPU training (same scripts), segmentation labels, and more epochs.

## Audio ASR — measured finding and fix

- `faster-whisper` + PyAV 19 crashed (`metadata_errors`); pinning **PyAV 12.3.0** fixed it.
- `tiny` model misheard the synthetic statement: *“2026” → “2016”*, *“choc latéral” →
  “chocolatérale”*. **`base`** transcribed correctly: date 2026-11-17, amount 1850 €,
  zone porte avant gauche. The default model is now `base`, configurable via
  `AUDIO_MODEL`.

## Parts / zone localisation — license decision

A public 33-class car-parts segmentation model exists
(`mitbersh/car-parts-segmentation-m`, YOLO26). Its model card declares **no license**;
it is therefore **not integrated and not redistributed**. Zone localisation on real
photos remains a documented limitation and a future step contingent on a properly
licensed parts model (or team-labelled parts data).

## Open issues

- Thin classes (tear, scratch) need segmentation polygons or higher resolution.
- No clean-image validation for false-positive measurement.
- CPU-only training caps the achievable mAP within the hackathon window.
