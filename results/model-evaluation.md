# VeriClaim — Model, Multimodal & Operational Evaluation

- **Team**: CORLEONE DUO (Yassir Bahraoui `<yassir.bahraoui.87@edu.uiz.ac.ma>` & Laghrib Salim `<sa.laghrib@edu.umi.ac.ma>`)
- **Official Submission Branch**: `BRANCH_CORLEONE-DUO` (development branch: `feature/core-decision-yassir`)
- **Machine-Readable Metrics**: [`results/evaluation-metrics.json`](./evaluation-metrics.json)
- **Reproducible Evaluation Runner**: [`scripts/evaluation/run_evaluation.py`](../scripts/evaluation/run_evaluation.py)
- **Execution Mode**: Local deterministic offline execution only (zero external paid LLM calls; no production confidence thresholds modified; no organizer files modified).

> **Strict Evidence Classification Policy**: Every result below is explicitly categorized into one of five tiers:
> 1. **Quantitative evaluation with independent ground truth**
> 2. **Controlled synthetic tests**
> 3. **Smoke tests**
> 4. **Qualitative observations**
> 5. **Not evaluated**

---

## 1. Local Dataset & Annotation Inventory

Before running any benchmark, all local directories (`data/`, `models/`, `tests/`, `results/`) were inspected without downloading external datasets automatically:

| Dataset / Source | Samples Available Locally | Annotation Availability | Annotation Format | Classes / Scenarios Covered | Suitability for Quantitative Evaluation |
|---|---:|---|---|---|---|
| `data/synthetic-dataset/` (Organizer 4-Case Pack) | `4` claims (`CLM-SYN-001`..`004`), `4` policies, `1` contract | Scenario-level development expectations (`expected-results.json`) | JSON (`coverage_decision`, `route`, `fraud_risk`, `required_citations`) | Covered collision; missing evidence; timing/amount contradiction; mechanical failure (`POL-SYN-AUTO-004` mismatch) | **Partial** — suitable for deterministic agreement and citation-integrity audits only; **NOT** suitable for statistical fraud P/R/F1 or threshold tuning |
| `data/sample-claim/` (Organizer Minimal Demo Pack) | `1` claim, `3` SVG diagrams, `1` `.txt` estimate | Illustrative `expected-evidence-store.json` + known text fields | JSON + SVG + UTF-8 text | Synthetic collision SVGs + `DEV-001` repair estimate | **No** — minimal demonstration and deterministic regression fixture only |
| `data/vehide/` (VehiDE Kaggle Dataset) | `0` images | `0` JSON annotation files (`README.md` only; ~2.35 GB Kaggle archive not downloaded) | VIA polygon/region JSON (external) | None locally | **Unavailable locally** — cannot compute vision P/R/F1/mAP |
| `models/car-damage-yolo11m-ft/` | `1` weight file (`damage_best.pt`, `40,502,252` bytes, git-ignored) | None (model weights only) | PyTorch / Ultralytics `.pt` | Pretrained on CarDD (`dent`, `scratch`, `crack`, `shattered_glass`, `broken_lamp`, `flat_tire`) | **Weights only** — no evaluation split included |
| Openly licensed local test photos (outside Git, passed via `--vision-image`) | `2` JPEGs (`damaged_front_bumper.jpg`, `clean_renault_clio.jpg`) | No bounding-box annotations (scene-level damaged vs. clean only) | Unlabeled RGB JPEG (`2121×1188`, `2276×1640`) | 1 damaged car (CC BY-SA 3.0), 1 clean car (Public Domain) | **Smoke & qualitative false-positive inspection only** — not a ground-truth bbox benchmark |
| Controlled synthetic PDF & OCR corpus (`scripts/evaluation/pdf_ocr_eval.py`, temp dir) | `16` docs (`4` pos + `5` neg digital; `4` pos + `3` neg scanned) | Exact known reference text & expected structured fields | Programmatic reference strings + field dicts | FR/EN/bilingual estimates, multi-page, pipe tables, partial missing fields, corrupt/empty/0-page/encrypted/unsupported/OCR-failure | **Controlled synthetic tests only** — exact CER/WER on clean 200-DPI renders; **NOT** representative of noisy/skewed real-world scans |

---

## 2. Tier 1 — Quantitative Evaluation with Independent Ground Truth

| Domain / Metric | Status | Explanation |
|---|---|---|
| Vision Object Detection (`Precision`, `Recall`, `F1`, `mAP@0.50`, `mAP@0.50:0.95`, per-class P/R, confusion matrix) | **Not evaluated — no independent ground-truth annotations** | `data/vehide/` contains only `README.md` (`0` images, `0` annotation JSONs). No labeled automotive damage benchmark is present locally. |
| Real-World Fraud Detection (`Precision`, `Recall`, `F1`, confusion matrix) | **Not evaluated** | Only 4 scenario-based development claims exist in `data/synthetic-dataset/`; statistical fraud metrics require an independent labeled fraud dataset. |
| Real-World Scanned Repair-Estimate OCR (`CER`, `WER`, field accuracy on real garage scans) | **Not evaluated** | No corpus of real-world noisy/skewed/handwritten scanned repair estimates with ground-truth transcriptions exists in this repository. |
| External Live LLM Cost per Claim & Scale Latency | **Not evaluated** | No external paid LLM calls were executed during this evaluation; prior milestone artifacts (`results/milestone-2.*.json`) cover 4 synthetic smoke cases only. |

---

## 3. Tier 2 — Controlled Synthetic Tests

### 3A. Digital PDF & Text Extraction (`pypdf==7.3.1` + UTF-8 `.txt`, OCR disabled)

Evaluated via `PDFAnalysisAgent(ocr_backend=None)` over 4 positive documents (`repair-estimate.txt`, 1-page FR PDF, 2-page bilingual PDF with pipe table, partial PDF missing `amount_eur` & `estimate_date`) and 5 negative documents (`corrupt.pdf`, `empty.pdf`, `zero_pages.pdf`, `encrypted.pdf`, `notes.docx`), repeated `N=5` times per positive document (`20` timed runs total):

| Metric | Result | Notes |
|---|---|---|
| Aggregate structured field exact match | **`19 / 19` (`100.0%`)** | `reference` `4/4`, `vehicle_model` `3/3`, `damaged_zone` `4/4`, `amount_eur` `3/3`, `estimate_date` `3/3`, `policy_id` `2/2` |
| `vehicle_registration` exact match | **Not applicable** | Intentionally not extracted by `PyPDFDocumentBackend` per synthetic-data privacy policy |
| `document_type` accuracy | **`4 / 4` (`100.0%`)** | All classified `repair_estimate` |
| `page_references` correctness | **`4 / 4` (`100.0%`)** | Exact `#page=1` and multi-page `#page=1`, `#page=2` preservation |
| Missing-field detection accuracy | **`4 / 4` (`100.0%`)** | Partial PDF honestly returned `status="partial"` with `missing_fields=["amount_eur", "estimate_date"]` |
| Table extraction | **`1 / 1` pipe-table doc (`4 / 4` overall)** | Extracted structured pipe table on page 1 of multi-page PDF |
| Negative / error handling (corrupt, empty, 0-page, encrypted, `.docx`) | **`5 / 5` (`100.0%`)** | Returned `failed`, `empty`, `empty`, `failed`, `unsupported` with `ocr_applied=false` |
| Extraction failures on valid documents | **`0 / 4`** | Zero parser crashes; `ocr_applied=false` on all native digital documents |
| Extraction latency (`N=20` runs) | **Mean `1.410 ms`**, Median `1.276 ms`, Min `0.372 ms`, Max `3.160 ms`, Emp. p95 `2.706 ms` | Pure local `pypdf`/text parsing |

### 3B. Scanned Image-Only PDF OCR (`tesseract v5.4.0.20240606` + `pdftoppm 26.09.0`, `eng+fra`)

> **Scope Warning**: The numbers below are measured on **clean synthetic Pillow-rendered image-only PDFs** (200 DPI, Arial sans-serif font, verified `0` native `pypdf` characters before OCR). They verify end-to-end OCR transcription, `CER`/`WER` plumbing, and field parsing under controlled clean conditions — they are **NOT** a general real-world scanned-document OCR accuracy benchmark.

Evaluated over 4 positive image-only scanned PDFs (`scanned_bilingual_single_page.pdf`, 2-page `scanned_french_multipage.pdf`, `scanned_english_decimal_amount.pdf`, `scanned_partial_missing_fields.pdf`) repeated `N=3` times (`12` timed runs) plus 3 negative/failure cases:

| Metric | Result | Numerator / Denominator & Notes |
|---|---|---|
| Controlled synthetic **CER** = `(S+D+I) / RefChars` | **`0.000000` (`0.0%`)** | `0` edits / `604` reference characters (whitespace-normalized across 4 docs) |
| Controlled synthetic **WER** = `(S+D+I) / RefWords` | **`0.000000` (`0.0%`)** | `0` edits / `82` reference words (whitespace-normalized across 4 docs) |
| Aggregate structured field exact match (post-OCR) | **`18 / 18` (`100.0%`)** | `reference` `4/4`, `vehicle_model` `3/3`, `damaged_zone` `4/4`, `amount_eur` `3/3`, `estimate_date` `3/3`, `policy_id` `1/1` |
| `document_type` accuracy | **`4 / 4` (`100.0%`)** | All `repair_estimate` |
| `page_references` correctness | **`4 / 4` (`100.0%`)** | Verified `#page=1` and multi-page `#page=1`, `#page=2` |
| Missing-field detection accuracy | **`4 / 4` (`100.0%`)** | Partial scan returned `status="partial"`, `is_scanned=true`, `ocr_applied=true`, `missing_fields=["amount_eur", "estimate_date"]` |
| Native `pypdf` characters prior to OCR | **`0` on all `4 / 4` docs** | Confirms OCR genuinely executed |
| Negative / failure handling | **`3 / 3` (`100.0%`)** | OCR disabled -> `scanned_ocr_required` (`ocr_applied=false`); invalid language -> `scanned_ocr_required` (`ocr_applied=false`, explicit error); corrupt PDF -> `failed` (`ocr_applied=false`) |
| OCR failures on valid scanned documents | **`0 / 4`** | Zero unexpected OCR crashes |
| OCR latency (`N=12` runs; 1–2 pages) | **Mean `974.025 ms`**, Median `868.158 ms`, Min `646.569 ms`, Max `1492.269 ms` | p95 not reported (`N=12 < 20`). 1-page docs ~`736–831 ms`; 2-page doc ~`1481–1841 ms` |

### 3C. Synthetic Claims Pipeline & Perturbations (`ClaimsPipeline(early_exit_mode="shadow")`)

Evaluated programmatically over the 4 official synthetic claims (`N=10` repeats each = `40` timed executions) plus 4 controlled degraded/adversarial perturbations:

- **Coverage agreement**: `3 / 4` (`75.0%`) — sole discrepancy is the documented `CLM-SYN-004` contractual scope mismatch (`POL-SYN-AUTO-004` declares only `third_party_liability` while Clause `C-02` applies only to `collision_damage`).
- **Fraud risk band agreement**: `4 / 4` (`100.0%`).
- **Final route agreement**: `3 / 4` (`75.0%`) — sole discrepancy is `CLM-SYN-004` routing to `human_review` instead of `automatic`.
- **Clause citation comparison**: `3 / 4` contain all organizer `required_citations` (`CLM-SYN-002` cites `["C-03", "C-01"]` vs. expected `["C-03"]` because `C-01` is the triggered collision coverage part whose consistency remained unknown; `CLM-SYN-004` cites `[]` due to the contractual mismatch).
- **Evidence & clause citation integrity**:
  - Valid evidence citations: **`25 / 25`** (`0` invalid).
  - Valid contract clause citations: **`6 / 6`** (`0` invalid).
  - Validation failures: **`0 / 4`**.
  - Coherence failures: **`0 / 4`** (`24 / 24` individual coherence checks passed).
  - `not_applicable` evidence isolation: **`4 / 4`** (`CLM-SYN-004` marked all 4 bodywork repair-estimate evidences `not_applicable`; `0` appeared in contradictions or fraud signals).
- **Degraded & false-positive perturbations**: **`4 / 4`** safely abstained (`undetermined` -> `human_review`) with `0` false fraud signals:
  1. Corrupt PDF (`pdf_status="failed"`) -> `undetermined` / `unknown` / `human_review` (`9.265 ms`)
  2. Scanned PDF without OCR (`pdf_status="scanned_ocr_required"`, `is_scanned=true`, `ocr_applied=false`) -> `undetermined` / `unknown` / `human_review` (`86.167 ms`)
  3. Missing all attachments -> `undetermined` / `unknown` / `human_review` (`5.313 ms`)
  4. High-confidence raster false positive (`0.94` `shattered_glass`, `vehicle_zone="zone non identifiee"`, `severity="unknown"`) -> `ReflectionAgent` `corrected` -> `undetermined` / `unknown` / `human_review` (`21.916 ms`, `0` fraud signals)
- **SVG organizer fixture backend (`SVGFixtureImageBackend`, `N=30` runs = 3 SVGs × 10 repeats)**: Mean `0.497 ms`, Median `0.488 ms`, Min `0.444 ms`, Max `0.597 ms`.

---

## 4. Tier 3 — Smoke Tests (Local Vision Model `shanexf/car-damage-yolo11m-ft`)

- **Model**: `shanexf/car-damage-yolo11m-ft`, pinned revision `0f389e0277d4c92bdeb97f69f6c5a17a76325a02`, weight file `models/car-damage-yolo11m-ft/damage_best.pt` (`40,502,252` bytes, git-ignored).
- **Configuration (unmodified)**: `confidence_threshold=0.25`, `imgsz=640`, target classes `["dent", "scratch", "crack", "shattered_glass", "broken_lamp", "flat_tire"]`.
- **Runtime Hardware**: Windows 11, Intel64 CPU, Python `3.14.2`, `torch==2.15.0+cpu` (`cuda_available=false`), `ultralytics==8.4.234`, resolved device `cpu`.

### Latency & Memory Measurements (Local CPU)

| Measurement | Sample Size | Measured Value |
|---|---:|---|
| Pure cold model load (`YOLO(weights)`) | `1` | `261.501 ms` (RSS `246.04 MB` -> `347.51 MB`, `+101.47 MB`) |
| First inference call (includes PyTorch/Ultralytics cold warmup on `damaged_front_bumper.jpg`) | `1` | `3574.177 ms` (post-inference RSS `654.73 MB`) |
| Warm inference — `damaged_front_bumper.jpg` (`2121×1188`) | `5` | Mean `249.946 ms`, Median `242.952 ms`, Min `219.029 ms`, Max `283.970 ms` |
| Warm inference — `clean_renault_clio.jpg` (`2276×1640`) | `5` | Mean `463.966 ms`, Median `443.621 ms`, Min `362.945 ms`, Max `613.641 ms` |
| Combined warm raster inference | `10` | Mean `356.956 ms`, Median `323.458 ms`, Min `219.029 ms`, Max `613.641 ms` (p95 not reported for `N=10 < 20`) |

### Observed Candidate Detections (Not Ground-Truth Validated)

| Image & License | Scene Type | Observed Detections (`conf >= 0.25`) | Returned Zone & Severity |
|---|---|---|---|
| `damaged_front_bumper.jpg` (Wikimedia Commons `File:Front bumper broken.jpg`, Kulmalukko, CC BY-SA 3.0) | Damaged vehicle | `7` candidate boxes: `flat_tire` (`0.9602`), `scratch` (`0.8871`), `flat_tire` (`0.8679`), `scratch` (`0.4363`), `dent` (`0.4149`), `shattered_glass` (`0.2970`), `shattered_glass` (`0.2739`) | `vehicle_zone="zone non identifiee"`, `severity="unknown"` |
| `clean_renault_clio.jpg` (Wikimedia Commons `File:2009 Renault Clio Storia front.JPG`, Corvettec6r, Public Domain) | Clean vehicle | **`2` false-positive boxes**: `shattered_glass` (`0.9354`), `scratch` (`0.5641`) | `vehicle_zone="zone non identifiee"`, `severity="unknown"` |

### Vision Error-Handling Checks (`2 / 3` passed; 1 real runtime edge case discovered)

| Check | Expected | Actual | Notes |
|---|---|---|---|
| `missing_model_weights` | `status="failed"` | `status="failed"`, `detected_damage=None` | **Passed** — explicit error message, no silent fallback |
| `unsupported_bmp_image` | `status="unsupported"` | `status="unsupported"`, `detected_damage=None` | **Passed** — explicit extension rejection |
| `corrupt_jpeg_image_post_ultralytics_import` | `status="failed"` | Unhandled `ModuleNotFoundError: No module named 'pi_heif'` | **Genuine runtime edge case discovered**: once `ultralytics` is imported in-process, `ultralytics.utils.patches.image_open` monkey-patches `PIL.Image.open` and raises `ModuleNotFoundError('pi_heif')` on corrupt JPEGs instead of `PIL.UnidentifiedImageError`. Production code was left unmodified during this read-only evaluation; catching `ModuleNotFoundError` / `Exception` in `_inspect_raster_image()` is logged as a targeted post-evaluation fix. |

---

## 5. Tier 4 — Qualitative Observations

1. **Clean-Vehicle Reflection False Positives**: On `clean_renault_clio.jpg`, YOLO11m emitted high-confidence false positives (`0.9354` `shattered_glass` on windshield sky/tree reflections and `0.5641` `scratch` on hood leaf reflections). Similarly, on `damaged_front_bumper.jpg`, two wheel-area `flat_tire` boxes (`0.9602`, `0.8679`) appear alongside genuine bodywork damage. This validates VeriClaim's architectural safeguard: model confidence scores are **uncalibrated**, detections are **unverified candidates** (never confirmed physical damage), `vehicle_zone` stays `"zone non identifiee"`, `severity` stays `"unknown"`, and `ReflectionAgent` + `DecisionRouter` prevent automatic approval or false fraud escalation.
2. **Contractual Precision vs. Scenario Expectations (`CLM-SYN-004`)**: Rather than silently stretching Clause `C-02` outside its `collision_damage` scope onto `POL-SYN-AUTO-004` (`third_party_liability` only), `CoverageEngine` abstains (`undetermined` -> `human_review`), demonstrating policy-grounded traceability over overfitting to 4 visible development labels.
3. **Deterministic vs. Multimodal Latency Profile**: End-to-end deterministic claim evaluation runs in `~23 ms` (`~841 KB` Python peak traced memory), while local CPU YOLO11m inference adds `~250–464 ms` warm per image (after `~262 ms` weight load + `~3.6 s` first-call warmup, `~409 MB` RSS growth) and local Tesseract OCR adds `~0.65–1.49 s` per 1–2 page scanned PDF.

---

## 6. Tier 5 — Summary of Operational Performance (Separated by Component)

| Component | Mode / Device | Sample Size | Mean (ms) | Median (ms) | Min (ms) | Max (ms) | Memory Observation |
|---|---|---:|---:|---:|---:|---:|---|
| Deterministic `ClaimsPipeline` (4 synthetic claims) | Offline CPU (`shadow` early-exit) | `40` (`4×10`) | `23.126` | `23.805` | `17.691` | `31.445` | RSS `+2.05 MB` (`53.33 -> 55.38 MB`), `tracemalloc` peak `840.97 KB` |
| SVG Fixture Analyzer (`SVGFixtureImageBackend`) | Offline CPU | `30` (`3×10`) | `0.497` | `0.488` | `0.444` | `0.597` | Negligible |
| Digital PDF / `.txt` Extraction (`pypdf==7.3.1`) | Offline CPU (no OCR) | `20` (`4×5`) | `1.410` | `1.276` | `0.372` | `3.160` | Negligible |
| Local Scanned PDF OCR (`tesseract 5.4` + `pdftoppm`) | Offline CPU (`eng+fra`) | `12` (`4×3`) | `974.025` | `868.158` | `646.569` | `1492.269` | Subprocess CLI (`pdftoppm` + `tesseract`) |
| Local YOLO11m Cold Load | Offline CPU (`torch 2.15+cpu`) | `1` | `261.501` | — | — | — | RSS `+101.47 MB` (`246.04 -> 347.51 MB`) |
| Local YOLO11m First Inference (Warmup) | Offline CPU (`imgsz=640`) | `1` | `3574.177` | — | — | — | Post-inference RSS `654.73 MB` |
| Local YOLO11m Warm Inference | Offline CPU (`imgsz=640`) | `10` (`2×5`) | `356.956` | `323.458` | `219.029` | `613.641` | Model instance reused from cache |
| External LLM Calls / Cost | — | `0` | **Not evaluated** | — | — | — | External paid LLM calls excluded from offline benchmark |
