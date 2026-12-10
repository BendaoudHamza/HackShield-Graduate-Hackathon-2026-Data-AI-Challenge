# Nexora AI — YOLO11s-Seg Improvement Audit Report (44.7% → >70% Mask mAP50)

**Date:** 2026-12-10  
**Experiment Audited:** `entrainement de model/experiments/yolo11s_seg_7h/` (`YOLO11s-seg @ 640×640`, 45 epochs)  
**Reported Current Result:** `44.7%` Mask `mAP50` (user-reported after 45 epochs; Epoch 30 telemetry observed in screenshot: `val Box/Mask mAP@50 = 0.4644 / 0.4289`, `Mask mAP50-95 = 0.229`, `Mask P = 0.537`, `Mask R = 0.424`)  
**Target:** `> 70.0%` Mask `mAP50` (`+25.3` percentage points over `44.7%`)

---

## Executive Summary & Data Availability Disclosure

### Strict Anti-Leakage & Preservation Compliance
- Original dataset (`entrainement de model/data/VehiDE/`) and existing checkpoints (`artifacts/training_review/`) were **not modified**.
- No training was executed and no configuration files were altered.
- The held-out test split (`1,161` images, `seed=42`) was **explicitly excluded (`test_split_used_for_audit: false`)** from all statistics and visual inspections in [`vehide_train_val_audit.json`](vehide_train_val_audit.json). Only **`train` (`11,607` images / `29,992` instances)** and **`val` (`1,161` images / `3,009` instances)** were audited.

### Artifact Gap Notice (What Is vs. Is Not Verified Locally)
1. **Verified Locally Right Now:**
   - Complete polygon geometry, image/instance imbalance, co-occurrence, polygon overlap, resolution downsampling math (`640` vs `896` vs `1024`), and visual GT polygon audits across all `11,607` train + `1,161` val VehiDE records.
   - Epoch 29–30 scalar `val` telemetry & hardware utilization (`6.38 GB` T4 VRAM, `~7m 18s/epoch` train time) from Colab screenshot (`/home/oussama/Pictures/Screenshots/screenshot_2026-12-10_05-35-43.png`).
   - Prior 30-epoch `YOLO11s-det` validation diagnostics on the exact same `1,161`-image `val` split (`artifacts/training_review/yolo11_run/`: `BoxPR_curve.png`, `BoxF1_curve.png`, `confusion_matrix_normalized.png`, `val_batch0..2_{labels,pred}.jpg`).
   - Experiment configuration ([`../config.yaml`](../config.yaml)) and trainer implementation ([`../yolo11_seg/seg_train.py`](../yolo11_seg/seg_train.py)).
2. **Missing Locally (Still on Google Drive):**
   - The finished 45-epoch `YOLO11s-seg` weights (`best.pt`, `last.pt`), `results.csv`, `MaskPR_curve.png`, `MaskF1_curve.png`, segmentation `confusion_matrix.png`, and `val_batch*_pred.jpg` are **not yet downloaded** into `experiments/yolo11s_seg_7h/outputs/`.
   - Therefore, **exact 45-epoch per-class Mask `mAP50`** and **predicted-mask visual errors** for `YOLO11s-seg` cannot be reported directly until those files are retrieved from Drive (`Exp 0`). Any statement extrapolating baseline per-class rank order to `YOLO11s-seg` is explicitly marked as a **Hypothesis**.

### Core Verdict on the `>70%` Target
- **Confirmed:** VehiDE is **not** blocked primarily by class count imbalance or epochs (`45` epochs on `YOLO11s-seg` only moved `val Box mAP50` from `0.444` to `~0.464+` while keeping `Mask mAP50 = 0.447`). Instead, performance is constrained by:
  1. **Labeling & dataset noise confirmed directly on `val` images:** blanketing 60%-door `scratch` polygons (`image842675.jpg`), 4-vertex full-windshield rectangles, missing GT damage annotations (`image851128.jpg`), handwritten adjuster pen arrows traced as `scratch` (`image798367.jpg`), arbitrary 13–16-piece adjacent jigsaw boundaries (`image644728.jpg`, `image935289.jpg`), and 30-second burst near-duplicates.
  2. **Extreme downsampling + stride-4 prototype bottleneck at `640×640`:** Median VehiDE photos (`1632×1224`) shrink `2.55×` linear (`~6.5×` pixels), placing mask prediction onto a `160×160` grid (`4 px` per cell) where `19.5%` of `val` scratches and `37.2%` of `val` punctures are COCO small (`<32×32 px`) and thin scratches (`<4 px` OBB width) drop below 1 prototype pixel.
  3. **Aggressive scale-shrinking augmentations (`mosaic=1.0` for 80% of training + `scale=0.5`)** plus low-contrast specular `dent` ambiguity (`77%` baseline FN to background despite only `5.5%` COCO small rate).
- **Honest Feasibility Assessment:** Moving from **`44.7%` → `>70.0%` (`+25.3` points)** solely through resolution (`896`/`1024`), backbone scaling (`YOLO11m-seg`), and augmentation tuning on **unmodified** VehiDE annotations is **unlikely** given the confirmed GT label-noise issues (coarse/unlabeled/subjective boundaries). Qualitative expectation on unmodified VehiDE labels is a modest improvement (hypothesis to measure on `val`), whereas approaching `>70%` likely requires **training/validation data curation (never tuning on test) combined with high-resolution / tiled or P2-head modeling**.

---

## 1. Per-Class Performance Analysis (`scratch`, `dent`, `torn`)

### Confirmed Evidence
- **From Colab 45-epoch `YOLO11s-seg` (`screenshot_2026-12-10_05-35-43.png` & user report):**
  - Epoch 29 `val`: `Box(P=0.528, R=0.444, mAP50=0.4551, mAP50-95=0.286)` | `Mask(P=0.509, R=0.420, mAP50=0.4146, mAP50-95=0.223)`
  - Epoch 30 `val`: `Box(P=0.553, R=0.440, mAP50=0.4644, mAP50-95=0.294)` | `Mask(P=0.537, R=0.424, mAP50=0.4289, mAP50-95=0.229)`
  - Final Epoch 45 (user-reported): `Mask mAP50 = 44.7%` (`+1.8` pts from Epoch 30 → decelerating plateau).
- **From baseline `YOLO11s-det` (`30` epochs @ `640`) on the exact same `1,161` `val` images (`artifacts/training_review/yolo11_run/BoxPR_curve.png` & `confusion_matrix_normalized.png`):**

| Class | Train Inst | Val Inst | Baseline `YOLO11s-det` Val Box `mAP@0.5` | Baseline Val BG FN Rate | Baseline Share of BG FP | Key Physical / Geometry Trait (`vehide_train_val_audit.json`) |
|---|---:|---:|---:|---:|---:|---|
| `broken_glass` | 1,815 | 201 | **`0.789`** | 0.25 | 0.06 | Large (`median 261 px` mask), high fill (`0.68`) |
| `lost_parts` | 2,370 | 220 | **`0.610`** | 0.40 | 0.07 | Large (`median 171 px` mask), distinct voids (`0.66` fill) |
| `broken_lights` | 2,324 | 227 | `0.478` | 0.50 | 0.09 | Clear semantic boundaries around lamps |
| `punctured` | 1,994 | 207 | `0.473` | 0.50 | 0.08 | Very small (`37.2%` val `<32×32 px`), high visual contrast holes |
| **`scratch`** | **12,246** | **1,178** | **`0.276`** | **`0.73`** | **`0.38`** | Thin elongated streaks (`0.38` fill, `aspect 3.42×`, `19.5%` small) |
| **`torn`** | **4,535** | **486** | **`0.255`** | **`0.71`** | **`0.20`** | Extreme elongation (`0.22` fill, `aspect 4.77×`), ambiguous seams |
| **`dent`** | **4,708** | **490** | **`0.231`** | **`0.77`** | **`0.11`** | Large (`median 105 px` mask, only `5.5%` small), low contrast |
| **All Classes** | **29,992** | **3,009** | **`0.444`** | — | — | **New `YOLO11s-seg`: `0.4644` Box (Ep30) / `0.447` Mask (Ep45)** |

### Confirmed vs. Hypothesis Breakdown
- **Confirmed:** Moving from `YOLO11s-det` (`0.444` val Box `mAP50`) to `YOLO11s-seg` (`0.4644` val Box / `0.4289` Mask at Ep30, `0.447` Mask at Ep45) did **not** unlock the bottom classes globally; low overall recall (`R = 0.424` vs `0.440` at Ep30) remains the dominant failure mode.
- **Confirmed:** Poor performance on `scratch`, `dent`, and `torn` is **not** caused by lack of samples — together they account for **`71.6%` of all training instances (`21,489 / 29,992`)**.
- **Hypothesis (verify in Exp 0 via Drive artifacts):** `scratch`, `dent`, and `torn` remain the three lowest classes in `YOLO11s-seg`, with Mask IoU `<0.50` penalizing `scratch` and `torn` even more severely than Box IoU when `160×160` masks cannot match elongated slivers or blanket annotations.

---

## 2. Visual Mask & Ground-Truth Annotation Audit

Visual inspection was conducted on rendered GT polygon sheets strictly from `val` ([`val_gt_subpixel_thin_damage.png`](figures/val_gt_subpixel_thin_damage.png), [`val_gt_dent_and_coarse_masks.png`](figures/val_gt_dent_and_coarse_masks.png), [`val_gt_coarse_tiny_fragmented.png`](figures/val_gt_coarse_tiny_fragmented.png)) alongside baseline `val_batch0..2_{labels,pred}.jpg`. *(Note: Predicted masks from the 45-epoch `YOLO11s-seg` model were not available locally.)*

### Confirmed Annotation & Data Pathologies
1. **Radically Inconsistent `scratch` Granularity (Hairline vs. 60%-Door Blankets):**
   - `02012020_102431image933103.jpg` (`val_gt_subpixel_thin_damage.png`) traces a tiny **`1.6 px`-wide** hairline ribbon (`@640`).
   - Conversely, `10012020_162620image842675.jpg` (`val_gt_coarse_tiny_fragmented.png`) draws **one giant single `scratch` mask covering ~60% of an entire silver door**, engulfing clean intact paint and a separate `torn` seam. `19102020_105139image796193.jpg` (`val_gt_dent_and_coarse_masks.png`) shows a wide polygon around near-clean white hood paint next to a thin stripe.
   - Across `train`, **`12.8%` of `scratch` (`1,567` instances)**, **`12.1%` of `punctured`**, **`11.8%` of `val lost_parts`**, and **`10.9%` of `broken_glass`** use **coarse `<6`-vertex polygons** (`6.9%` of `scratch` and `8.1%` of `lost_parts` are literal **4-vertex quadrilaterals**, e.g. full-windshield rectangles `image926539.jpg` and `image523478.jpg`).
2. **Missing Labels on Real Damage (`False-Positive Trap`):**
   - Visually confirmed in `val_batch0_labels.jpg` vs `val_batch0_pred.jpg`: on `3012020_135953image851128.jpg`, a damaged lower-left bumper/headlamp corner had **no GT annotation**, yet the model correctly predicted `torn 0.7`, which validation counts as a **False Positive**. Similar unlabeled damage appears in `val_batch2` (`image530294.jpg` small side tear/missing trim).
3. **Inspectors' Physical Pen/Marker Drawings & Text on Cars:**
   - Visually confirmed across >8 inspected `val` photos (`image280985.jpg`, `image71164.jpg`, `image933103.jpg`, `image576834.jpg`, `image798367.jpg`, `image750298.jpg`, `image502188.jpg`, `image686090.jpg`): field adjusters draw blue/red/black arrows, circles, and handwritten notes (`"móp"`, `"vỡ"`, `"xước"`, license numbers) directly on panels. In `image798367.jpg`, a GT `scratch` polygon literally encompasses a hand-drawn blue marker arrow!
4. **Arbitrary Multi-Class Jigsaw Carving & Same-Class Fragmentation:**
   - `26102020_101442image644728.jpg` (`16` polygons) and `26102020_101515image935289.jpg` (`13` polygons) carve one continuous crushed bumper into tightly adjacent non-overlapping puzzle pieces (`broken_lights`, `torn`, `dent`, `scratch`, `lost_parts`, `punctured`).
   - Continuous scuffs are also split arbitrarily (`mean = 2.11` `scratch` per positive train image, up to `20` instances/img), causing 1-vs-N fragmentation where merged or slightly offset predictions drop below Mask `IoU >= 0.50`.
5. **Cross-Class Polygon Overlap Is Actually Low (AABB Overlap Misconception Disproved):**
   - Quantitative audit (`vehide_train_val_audit.json`) proved cross-class polygon containment `>=70%` occurs in only **`0.14%` of train images (`16/11,607`)** and **`0.0%` (`0/1,161`) of val images**! What looked like chaotic overlapping labels in AABB plots was mostly adjacent non-overlapping jagged polygons whose rectangular bounding boxes overlapped.
6. **Near-Duplicate Incident Bursts:**
   - Visually confirmed in `val_gt_coarse_tiny_fragmented.png` Row 3: `26102020_101442image644728.jpg` (`10:14:42`) and `26102020_101515image935289.jpg` (`10:15:15`) show the **same car (`51G-476.28`) photographed 33 seconds apart**.

---

## 3. Class Imbalance Analysis (Image Counts & Instance Counts)

Visualized in [`class_imbalance_audit.png`](figures/class_imbalance_audit.png) from [`vehide_train_val_audit.json`](vehide_train_val_audit.json):

| Class | Train Images (% of 11,607) | Train Instances (% of 29,992) | Inst / Pos Img | Val Images (% of 1,161) | Val Instances (% of 3,009) |
|---|---:|---:|---:|---:|---:|
| `scratch` | **5,793 (49.91%)** | **12,246 (40.83%)** | 2.11 | **571 (49.18%)** | **1,178 (39.15%)** |
| `dent` | 3,675 (31.66%) | 4,708 (15.70%) | 1.28 | 377 (32.47%) | 490 (16.28%) |
| `torn` | 3,184 (27.43%) | 4,535 (15.12%) | 1.42 | 335 (28.85%) | 486 (16.15%) |
| `lost_parts` | 2,081 (17.93%) | 2,370 (7.90%) | 1.14 | 198 (17.05%) | 220 (7.31%) |
| `broken_lights` | 1,990 (17.14%) | 2,324 (7.75%) | 1.17 | 193 (16.62%) | 227 (7.54%) |
| `broken_glass` | 1,744 (15.03%) | **1,815 (6.05%)** | 1.04 | 193 (16.62%) | **201 (6.68%)** |
| `punctured` | **1,559 (13.43%)** | 1,994 (6.65%) | 1.28 | **155 (13.35%)** | 207 (6.88%) |

- **Imbalance Ratios:** Instance max/min = **`6.75×` (train)** / **`5.86×` (val)** (`scratch` vs `broken_glass`); image max/min = **`3.72×` (train)** / **`3.68×` (val)** (`scratch` vs `punctured`).
- **Co-occurrence Coupling:** In `val`, `scratch` co-occurs with `torn` in `200` images, `dent` in `169`, `punctured` in `124`; `dent + torn` co-occur in `122` images.
- **Confirmed Key Takeaway:** Standard class-frequency imbalance is **inverted relative to AP** on the major weak classes: the rare classes (`broken_glass`, `lost_parts`) scored highest in baseline (`0.789`, `0.610`), while the overrepresented classes (`scratch`, `dent`, `torn`) scored lowest (`0.276`, `0.231`, `0.255`). However, `punctured` appears in the fewest images (`13.4%`) and `broken_lights` / `punctured` can benefit from targeted copy-paste/minority emphasis without further inflating `scratch` domination.

---

## 4. Object Size & `640×640` vs. `896` / `1024` Resolution Audit

Visualized in [`resolution_and_geometry_audit.png`](figures/resolution_and_geometry_audit.png). Native VehiDE photos have median dimensions **`1632×1224`** (`p25=800×600`, `p75=2016×1512`, `max_side=2560`). Resizing to `640` downscales median photos **`2.55×`** (`6.5×` fewer pixels) and `p75` photos **`3.15×`** (`9.9×` fewer pixels). Because YOLO11-seg uses `mask_ratio = 4`, the segmentation prototype grid is **`160×160` at `640`**, **`224×224` at `896`**, and **`256×256` at `1024`** (`1` prototype cell = `4×4` input pixels).

| Validation Class (N=3,009) | Median Mask √Area @640 | Median BBox Fill % | Median OBB Aspect | COCO Small (`<32²`) @640 → @896 → @1024 | OBB Minor `<4 px` (`<1` Proto Cell) @640 → @896 → @1024 | OBB Minor `<8 px` (`<2` Proto Cells) @640 → @896 → @1024 |
|---|---:|---:|---:|---:|---:|---:|
| **`scratch`** | 44.9 px | **38%** | **3.42×** | **19.5% → 11.3% → 9.9%** | **2.5% → 1.2% → 0.6%** *(29→14→7)* | **11.5% → 6.1% → 4.2%** |
| **`punctured`** | **30.7 px** | 57% | 1.95× | **37.2% → 25.6% → 19.3%** | **0.5% → 0.0% → 0.0%** | **8.2% → 4.8% → 2.4%** |
| **`torn`** | 42.8 px | **22%** | **4.77×** | **14.0% → 8.2% → 6.6%** | **1.4% → 0.4% → 0.4%** *(7→2→2)* | **9.5% → 4.7% → 2.9%** |
| **`dent`** | 105.4 px | 60% | 1.98× | 5.5% → 2.7% → 2.2% | 0.0% → 0.0% → 0.0% | 0.2% → 0.0% → 0.0% |
| `broken_lights` | 107.6 px | 49% | 2.06× | 4.4% → 1.8% → 1.3% | 0.0% → 0.0% → 0.0% | 1.8% → 0.9% → 0.4% |
| `lost_parts` | 171.1 px | 66% | 1.87× | 3.6% → 2.3% → 1.4% | 0.0% → 0.0% → 0.0% | 0.0% → 0.0% → 0.0% |
| `broken_glass` | 260.7 px | 68% | 1.63× | 5.0% → 3.5% → 3.5% | 0.0% → 0.0% → 0.0% | 1.0% → 0.5% → 0.0% |

*(Train split shows even higher small-object loss @640: `punctured` `39.3%` small / `24.4%` tiny `<16²`; `scratch` `21.4%` small / `3.1%` (`385` regions) `<4 px` sub-prototype-cell / `13.6%` `<8 px`; `torn` `14.1%` small / `1.5%` (`66` regions) `<4 px`.)*

### Confirmed Conclusions From Size Analysis
1. **Yes — `640` actively hurts `punctured`, `scratch`, and `torn`:** Nearly **`40%` of `punctured`** and **`20%` of `scratch`** fall into COCO Small at `640`, and `~11.5%–13.6%` of scratches are thinner than `2` prototype pixels (`8 px`). `896` halves `<4 px` scratch losses (`2.5% → 1.2%` val; `3.1% → 1.5%` train), and `1024` cuts them by `~3–4×` (`0.6%` val).
2. **Confirmed Exception — `dent` Is NOT Primarily a Resolution/Size Victim:** Only `5.5%` of `val` dents are COCO Small and `0.0%` have `<4 px` thickness (`median mask = 105.4 px`). However, higher resolution still helps preserve fine surface shading ripples and crease edges compressed out by `1632 → 640` downsampling (Hypothesis to test).
3. **Why Moving to Masks Helps Even When AABBs Are Large:** `torn` fills only **`22%`** of its bounding box (`78%` background inside AABB) and `scratch` fills **`38%`**. Mask heads eliminate up to `78%` of background pixels inside bounding boxes, but `160×160` masks quantize diagonal ribbons coarsely.

---

## 5. Validation False Positives & False Negatives Audit

- **Confirmed Overall Telemetry (`YOLO11s-seg` Ep30 val):** `Mask Precision = 0.537`, `Mask Recall = 0.424` (more than **half of GT damage masks are missed**, and **`~46%` of predictions fail `IoU >= 0.50` matched classification**).
- **Confirmed Baseline Mechanisms (`YOLO11s-det` val confusion matrix + `val_batch0..2`):**
  1. **Dominant Recall Collapse (FN → Background):** Baseline missed `77%` of `dent`, `73%` of `scratch`, `71%` of `torn`. Visually observed causes: subtle specular dents (`image528320.jpg`, `image250138.jpg`), sub-32px punctures/scratches, and fragmented micro-labels (`image910143.jpg`).
  2. **Background False Positives Dominated by `scratch` (38%) & `torn` (20%):** Visually traced to three causes: (a) **true unannotated damages** predicted by the model (`image851128.jpg`), (b) **panel seams/reflections/adjuster marker ink**, and (c) **boundary/split IoU mismatch** (`image13675.jpg` full-hood vs half-hood `dent`; `image60880.jpg` 2 predictions vs overlapping GT).
- **Hypothesis (Verify in Exp 0):** Splitting `YOLO11s-seg` FPs by `IoU` threshold (`0.10–0.49` localization/mask-mismatch FP vs `<0.10` background/marker FP vs wrong-class FP) on `val` will reveal how much of the `46%` FP rate comes from coarse GT mask IoU misses vs true clean-panel errors.

---

## 6. Current Training Configuration Review (`config.yaml` Limitations)

Inspecting [`../config.yaml`](../config.yaml) and [`../yolo11_seg/seg_train.py`](../yolo11_seg/seg_train.py):
1. **Effective `320×320` Tile Shrinkage via `mosaic: 1.0` for 36 of 45 Epochs (`close_mosaic = 9`):** Combining `imgsz=640`, `mosaic=1.0`, and `scale=0.5` downscales objects by another `~2×` inside mosaic quadrants during 80% of training — pushing `<32 px` punctures and `<8 px` scratches into `1–2 px` noise.
2. **Default `copy_paste: 0.0` (Disabled):** Wastes native polygon masks that allow clean instance-level paste onto undamaged car panels to boost rare `punctured` / `broken_lights` / `torn` counts cleanly without 4-image mosaic shrinking.
3. **Strict `overlap_mask: true` + Default `mask_ratio: 4`:** `mask_ratio: 4` caps prototype resolution to `imgsz / 4`; meanwhile `0.0%` val polygon overlap means `overlap_mask: false` could also be checked vs `true` only carefully if adjacent masks bleed into each other.
4. **Steep 45-Epoch `cos_lr` & Plateau Signs:** `44.7%` at Epoch 45 (up only `~1.8` pts from `42.89%` at Epoch 30) indicates representation/resolution/label limits rather than epoch starvation.
5. **No Clean-Car Hard Negative Pool (`0` images in `data/negative_controls/`):** The model receives almost zero purely undamaged car frames (`4` empty images in `11,607` train!), incentivizing over-prediction on reflections/trim (`38%` `scratch` BG FP).

---

## 7. Prioritized Controlled Experiment Plan (Strictly 1 Variable Group Per Run, Val-Only Tuning)

All experiments below must run a **1-epoch pilot first**, preserve the exact `11,607 / 1,161 / 1,161` `seed=42` split, log **Box + Mask `mAP@0.5` & `mAP@0.5:0.95` on `val` ONLY** (`test` remains locked until final selection), and keep prior checkpoints untouched.

| Priority | Experiment ID | Isolated Change vs. Baseline (`44.7%` YOLO11s-seg @640) | Target Problem | Confirmed / Hypothesis Expectation |
|---|---|---|---|---|
| **P0** | **`Exp 0` (Diagnostics)** | **No training.** Download `best.pt`, `results.csv`, `MaskPR_curve.png`, `confusion_matrix.png` from Drive; run `val`-only breakdown: per-class Mask AP, Box-vs-Mask gap, and FP taxonomy (`wrong_class` / `IoU 0.1–0.5` / `unlabeled_bg`). | Eliminates blind tuning; establishes exact baseline per-class Mask AP & FP/FN split. | Required prerequisite before choosing resolution vs backbone vs curation priority. |
| **P1** | **`Exp 1` (`Res-896`)** | `yolo11s-seg.pt`, **`imgsz=896`**, `batch=8` (nbs=64), same augs & `45` epochs. | Sub-pixel `<4 px` scratches/punctures & median `1632×1224` downscaling (`160→224` mask grid). | *Hypothesis:* `+3 to +7` Mask `mAP50`, largest gains on `punctured`, `scratch`, `torn`. |
| **P2** | **`Exp 2` (`Aug-Small`)** | On `640` (or winning res): reduce `mosaic: 1.0 → 0.4`, `scale: 0.5 → 0.25`, `close_mosaic: 15`, add **`copy_paste: 0.15`**, **`degrees: 10.0`**, keep `erasing: 0.0`. | Stops mosaic/scale from shrinking tiny `<32 px` instances during first 80% of training. | *Hypothesis:* `+2 to +5` Mask `mAP50` without extra VRAM or compute cost. |
| **P3** | **`Exp 3` (`Model-11m`)** | **`yolo11m-seg.pt`** (medium backbone/neck capacity) at same resolution & augs (`batch=8`, verify VRAM/speed in 1-epoch pilot). | Deeper semantic/texture features for low-contrast `dent` & marker-ink rejection. | *Hypothesis:* `+2 to +4` Mask `mAP50`, especially on `dent` and class precision. |
| **P4** | **`Exp 4` (`Res-1024`)** | **`imgsz=1024`** (`256×256` mask grid), `batch=4` (`nbs=64` on T4) or `batch=8` (L4/A100). | Remaining tiny `<4 px` hairline `scratch` & `punctured` regions (`0.6%` sub-cell). | *Hypothesis:* `+1 to +3` over `896`, with diminishing returns vs `2×` GPU cost on T4. |
| **P5** | **`Exp 5` (`Class-CopyPaste` / Sampling)** | Custom `train` repeat-factor sampling (`×1.5–2.0` on images with `punctured`, `broken_lights`, `torn`, excluding blanket `scratch`-only imgs) + targeted `copy_paste` of rare polygons. *(NOT inverse weighting `scratch`.)* | Improves minority presence (`13.4%` `punctured` imgs) without amplifying noisy `scratch` blankets. | *Hypothesis:* Modest `+1 to +3` gain on rare classes; risk of regression if `scratch` recall drops — check carefully on `val`. |
| **P6** | **`Exp 6` (Path to `>70%`: Data Hygiene + P2 / Tiled / Mask R-CNN)** | (a) Clean/quarantine coarse 4-vertex blanket `scratch` masks & deduplicate 30s burst frames in `train`; audit `val` misses cleanly; (b) test **YOLO11s-seg-P2** (stride-4 detection head) or **SAHI tiled (`800×800` overlap) inference** / **Mask2Former**; (c) add clean undamaged vehicles (`negative_controls`) to suppress marker/paint FPs. | Addresses the raw-label noise ceiling that hyperparameter scaling alone cannot cross. | *Hypothesis:* Only combined **P1–P3 + Data Hygiene + High-Res/P2/Tiled** has a credible path toward `>70%` Mask `mAP50`. |

---

## 8. Compute Requirements Estimate

Grounded in **direct T4 measurements** from `/home/oussama/Pictures/Screenshots/screenshot_2026-12-10_05-35-43.png` (`YOLO11s-seg @ 640`, `batch=16`: **`6.38 GB` VRAM**, **`~7.4 min/epoch`** steady-state train+val+sync = **`~5.6h`** for 45 epochs; `~9.25 min` Epoch 1 pilot). Values for unexecuted runs are **explicitly estimated from `(imgsz/640)²` scaling and parameter ratios**, to be confirmed with a 1-epoch pilot before full execution:

| Experiment | Hardware Needed | Est. VRAM | Est. Epoch Time (T4) | Est. 45-Epoch Total (T4) | Est. 45-Epoch Total (L4 / A100) |
|---|---|---|---|---|---|
| Baseline `YOLO11s-seg @640` (`bs=16`) | T4 (`15 GB`) | **6.38 GB *(measured)*** | **~7.4–9.25 min *(measured)*** | **~5.6–6.9 h *(measured)*** | ~2.0–2.8 h *(est.)* |
| `Exp 0` (`Val` Diagnostics + Plots) | CPU or T4 | < 2 GB | — | **~3–5 min total** | ~1 min |
| `Exp 1` (`YOLO11s-seg @896`, `bs=8`) | T4 (`15 GB`) *(L4 pref.)* | ~7.5–9.5 GB *(est.)* | ~12–15 min *(est.)* | ~9.0–11.5 h *(~2 sessions)* | ~3.5–4.5 h *(est.)* |
| `Exp 2` (`Aug-Small @640`, `bs=16`) | T4 (`15 GB`) | ~6.4 GB *(est.)* | ~7.5–8.0 min *(est.)* | ~5.6–6.0 h | ~2.0–2.5 h *(est.)* |
| `Exp 3` (`YOLO11m-seg @640`, `bs=8–16`) | T4 (`15 GB`) | ~9.5–13.0 GB *(est.)* | ~11–14 min *(est.)* | ~8.3–10.5 h | ~3.0–4.0 h *(est.)* |
| `Exp 3b` (`YOLO11m-seg @896`, `bs=4–8`) | **L4 (`24 GB`) / A100** | ~12–16 GB *(est.)* | ~20–26 min *(T4 prohibitive)* | ~15–19.5 h *(not rec. T4)* | ~5.0–7.0 h *(est.)* |
| `Exp 4` (`YOLO11s-seg @1024`, `bs=4` T4 / `8` L4) | **L4 (`24 GB`) / A100** *(T4 tight `bs=4`)* | ~9.0–11.5 GB at `bs=4` *(est.)* | ~16–22 min *(est.)* | ~12.0–16.5 h | ~4.5–6.5 h *(est.)* |
| `Exp 5` (`Class-CopyPaste` / Sampler) | Same as host model | +0–0.5 GB | Same + ~5–15% dataloader | +0.3–1.0 h | +0.1–0.4 h |

---

## References & Evidence Artifacts Generated (Read-Only Audit)
- Quantitative JSON (`train` + `val` only): [`vehide_train_val_audit.json`](vehide_train_val_audit.json)
- Class Imbalance Chart: [`figures/class_imbalance_audit.png`](figures/class_imbalance_audit.png)
- Size & Prototype Stride-4 Chart: [`figures/resolution_and_geometry_audit.png`](figures/resolution_and_geometry_audit.png)
- Visual `val` Sub-Pixel Thin Masks: [`figures/val_gt_subpixel_thin_damage.png`](figures/val_gt_subpixel_thin_damage.png)
- Visual `val` Dent & Coarse Masks: [`figures/val_gt_dent_and_coarse_masks.png`](figures/val_gt_dent_and_coarse_masks.png)
- Visual `val` Quads, Tiny Punctures & Burst Jigsaw Clusters: [`figures/val_gt_coarse_tiny_fragmented.png`](figures/val_gt_coarse_tiny_fragmented.png)
