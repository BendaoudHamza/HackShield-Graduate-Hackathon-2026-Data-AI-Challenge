# Experiment: `yolo11s_seg_7h` (YOLO11s-seg · Native VehiDE Polygons · 7-Hour GPU Budget)

Isolated experiment inside `entrainement de model/experiments/yolo11s_seg_7h/`.
Existing YOLO11s-det baseline checkpoints, ONNX exports, `src/*` modules, datasets, and the VeriClaim production app remain **100% unmodified**.

---

## 1. Key Differences vs. YOLO11s-det Baseline (`0.4291` test mAP@0.5)

| Parameter | Baseline (`yolo11_run`) | Experiment (`yolo11s_seg_7h`) |
|---|---|---|
| Architecture & Init | `yolo11s.pt` (AABB detection) | **`yolo11s-seg.pt`** (Transfer Learning instance segmentation) |
| Supervision Targets | Converted bounding boxes | **Original VehiDE polygons** (`all_x`, `all_y`, median 14 vertices) |
| Splits & Seed | `11,607 / 1,161 / 1,161` (`seed=42`) | **Identical** (`load_audited_vehide_splits`) |
| Training Budget | Fixed `30` epochs (`~2.4h`) | **Pilot-measured `7.0 hours` GPU budget** (`~60–70` estimated epochs) |
| Augmentation | `erasing=0.4`, `hsv_s=0.5`, `hsv_v=0.35` | **`erasing=0.0`**, **`hsv_s=0.30`**, **`hsv_v=0.20`**, `close_mosaic = 20%` of budget |
| Early Stopping | `patience=6` | **`0` (disabled)**; `best.pt` & `last.pt` saved separately to Drive every epoch |
| Evaluation Metrics | Box `mAP@0.5` only | **Box & Mask `mAP@0.5` + `mAP@0.5:0.95`**, deltas vs `0.4291`, ONNX CPU check |

---

## 2. Two-Session Colab T4 Resume Protocol (7-Hour Budget)

1. Open [`Nexora_YOLO11s_Seg_7h.ipynb`](Nexora_YOLO11s_Seg_7h.ipynb) in Google Colab (`Runtime -> Tesla T4 GPU`).
2. Run **Sections 1–5** (mounts Drive, checks GPU, audits VehiDE, builds `/content/_yolo11s_seg_cache/` polygon dataset).
3. Run **Section 6** (`RUN_PILOT_PROBE = True`) **once**: runs a 1-epoch T4 pilot + Drive sync timing check and computes exact `calculated_epochs` + `close_mosaic_epochs` for 7 hours -> saves `outputs/metrics/pilot_budget.json`.
4. Run **Section 7** with `RUN_FULL_TRAINING = True`, `RESUME_FROM_DRIVE = False`.
   - Training runs on local `/content/` SSD for speed and atomically mirrors `last.pt`, `best.pt`, and `results.csv` to Google Drive after **every epoch** (`budget_state.json` records cumulative GPU hours).
5. If Google Colab disconnects (~3.5–4h free-tier session limit):
   - Open a fresh T4 session, run **Sections 1–5** (to rebuild `/content/_yolo11s_seg_cache/`), skip Section 6, set **`RUN_FULL_TRAINING = True`** and **`RESUME_FROM_DRIVE = True`** in **Section 7**, and execute to finish the remaining epochs cleanly!
6. Run **Sections 8–11** to export `model.onnx`, verify independent CPU ONNX `Box + Mask mAP@0.5` and `mAP@0.5:0.95`, compare against baseline, and inspect GT-vs-Pred polygon strips.
