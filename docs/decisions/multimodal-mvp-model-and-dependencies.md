# Multimodal MVP — Pretrained Vision Model, PDF Parser & Dependency Record

## 1. Pretrained Vehicle Damage Detection Model

- **Model ID**: `shanexf/car-damage-yolo11m-ft`
- **Model Card**: https://huggingface.co/shanexf/car-damage-yolo11m-ft
- **Pinned Revision (Git commit SHA)**: `0f389e0277d4c92bdeb97f69f6c5a17a76325a02`
- **Weight Filename**: `damage_best.pt`
- **Weight Size**: `40,502,252` bytes (~38.6 MiB)
- **Weight LFS SHA-256**: `c3897968f77c7624a32a269ea6c8d92100f14d4383743f8be353de2f92e2d3e1`
- **Architecture**: YOLO11m (20.1M parameters), fine-tuned from `ReverendBayes/YOLO11m-Car-Damage-Detector`
- **Target Damage Classes (6)**:
  1. `dent`
  2. `scratch`
  3. `crack`
  4. `shattered_glass`
  5. `broken_lamp`
  6. `flat_tire`
- **Weight Storage Policy**: Stored locally outside Git-tracked source files (e.g., `models/car-damage-yolo11m-ft/damage_best.pt`, ignored via `.gitignore`, or explicitly configured via `VERICLAIM_DAMAGE_MODEL_PATH`). Never committed to Git.

### Licensing & Governance Constraints

**STATUS: NOT COMMERCIALLY CLEARED OR UNRESTRICTED — HACKATHON / PROTOTYPE EVALUATION ONLY.**

1. **Ultralytics Runtime (`ultralytics`)**: Licensed under **GNU AGPL-3.0** (strong copyleft, including network/SaaS deployment obligations) unless a commercial Enterprise license is obtained from Ultralytics.
2. **Model Checkpoint (`shanexf/car-damage-yolo11m-ft` / `damage_best.pt`)**: The Hugging Face repository does not declare a permissive open-source license in its metadata (`cardData`). It derives from `ReverendBayes/YOLO11m-Car-Damage-Detector` (YOLO11m / Ultralytics ecosystem).
3. **Training Data (`CarDD`, Wang et al., IEEE T-ITS 2023 + `Carparts-Seg`)**: The model card explicitly notes that the weights were fine-tuned on CarDD, distributed by its authors under a specific licensing agreement (`https://cardd-ustc.github.io/`), typically restricting use to academic/non-commercial research. Use of `damage_best.pt` must respect those terms.
4. **Accuracy & Epistemic Disclaimer**: Model card validation metrics (e.g., CarDD val mAP50 = 0.924, clean-car false-alarm rate = 4.0%) are self-reported by the checkpoint author on CarDD/Carparts-Seg and must NOT be presented as VeriClaim verified accuracy without an independent labeled evaluation set.

### Inference & Epistemic Invariants

- Supports raster image formats: `.jpg`, `.jpeg`, `.png`, `.webp`.
- Preserves existing `SVGFixtureImageBackend` for `.svg` synthetic fixtures.
- Lazy weight loading with singleton/instance reuse (never reloaded per image).
- CPU inference supported by default; CUDA used automatically when available (or explicit `device` config).
- **Candidate semantics**: Model detections are unverified candidates, not confirmed physical damage. Detection scores are uncalibrated model confidences, not calibrated probabilities of correctness.
- Severity is **never** inferred from detection confidence (`severity="unknown"`).
- Vehicle panel location is **never** inferred from a bounding box alone (`vehicle_zone="zone non identifiee"`).
- Zero detections return `status="no_damage_detected"` (`detected_damage=False`) with an explicit warning/summary stating that absence of detections is **not** proof of no damage.

### Observed Local Two-Image Verification (2026-12-11, CPU, Default Threshold `0.25`)

To verify live local loading and inference without fabricating detections or tuning thresholds on toy samples, two openly licensed Wikimedia Commons photos (stored strictly outside the Git repository) were evaluated with `damage_best.pt` on `cpu` (`torch==2.15.0+cpu`, cold model load `4169.13 ms`, single instance reused):

1. **Damaged vehicle** (`File:Front bumper broken.jpg`, Kulmalukko, CC BY-SA 3.0, `2121 × 1188`): `4454.28 ms` (first warm-up inference) -> 7 candidate boxes (`flat_tire` 0.9602, `scratch` 0.8871, `flat_tire` 0.8679, `scratch` 0.4363, `dent` 0.4149, `shattered_glass` 0.2970, `shattered_glass` 0.2739). Informal visual inspection observed real damage boxes alongside likely false-positive `flat_tire` triggers on rusted steel wheels.
2. **Clean vehicle** (`File:2009 Renault Clio Storia front.JPG`, Corvettec6r, Public Domain, `2276 × 1640`): `286.28 ms` (warm inference) -> **2 false-positive candidate boxes** (`shattered_glass` 0.9354 on intense sky/tree windshield reflections; `scratch` 0.5641 on dappled leaf reflections across the glossy hood).

**Safety takeaway**: This experiment confirms empirically that raw pretrained detections can fire high-confidence false positives on reflections and must remain strictly non-decisional. No thresholds were tuned against these two images, and no accuracy claim is made. Because `vehicle_zone="zone non identifiee"` and `severity="unknown"` are preserved, `ReflectionAgent` flags visual-zone uncertainty, `FraudAssessment` produces no fraud signal from the image detection alone, and `DecisionRouter` routes to `human_review`.

## 2. PDF Extraction & OCR Runtime

- **Digital PDF Extraction**: `pypdf` (BSD-3-Clause) extracts text page by page with preserved page references (`#page=N`) while reusing existing repair-estimate field normalization, missing-field tracking, pipe-table extraction, and honest status handling (`extracted`, `partial`, `scanned_ocr_required`, `ocr_extracted`, `empty`, `unsupported`, `failed`).
- **Scope Boundary**: `pypdf` performs native digital text extraction only — it is **not** OCR software.
- **Encrypted PDFs**: Detected explicitly via `pypdf` encryption checks and reported honestly as `status="failed"` with an explicit encryption error message.
- **Scanned PDFs & Local OCR**:
  - A bounded optional `TesseractCLIOCRBackend` adapter implementing the existing `OCRBackend` protocol resolves local `tesseract` and `pdftoppm` binaries (with explicit default `eng+fra` language configuration) without adding paid APIs or heavy Python OCR stacks.
  - Verified locally on this workstation with **Tesseract `v5.4.0.20240606`** (`eng`, `fra`, `osd`) and **Poppler `26.09.0`** (`pdftoppm`): `TesseractCLIOCRBackend.is_available()` returns `True`, image-only scanned PDFs with bilingual EN/FR text are extracted with `is_scanned=True`, `ocr_applied=True`, `status="ocr_extracted"`, and preserved `#page=N` provenance, while native digital PDFs continue using `pypdf` directly without invoking OCR.
  - Whenever `tesseract` or `pdftoppm` is absent (or `PDFAnalysisAgent()` runs with `ocr_backend=None`, or OCR fails at runtime), the backend and UI honestly display `status="scanned_ocr_required"`, `is_scanned=true`, and `ocr_applied=false`.

## 3. Dependency Changes & Weight Redistribution Policy

- **No weight redistribution**: `models/` and `*.pt` are ignored in `.gitignore`; checkpoint weights are never committed or redistributed with this repository.
- **No commercial clearance**: Ultralytics (`AGPL-3.0`) and `shanexf/car-damage-yolo11m-ft` (CarDD dataset terms) remain strictly restricted to prototype/hackathon evaluation.

- **Core dependencies (`[project.dependencies]`)**:
  - `pypdf>=7.0,<8` (BSD-3-Clause) — reliable page-by-page digital PDF extraction.
  - `pillow>=12.0,<14` (MIT-CMU) — raster image format validation and corrupt-image detection for JPEG/JPG/PNG/WEBP.
- **Optional vision extra (`[project.optional-dependencies].vision`)**:
  - `ultralytics>=8.4,<9` (AGPL-3.0 — opt-in only; pulls in `torch`, `torchvision`, `opencv-python`, `numpy`).
  - `huggingface-hub>=2.0,<3` (Apache-2.0 — optional pinned revision download helper for local smoke tests).
