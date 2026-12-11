# VeriClaim — Final Technical & Evaluation Report

**AXA HackShield Graduate Hackathon 2026 — Data & AI Challenge**

| Field | Details |
|---|---|
| **Team Name** | **CORLEONE DUO** |
| **Member 1** | Yassir Bahraoui — `yassir.bahraoui.87@edu.uiz.ac.ma` |
| **Member 2** | Laghrib Salim — `sa.laghrib@edu.umi.ac.ma` |
| **Project** | VeriClaim — Traceable Multimodal Automobile-Insurance Claim Verification |
| **Official Submission Branch** | `BRANCH_CORLEONE-DUO` (in fork `Yes-sir404/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`) |
| **Report Date** | 2026-12-11 |

> **Scientific Honesty & Evidence Policy**: Every quantitative result reported in this document comes directly from local execution of the VeriClaim codebase on this workstation (recorded in `results/evaluation-metrics.json`, `results/evaluation-report.md`, and `results/model-evaluation.md`). Metrics requiring an independent labeled benchmark — including real-world fraud Precision/Recall/F1, vision mAP/Precision/Recall on labeled automotive damage annotations, real-world scanned repair-estimate OCR CER/WER, and live external LLM cost per claim — are explicitly marked **Not evaluated**.

---

## 1. Project Description & Problem Addressed

Automobile-insurance claim handling requires reconciling heterogeneous evidence across multiple modalities: structured intake declarations, repair estimates (native digital PDFs, scanned documents, or plain text), vehicle damage photographs, and contractual policy schedules/clauses. Standard end-to-end LLM pipelines struggle with three production risks:

1. **Unverified Hallucinations & Invented Citations**: Models may invent policy clauses, cite non-existent evidence, or conflate visual confidence scores with legal proof.
2. **Conflating Coverage, Insufficiency, and Fraud**: Missing documents or ambiguous visual evidence are frequently misclassified as fraud rather than routed for human verification, while excluded perils (such as mechanical failure) may be improperly approved or mislabeled.
3. **Lack of Auditability**: Regulators and claims adjusters require deterministic traceability linking every coverage decision, deductible computation, and fraud indicator back to validated evidence records and verbatim policy clauses.

**VeriClaim** solves these challenges by enforcing a strict architectural separation between **multimodal evidence extraction / AI-assisted analysis** and **deterministic, policy-grounded decision-making**. Specialist extractors write strictly typed facts through a single `EvidenceAdapter` boundary into a Pydantic-validated `EvidenceStore` conforming to `contracts/evidence-store.schema.json`. Downstream coverage, fraud, and routing engines never receive raw claim files, raw images, or raw documents — they operate solely on validated `EvidenceStore` entries and SHA-256-pinned verbatim contract clauses.

---

## 2. Implemented Architecture & Workflow

![VeriClaim — Implemented Multimodal & Deterministic Claim Verification Architecture (S1–S6)](assets/vericlaim-architecture.svg)

*Figure 1: Implemented VeriClaim architecture across stages S1–S6. Probabilistic/optional components (dashed amber) are strictly non-decisional and isolated behind the `EvidenceStore` provenance firewall (teal); downstream validation, independent `CoverageEngine` (S5A) and `FraudAssessment L2` (S5B) assessments, and `DecisionRouter` (S6) execute deterministically without raw-file access.*

### Deterministic vs. Probabilistic Boundaries

- **Deterministic Python Core (Mandatory & Non-Bypassable)**: Pipeline orchestration (`ClaimsPipeline`), policy lookup & clause pinning (`PolicyService`), evidence normalization (`EvidenceAdapter`), cross-modal verification tools (`EvidenceToolRegistry`), citation & schema enforcement (`EvidenceValidator`), three-valued contractual logic (`CoverageEngine`), explainable fraud rules (`FraudAssessment` L1/L2), and final routing + coherence verification (`DecisionRouter`).
- **Probabilistic / ML Components (Strictly Non-Decisional)**: Pretrained YOLO11m damage detector (`PretrainedCarDamageBackend`), optional local Tesseract OCR (`TesseractCLIOCRBackend`), and optional server-side LLM inside `GeneratorAgent`/`ReflectionAgent` (disabled by default; `llm_mode="deterministic"`).

### Four Core Safety & Traceability Guarantees

1. **Arbiter Isolation from Raw Files**: `ImageAnalysisAgent` and `PDFAnalysisAgent` emit strictly typed `ImageAnalysisOutput` and `PDFAnalysisOutput` contracts and have zero imports from `coverage`, `fraud`, `decision`, `policy`, or `orchestration` (enforced by automated coupling tests). `EvidenceAdapter` normalizes their outputs into `EvidenceStore` before any downstream analysis or decision component executes.
2. **Invented Citation Rejection**: `ReflectionAgent` pre-validates every `evidence_id` against `EvidenceStore` (rejecting and forcing `requires_human_review=True` on fabricated IDs). `EvidenceValidator` raises `AgentOutputValidationError(error_code="citation_invalid")` on any unresolved citation, and `DecisionRouter` independently verifies all evidence and clause IDs across 6 coherence checks.
3. **Strict Separation of Coverage, Fraud Risk, and Routing**:
   - `human_review`: triggered whenever required evidence is missing or unusable (`C-03`), files are corrupt/encrypted/unreadable, scanned PDFs lack OCR (`scanned_ocr_required`), visual zone is unverified (`"zone non identifiee"`), Kleene coverage logic is `UNKNOWN`, or `ReflectionAgent` rejects an analysis. Missing evidence **never** causes an automatic fraud accusation.
   - `fraud_review`: triggered only by verified material cross-source contradictions (`C-04`, e.g., estimate predating incident or major declared-vs-estimate amount discrepancy). Signals are explicitly framed as indicators requiring human investigation, never proof of guilt.
   - `automatic`: permitted only when `coverage_determinacy == "determinate"`, `fraud_risk == "low"`, and all 6 `DecisionRouter` coherence checks pass.
4. **Irrelevant (`not_applicable`) Evidence Isolation**: Evidence outside the declared incident domain (e.g., an unrelated bodywork repair estimate attached to a `mechanical_failure` claim) is tagged `relevance_status="not_applicable"` and excluded from contradiction and fraud calculations.

---

## 3. Datasets & Sources

All local workspace directories (`data/`, `models/`, `tests/`, `results/`) were audited without automatically downloading external archives:

| Dataset / Source | Local Samples | Annotation Availability | Format | Role & Evaluation Suitability |
|---|---:|---|---|---|
| `data/synthetic-dataset/` (Organizer 4-Case Synthetic Pack) | `4` claims (`CLM-SYN-001`..`004`), `4` policies, `1` contract (`auto-policy-synthetic.md`) | Scenario-level development expectations (`expected-results.json`) | JSON + Markdown | Deterministic agreement & citation integrity checks only; **not** statistically representative and **not** suitable for fraud P/R/F1 or threshold tuning |
| `data/sample-claim/` (Organizer Minimal Demo Pack) | `1` claim (`CLM-DEMO-001`), `3` SVGs, `1` `.txt` estimate (`DEV-001`) | Illustrative `expected-evidence-store.json` + known text fields | JSON, SVG, UTF-8 text | Minimal offline demo & deterministic regression fixture |
| `data/vehide/` (VehiDE Kaggle Dataset, Apache 2.0) | `0` images | `0` annotation JSONs (`README.md` only; ~2.35 GB Kaggle dataset not downloaded) | VIA JSON (external) | **Unavailable locally** — prevents computing ground-truth vision P/R/F1/mAP |
| `models/car-damage-yolo11m-ft/` (git-ignored local weights) | `1` weight file (`damage_best.pt`, `40,502,252` bytes) | None (model checkpoint only) | PyTorch `.pt` | Pretrained on CarDD (`dent`, `scratch`, `crack`, `shattered_glass`, `broken_lamp`, `flat_tire`); no evaluation split included |
| Openly licensed Wikimedia Commons smoke photos (stored outside Git) | `2` JPEGs (`File:Front bumper broken.jpg` CC BY-SA 3.0; `File:2009 Renault Clio Storia front.JPG` Public Domain) | None (scene-level damaged vs. clean only; no GT bounding boxes) | RGB JPEG (`2121×1188`, `2276×1640`) | Local YOLO11m smoke latency & qualitative false-positive inspection only |
| Controlled Synthetic Digital PDF & Scanned OCR Corpus (`scripts/evaluation/pdf_ocr_eval.py`, temp dir) | `16` docs (`4` pos + `5` neg digital; `4` pos + `3` neg scanned) | Exact known reference text & expected structured fields | Programmatic strings & expected dicts | Controlled synthetic CER/WER & field-match verification on clean 200-DPI renders; **not** representative of real-world noisy/skewed scans |

All organizer datasets contain strictly fictional data. Zero real customer records, vehicle registrations, personal addresses, signatures, or API secrets exist in the repository.

---

## 4. Models, Algorithms & Technologies

| Layer | Component / Technology | Exact Version / Artifact | Purpose & Licensing / Constraints |
|---|---|---|---|
| **Core Backend** | Python, `uv`, Pydantic v2, FastAPI, Uvicorn | Python `3.14.2`, Pydantic `2.x`, FastAPI | Strict typed schemas (`extra="forbid"`), deterministic pipeline, async `HTTP 202` REST API (9 routes) |
| **Vision (Fixtures)** | `SVGFixtureImageBackend` | Built-in deterministic XML/SVG parser | Preserves organizer `.svg` demo & 4-claim fixture compatibility |
| **Vision (Raster ML)** | `PretrainedCarDamageBackend` + Ultralytics YOLO11m | `shanexf/car-damage-yolo11m-ft`, rev `0f389e0277d4c92bdeb97f69f6c5a17a76325a02`, `damage_best.pt` (SHA-256 `c3897968...2e2d3e1`), `ultralytics==8.4.234`, `torch==2.15.0+cpu`, `conf=0.25`, `imgsz=640` | Lazy cached loading (`_MODEL_INSTANCE_CACHE`), CPU/CUDA auto-selection. Preserves `severity="unknown"`, `vehicle_zone="zone non identifiee"`, unverified-candidate warnings. **Licensing**: Ultralytics (`AGPL-3.0`) + CarDD dataset terms — **prototype/hackathon evaluation only; NOT commercially cleared** |
| **Digital PDF** | `PyPDFDocumentBackend` (`pypdf`) | `pypdf==7.3.1` (BSD-3-Clause) | Page-by-page extraction, `#page=N` provenance, pipe/aligned tables, explicit handling of empty/0-page/corrupt/encrypted/unsupported files. Never invokes OCR on native digital PDFs |
| **Scanned PDF OCR** | `TesseractCLIOCRBackend` (optional local CLI) | `tesseract v5.4.0.20240606` (`eng+fra`) + Poppler `pdftoppm 26.09.0` | Runs only when native `pypdf` text is insufficient; sets `ocr_applied=true` solely after successful OCR; returns `scanned_ocr_required` + `ocr_applied=false` when unavailable or failing |
| **Reasoning & Coverage** | `EvidenceToolRegistry`, `GeneratorAgent`, `ReflectionAgent`, `EvidenceValidator`, `CoverageEngine`, `FraudAssessment`, `DecisionRouter` | Deterministic Python (optional server-side OpenAI-compatible LLM opt-in) | Kleene 3-valued coverage logic (`TRUE`/`FALSE`/`UNKNOWN`), deductible calculation (`C-05`), L1/L2 explainable fraud signals (`C-04`), 6 coherence checks |
| **Frontend UI** | React 19, TypeScript, Vite, Tailwind CSS | Node `v24.12.0`, Vite `6.4.6` | Claims Overview (`/`), Claims Table (`/claims`), Manual Submission + `FormData` upload (`/claims/new` restricted to catalogue policies), Claim Workspace (`/claims/:runId/*`) with safe raster/PDF/TXT previews (inline SVG blocked), explicit YOLO/OCR limitation notices, Provenance Inspector |

---

## 5. Modifications Made to the Starter Project

All organizer-provided root documentation (`README.md`, `BRIEF.md`, `ARCHITECTURE.md`, `DATASETS.md`, `EVALUATION.md`, `EVALUATOR_GUIDE.md`, `RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`, `COLLABORATION.md`), `contracts/**`, `data/**`, `.env.example`, and the project brief `.docx` remain **100% unmodified** (`0` bytes changed).

Team-owned additions and extensions include:
- **`src/vericlaim/`**: Full modular backend package — `schemas/`, `ingestion/`, `policy/`, `adapters/`, `agents/` (`image_analysis/`, `pdf_analysis/`, `generator/`, `reflection/`, `evidence_analysis/`), `analysis/`, `coverage/`, `fraud/`, `decision/`, `orchestration/`, and `api/`.
- **`frontend/`**: Complete React 19 + TypeScript Claim Workspace and manual claim-submission SPA integrated with all 9 FastAPI endpoints.
- **`scripts/evaluation/`**: Reproducible offline benchmarking suite (`metrics.py`, `pipeline_eval.py`, `pdf_ocr_eval.py`, `vision_eval.py`, `run_evaluation.py`).
- **`tests/`**: 499 offline automated unit/integration tests + 6 explicit opt-in smoke/live tests (`test_local_vision_smoke.py`, `test_local_ocr_smoke.py`, `test_live_llm_integration.py`).
- **`results/` & `docs/` & `README_TEAM.md`**: Actual pipeline outputs (`example-decision.json`, `claims/CLM-SYN-001..004.json`), machine-readable metrics (`evaluation-metrics.json`), `evaluation-report.md`, `model-evaluation.md`, decision records (`docs/decisions/`), presentation walkthrough (`docs/presentation/demo-script.md`), and this final report (`docs/report/technical-report.md` & `docs/report/VeriClaim_Final_Report.pdf`).

---

## 6. Test Cases & Experimental Protocol

All reported benchmarks were executed locally in deterministic offline mode (`early_exit_mode="shadow"`, zero paid external LLM calls, no confidence threshold tuning):

1. **Automated Offline Regression Suite (`uv run pytest -q`)**: `499 passed, 6 skipped, 0 failed` (`10.74 s`), covering `EvidenceStore` validation, ingestion, policy pinning, Kleene coverage rules, Fraud L1/L2, `GeneratorAgent`/`ReflectionAgent` contracts, `EvidenceValidator` citation rejection, `ImageAnalysisAgent` (SVG + mocked YOLO), `PDFAnalysisAgent` (`pypdf` + mocked/error OCR), `DecisionRouter`, FastAPI multipart uploads & safe attachment serving, and evaluation script tests.
2. **Opt-In Local Smoke Tests**:
   - Vision smoke (`VERICLAIM_RUN_LOCAL_VISION_SMOKE=1`): `1 passed` (`9.42 s`) against local `damage_best.pt`.
   - OCR smoke (`VERICLAIM_RUN_LOCAL_OCR_SMOKE=1`): `1 passed` (`2.81 s`) against local Tesseract `eng+fra` + `pdftoppm`.
3. **Frontend Static Verification**: `npm --prefix frontend run typecheck`, `lint`, and `build` all passed (`exit 0`, production bundle built in `4.49 s`). **Transparency note**: Interactive end-to-end browser automation (Playwright / Chrome DevTools) was **not executed** in this environment because Chrome remote debugging was disabled and Playwright is not installed; backend API/multipart/attachment flows are verified via FastAPI `TestClient` tests in `tests/test_api.py`.
4. **Reproducible Multi-Component Evaluation (`scripts/evaluation/run_evaluation.py`)**:
   - 4 official synthetic claims × `10` repeats (`N=40` pipeline executions) + `4` degraded/adversarial perturbations.
   - Digital PDF / `.txt` corpus: `4` positive docs × `5` repeats (`N=20`) + `5` negative error cases.
   - Controlled synthetic scanned OCR corpus: `4` image-only PDFs (verified `0` native `pypdf` chars) × `3` repeats (`N=12`) + `3` negative/failure cases.
   - Local YOLO11m smoke benchmark: cold model load (`N=1`), first warmup call (`N=1`), warm inference on `2` openly licensed photos × `5` repeats (`N=10`), `3` error-handling checks, and `3` SVG fixtures × `10` repeats (`N=30`).

---

## 7. Results & Evaluation Metrics

### 7.1 Official 4-Case Synthetic Pack (`data/synthetic-dataset/`)

| Claim ID | Actual Coverage (Expected) | Actual Fraud Risk (Expected) | Actual Route (Expected) | Eligible / Deductible | Actual Clauses (Expected) | Valid Evidence IDs | Mean / Median Latency (`N=10`) |
|---|---|---|---|---|---|---:|---:|
| `CLM-SYN-001` | `covered` (`covered`) | `low` (`low`) | `automatic` (`automatic`) | `1550.00` / `300.00 EUR` | `C-01, C-05` (`C-01, C-05`) | `9 / 9` | `26.280` / `25.613 ms` |
| `CLM-SYN-002` | `undetermined` (`undetermined`) | `unknown` (`unknown`) | `human_review` (`human_review`) | `null` / `null` | `C-03, C-01` (`C-03`) | `4 / 4` | `22.680` / `21.370 ms` |
| `CLM-SYN-003` | `undetermined` (`undetermined`) | `high` (`high`) | `fraud_review` (`fraud_review`) | `null` / `null` | `C-01, C-04` (`C-01, C-04`) | `9 / 9` | `24.817` / `24.253 ms` |
| `CLM-SYN-004` | `undetermined` (`not_covered`) | `low` (`low`) | `human_review` (`automatic`) | `null` / `null` | `[]` (`C-02`) | `3 / 3` | `18.727` / `18.643 ms` |

**Transparent `results/example-decision.json` Schema Mapping (`RESULTS_EXPECTATIONS.md`)**:
- The evaluator-compatible `results/example-decision.json` (generated directly from `CLM-SYN-001`) intentionally **does not contain a top-level scalar `confidence` field**; instead it reports deterministic `coverage_determinacy: "determinate"` and `coherence_passed: true` so no uncalibrated scalar probability is fabricated.
- `fraud_score` is explicitly **`null`** in deterministic rule-band mode (`fraud_risk: "low"`, `fraud_signals: []`); VeriClaim does not synthesize an arbitrary floating-point fraud score when deterministic rule bands govern the decision.

### 7.2 Citation & Structural Integrity (Exact Numerators & Denominators)

| Integrity Metric | Count | Rate |
|---|---:|---:|
| Valid evidence citations in `final_decision` | **`25 / 25`** (`0` invalid) | `100.0%` |
| Valid contract clause citations in `final_decision` | **`6 / 6`** (`0` invalid) | `100.0%` |
| Schema / `EvidenceValidator` failures | **`0 / 4`** | `0.0%` |
| `DecisionRouter` coherence failures | **`0 / 4`** (`24 / 24` individual checks passed) | `0.0%` |
| `not_applicable` evidence isolation (`CLM-SYN-004` bodywork estimate) | **`4 / 4`** claims (`0` contradictions, `0` fraud signals from `4` `not_applicable` evidences) | `100.0%` |

### 7.3 Multimodal Extraction Benchmarks (Strictly Separated by Evaluation Tier)

| Evaluation Tier & Component | Measured Result | Scope / Caveats |
|---|---|---|
| **Controlled Synthetic — Digital PDF & `.txt` (`pypdf==7.3.1`, OCR off)** | Field exact match **`19 / 19`** (`100.0%`); `document_type` `4/4`; `page_references` `4/4`; `missing_fields` `4/4`; pipe table `1/1`; error cases (corrupt/empty/0-page/encrypted/`.docx`) **`5 / 5`**; `0` failures | `vehicle_registration` is **Not applicable** (omitted by design per privacy policy) |
| **Controlled Synthetic — Scanned PDF OCR (`tesseract 5.4` + `pdftoppm`, `eng+fra`)** | **CER `0.000000`** (`0 / 604` chars); **WER `0.000000`** (`0 / 82` words); post-OCR fields **`18 / 18`** (`100.0%`); `document_type` `4/4`; `page_references` `4/4`; `missing_fields` `4/4`; failure/negative cases **`3 / 3`** | **Clean 200-DPI Pillow renders only** (all verified `0` native `pypdf` chars). Real-world noisy/skewed scan OCR CER/WER is **Not evaluated** |
| **Smoke Observation — Local YOLO11m (`cpu`, `conf=0.25`)** | Loaded & executed locally on `2` photos; `7` boxes on damaged car, `2` reflection FPs on clean car; `2 / 3` error checks passed (post-import `pi_heif` edge case discovered) | **Vision Precision, Recall, F1, mAP@0.50, mAP@0.50:0.95, confusion matrix: Not evaluated — no independent ground-truth annotations** (`data/vehide/` absent) |

---

## 8. Examples of Correct Predictions, Discrepancies, Errors & False Positives

1. **Correct Automatic Approval (`CLM-SYN-001`)**: Active `collision_damage` policy (`POL-SYN-AUTO-001`), consistent incident date (`2026-11-17`) and estimate date (`2026-11-18`), matching declared/estimate amount (`1850 EUR`), corroborated left-side damage, deductible `300 EUR` (`C-05`) -> `covered`, `eligible_amount_eur=1550.0`, `fraud_risk="low"`, `final_route="automatic"`, citing `C-01`, `C-05`, and 9 verified `ev-*` IDs.
2. **Correct Missing-Evidence Abstention (`CLM-SYN-002`)**: No repair estimate attached -> `undetermined`, `fraud_risk="unknown"`, `final_route="human_review"`, citing `["C-03", "C-01"]` (organizer expectation lists `["C-03"]`; VeriClaim additionally cites valid triggered clause `C-01` whose consistency predicate stayed `UNKNOWN`). Zero false fraud signals.
3. **Correct Fraud-Review Escalation (`CLM-SYN-003`)**: Estimate dated `2026-11-18` predates declared incident `2026-11-25` (`l2-c04-date-contradiction`), and declared `9800 EUR` diverges by `430%` from estimate `1850 EUR` (`l2-c04-amount-contradiction`) -> `undetermined`, `fraud_risk="high"`, `final_route="fraud_review"`, citing `C-01`, `C-04` without declaring guilt.
4. **Documented Contractual Discrepancy (`CLM-SYN-004`)**: Organizer `expected-results.json` expects `not_covered` / `automatic` / `["C-02"]`. However, `POL-SYN-AUTO-004` declares **only** `third_party_liability` (not `collision_damage`), while Clause `C-02` in `auto-policy-synthetic.md` is explicitly scoped to `collision_damage` and no `third_party_liability` clause exists in the contract. VeriClaim refuses to fabricate an undocumented rule, returning `coverage_decision="undetermined"`, `fraud_risk="low"`, `final_route="human_review"`, `all_clause_ids=[]`. Meanwhile, the 4 unrelated bodywork repair-estimate evidences are cleanly isolated as `not_applicable` (`0` fraud signals).
5. **Observed YOLO11m False Positives**:
   - On `clean_renault_clio.jpg` (Public Domain, undamaged car), YOLO11m emitted **2 high-confidence false positives**: `shattered_glass` (`0.9354`) on windshield sky/tree reflections and `scratch` (`0.5641`) on hood leaf reflections.
   - On `damaged_front_bumper.jpg` (CC BY-SA 3.0), two wheel-area `flat_tire` boxes (`0.9602`, `0.8679`) appeared alongside genuine bumper/bodywork damage (`scratch`, `dent`, `shattered_glass`).
   - **Architectural Protection Confirmed**: In our controlled perturbation test (`CLM-PERTURB-FALSE-POSITIVE-IMG`), injecting a `0.94` `shattered_glass` detection with `vehicle_zone="zone non identifiee"` and `severity="unknown"` caused `ReflectionAgent` to issue `corrected` and `DecisionRouter` to route safely to `human_review` with `0` fraud signals.
6. **Genuine Runtime Edge Case Discovered During Evaluation**: When a corrupt JPEG is passed to `PretrainedCarDamageBackend.analyze()` *after* `ultralytics` has already been imported in-process, `ultralytics.utils.patches.image_open` monkey-patches `PIL.Image.open` and raises `ModuleNotFoundError: No module named 'pi_heif'` instead of `PIL.UnidentifiedImageError`. Reported honestly rather than masked; requires a targeted 1-line exception catch in `_inspect_raster_image()` post-submission.

---

## 9. Fraud-Detection Performance, Decision Accuracy & Human-Review Rate

### Fraud-Detection Performance
- **Official 4-Case Synthetic Band Agreement**: **`4 / 4` (`100.0%`)** (`low`, `unknown`, `high`, `low`).
- **False Fraud Accusation Rate on Degraded & False-Positive Perturbations**: **`0 / 4`** (`0` fraud signals across corrupt PDF, scanned PDF without OCR, missing attachments, and high-confidence clean-car YOLO false positive).
- **Statistical Fraud Benchmark (`Precision`, `Recall`, `F1`, Confusion Matrix)**: **Not evaluated** — the 4 organizer synthetic cases are scenario examples for development, not a statistically valid labeled fraud benchmark.

### Decision Accuracy & Routing Separation (`human_review` vs. `fraud_review`)
- **Official 4-Case Outcome Agreement**: Coverage `3 / 4` (`75.0%`), Fraud Risk `4 / 4` (`100.0%`), Final Route `3 / 4` (`75.0%`), Required Clauses Present `3 / 4` (`75.0%`), Exact Clause Set `2 / 4` (`50.0%`).
- **Synthetic Pack Routing Breakdown (`4` claims)**: `1 / 4` `automatic` (`CLM-SYN-001`), `2 / 4` `human_review` (`CLM-SYN-002` missing evidence, `CLM-SYN-004` contractual scope gap), `1 / 4` `fraud_review` (`CLM-SYN-003` material contradictions).
- **Degraded & Adversarial Perturbations (`4` scenarios)**: **`4 / 4` (`100.0%`)** abstained to `human_review` with `coherence_passed=true` and `0` escalations to `fraud_review` or `automatic`.

---

## 10. Processing Time, Estimated Cost & System Limitations

### 10.1 Measured Local Latency & Memory (Windows 11 CPU, Offline Deterministic)

| Component | `N` | Mean (ms) | Median (ms) | Min (ms) | Max (ms) | Memory / Notes |
|---|---:|---:|---:|---:|---:|---|
| Deterministic `ClaimsPipeline` (`4` synthetic claims × `10`) | `40` | `23.126` | `23.805` | `17.691` | `31.445` | Emp. p95 `28.170 ms` (`N=40`); RSS `+2.05 MB` (`53.33 -> 55.38 MB`); `tracemalloc` peak `840.97 KB` |
| SVG Fixture Analyzer (`3` SVGs × `10`) | `30` | `0.497` | `0.488` | `0.444` | `0.597` | Emp. p95 `0.583 ms` (`N=30`) |
| Digital PDF / `.txt` (`pypdf`, `4` docs × `5`) | `20` | `1.410` | `1.276` | `0.372` | `3.160` | Emp. p95 `2.706 ms` (`N=20`); zero OCR calls |
| Local Scanned OCR (`tesseract 5.4` + `pdftoppm`, `4` docs × `3`) | `12` | `974.025` | `868.158` | `646.569` | `1492.269` | p95 omitted (`N=12 < 20`); 1-page ~`0.74–0.83 s`, 2-page ~`1.48–1.84 s` |
| Local YOLO11m Cold Model Load (`torch 2.15+cpu`) | `1` | `261.501` | — | — | — | One-time load; RSS `+101.47 MB` (`246.04 -> 347.51 MB`) |
| Local YOLO11m First Inference (Warmup, `imgsz=640`) | `1` | `3574.177` | — | — | — | Post-inference RSS `654.73 MB` |
| Local YOLO11m Warm Inference (`2` photos × `5`) | `10` | `356.956` | `323.458` | `219.029` | `613.641` | Cached model reused; p95 omitted (`N=10 < 20`) |

### 10.2 Estimated Cost
- **Default Deterministic + Local Multimodal Mode**: **`$0.00` variable API cost** (all orchestration, `pypdf`, Tesseract CLI, and YOLO11m execute locally on CPU/GPU).
- **Optional Live External LLM Mode**: **Not evaluated** — disabled by default (`llm_mode="deterministic"`), zero paid calls executed in this evaluation; actual cost depends on operator-configured provider pricing and token count.

### 10.3 System Limitations
1. **Unmeasured Real-World ML Metrics**: Vision mAP/P/R/F1, statistical fraud P/R/F1/confusion matrix, real-world noisy OCR CER/WER, and live LLM cost at scale are **Not evaluated**.
2. **Vision Domain & Calibration Gaps**: YOLO11m confidence is uncalibrated, susceptible to specular reflections on clean vehicles, and cannot localize vehicle panels (`vehicle_zone` remains `"zone non identifiee"` and `severity` remains `"unknown"`).
3. **Licensing Restrictions**: `ultralytics` (`AGPL-3.0`) and `shanexf/car-damage-yolo11m-ft` (CarDD license) are isolated under the optional `vision` extra and are **not cleared for unrestricted commercial production**.
4. **Ephemeral In-Memory Persistence**: API run history and uploaded attachment sandboxes are stored in FastAPI process memory (`in_memory_ephemeral`) and are **cleared whenever the API server restarts**.
5. **No Live Browser E2E Execution**: Automated Playwright/Chrome UI execution was not run in this environment; frontend static checks (`typecheck`, `lint`, `build`) and backend `TestClient` API tests passed.
6. **Post-Import `pi_heif` Corrupt-JPEG Edge Case**: Documented in Section 8 item 6.

---

## 11. Challenges & Possible Future Improvements

1. **Harden Corrupt-Image Handling Post-Ultralytics Import**: Catch `ModuleNotFoundError` / `Exception` inside `_inspect_raster_image()` in `src/vericlaim/agents/image_analysis/pretrained_backend.py` so corrupt JPEGs always return `status="failed"` even after Ultralytics patches `PIL.Image.open`.
2. **Independent Ground-Truth Benchmarking**: Download VehiDE (`0Val_via_annos.json`, Apache 2.0) and an independent labeled fraud & scanned-document benchmark to compute real vision mAP@0.50/0.50:0.95, calibrated confidence curves, fraud P/R/F1, and noisy-scan OCR CER/WER.
3. **Commercially Cleared Vision & Panel Localization**: Replace the AGPL-3.0/CarDD YOLO11m prototype checkpoint with an Apache-2.0/MIT detector (e.g., RT-DETR / RF-DETR trained on commercially cleared data) paired with a dedicated vehicle-part segmentation model so panel localization can be verified reliably.
4. **Production Persistence, Auth & Adjuster Workflow**: Replace the ephemeral in-memory run store with PostgreSQL + encrypted object storage, add authentication/RBAC, expose persisted human-adjuster override/approval actions with audit trails, and run automated Playwright E2E tests in CI.
5. **Contract Coverage Expansion**: Expand the policy clause catalogue beyond `C-01`..`C-05` to include explicit `third_party_liability`, `theft`, and `glass` contractual wording so `CoverageEngine` can evaluate those declared coverages determinately.
