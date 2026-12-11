# VeriClaim

### Explainable Multimodal Insurance Claim Verification

**AXA HackShield Graduate Hackathon 2026**

**Team: CORLEONE DUO**
- **Yassir Bahraoui** — `yassir.bahraoui.87@edu.uiz.ac.ma`
- **Laghrib Salim** — `sa.laghrib@edu.umi.ac.ma`

---

## The Problem

Automobile-insurance claim verification breaks down when unstructured AI meets regulated decision-making.

- **Fragmented Evidence**: Claims arrive across forms, repair-estimate PDFs, scanned documents, photos, and policy contracts.
- **Incomplete or Contradictory Files**: Missing estimates, unreadable files, and cross-document discrepancies are routine.
- **Strict Policy Interpretation**: Coverage depends on exact declared guarantees, exclusions, and deductibles — never guesses.
- **False Fraud Accusations**: Conflating missing evidence or noisy model outputs with fraud harms policyholders and compliance.
- **Auditability Gap**: Adjusters and auditors require every conclusion to trace back to real evidence and verbatim clauses.

---

## Our Solution

> **AI extracts and assists. Deterministic logic validates and decides.**

**VeriClaim** separates probabilistic multimodal extraction from deterministic, policy-grounded claim adjudication:

- **Multimodal Extraction**: Dedicated specialist agents parse claim forms, vehicle images, digital PDFs, and scanned documents.
- **Validated Evidence Layer**: Every fact enters a strict Pydantic `EvidenceStore` with unique IDs and provenance before reasoning begins.
- **Policy-Grounded Coverage**: Deterministic three-valued logic evaluates exact contract clauses without inventing missing rules.
- **Independent Fraud Screening**: Explainable cross-source contradiction checks run separately from coverage — never proving guilt.
- **Safe Decision Routing**: Verified claims route to `automatic`; uncertainty routes to `human_review`; material contradictions route to `fraud_review`.

---

## System Architecture

Downstream coverage, fraud, and routing engines **never inspect raw files, raw images, or raw documents**.

```mermaid
flowchart LR
    Intake["Claim Intake\n(JSON / Multipart Upload)"] --> S1["BasicClaimFacts +\nPolicyService (SHA-256 Clauses) +\nFraud L1"]
    Intake --> IMG["ImageAnalysisAgent\n(SVG / Local YOLO11m)"]
    Intake --> PDF["PDFAnalysisAgent\n(pypdf / Optional Tesseract OCR)"]

    IMG --> Adapter["EvidenceAdapter"]
    PDF --> Adapter
    S1 --> Adapter

    Adapter --> Store["Validated EvidenceStore\n(Unique ^ev-... IDs)"]
    Store --> Analysis["EvidenceToolRegistry +\nGeneratorAgent +\nReflectionAgent +\nEvidenceValidator"]

    Analysis --> Cov["CoverageEngine\n(Kleene 3-Valued Logic)"]
    Analysis --> Fraud["FraudAssessment L2\n(Independent Signals)"]

    Cov --> Router["DecisionRouter\n(6 Coherence Checks)"]
    Fraud --> Router

    Router --> Out["Final Claim Outcome\nautomatic | human_review | fraud_review"]
```

- **Orchestration & Adjudication**: 100% deterministic Python (`ClaimsPipeline`, `EvidenceValidator`, `CoverageEngine`, `FraudAssessment`, `DecisionRouter`).
- **AI / ML Scope**: Strictly non-decisional extraction (`YOLO11m`, optional `Tesseract`) and optional server-side LLM reasoning (`deterministic` by default).

---

## Multimodal Evidence Analysis

Each modality is isolated behind a typed contract that enforces honest uncertainty over forced predictions.

| Modality | Implementation | Role in Pipeline | Explicit Epistemic Boundary |
|---|---|---|---|
| **Claim Form** | Pydantic `NormalizedClaim` | Declares incident date, type, description, policy ID, amount | Provenance-tagged (`claim.json#...`); never overrides missing attachments |
| **Vehicle Images** | `SVGFixtureImageBackend` & local `YOLO11m` (`shanexf/car-damage-yolo11m-ft`) | Emits candidate damage classes and bounding boxes | **Unverified candidates only** — uncalibrated scores, `vehicle_zone="zone non identifiee"`, `severity="unknown"` |
| **Digital PDFs & `.txt`** | `PyPDFDocumentBackend` (`pypdf 7.3.1`) | Page-by-page text, `#page=N` refs, repair-estimate fields & tables | Rejects empty, corrupt, and encrypted PDFs; never invokes OCR on digital text |
| **Scanned PDFs** | Optional `TesseractCLIOCRBackend` (`tesseract 5.4`, `eng+fra` + `pdftoppm`) | Extracts text only when native `pypdf` text is insufficient | Sets `ocr_applied=true` only after real OCR; otherwise returns `scanned_ocr_required` |
| **Policy Clauses** | `PolicyService` (`C-01`–`C-05`) | Supplies SHA-256-pinned verbatim contract clauses & deductibles | Never fabricates wording for coverages absent from the contract |

---

## Evidence Traceability

Every claim decision is backed by verifiable, machine-checked provenance.

- **Unique Evidence Identifiers**: All facts follow `^ev-[a-z0-9-]+$` with uniqueness enforced by `EvidenceStore`.
- **End-to-End Provenance**: Preserves `source_type`, `source_ref`, and `#page=N` document page references across the workspace and Provenance Inspector.
- **Verbatim Contract Pinning**: Every cited clause (`C-01`–`C-05`) resolves against `PolicyPackage.clauses` with SHA-256 source revision tracking.
- **Three-Layer Citation Defense**:
  1. `ReflectionAgent` rejects fabricated `evidence_id` references before downstream processing.
  2. `EvidenceValidator` blocks schema or citation errors (`citation_invalid`).
  3. `DecisionRouter` executes 6 independent coherence and provenance checks.
- **Verified Integrity (Official 4-Claim Pack)**: **`25 / 25` valid evidence citations (`0` invalid)**, **`6 / 6` valid clause citations (`0` invalid)**, **`0 / 4` validation or coherence failures**.

---

## Coverage Decision

Coverage is computed deterministically via **three-valued Kleene logic** (`TRUE`, `FALSE`, `UNKNOWN`).

- **Policy & Clause Verification**: Validates active policy window, declared coverages, exclusions, and deductibles against verbatim clauses.
- **Three Outcomes**:
  - `covered` — all required coverage predicates evaluate `TRUE` with verified evidence.
  - `not_covered` — an applicable contractual exclusion evaluates `TRUE`.
  - `undetermined` — any outcome-sensitive predicate is `UNKNOWN` → automatic escalation to `human_review`.

### Verified Example — `CLM-SYN-001` (`POL-SYN-AUTO-001`)

| Field | Actual Pipeline Output |
|---|---|
| Coverage & Route | `covered` (`determinate`) → **`automatic`** |
| Fraud Risk | `low` (`fraud_score: null` in deterministic mode; `0` signals) |
| Payout Calculation | `1850.00 EUR` estimate − `300.00 EUR` deductible (**`C-05`**) = **`1550.00 EUR` eligible** |
| Verified Citations | Clauses **`C-01`, `C-05`** + **`9 / 9`** valid `ev-*` evidence records |

---

## Explainable Fraud Assessment

Coverage and fraud risk are **independent dimensions** — a claim can be undetermined or uncovered with low fraud risk.

> **A fraud indicator is not proof of fraud or guilt.**

### Verified Example — `CLM-SYN-003` (`POL-SYN-AUTO-003`)

- **Contradiction 1 (`l2-c04-date-contradiction`)**: Repair estimate dated `2026-11-18` predates the declared incident date `2026-11-25`.
- **Contradiction 2 (`l2-c04-amount-contradiction`)**: Declared amount `9800 EUR` diverges by **`430%`** from the `1850 EUR` repair estimate.
- **Traceable Provenance**: Every signal links directly to its exact `ev-*` records (`9 / 9` valid) and contract Clauses **`C-04`** and **`C-01`**.
- **Safe Outcome**: `coverage_decision = "undetermined"`, `fraud_risk = "high"`, **`final_route = "fraud_review"`** — escalated to investigators with zero automatic accusation of guilt.

---

## Handling Uncertainty Safely

When evidence is missing, irrelevant, or contractually ungrounded, VeriClaim abstains to `human_review` rather than guessing.

| Scenario | Actual Pipeline Behavior | Why It Matters |
|---|---|---|
| **`CLM-SYN-002`** — Missing repair estimate | `undetermined` / `fraud_risk="unknown"` / **`human_review`** (`C-03`, `C-01`, `0` fraud signals) | Missing evidence never triggers a false fraud accusation |
| **`CLM-SYN-004`** — Mechanical failure + unrelated bodywork estimate on `POL-SYN-AUTO-004` | Bodywork estimate isolated as **`not_applicable`** (`0` contradictions, `fraud_risk="low"`); `POL-SYN-AUTO-004` declares only `third_party_liability` while Clause `C-02` applies only to `collision_damage` → **`undetermined` / `human_review`** (`[]` clauses) | Refuses to stretch `C-02` outside its scope or invent missing `third_party_liability` wording |
| **4 Degraded & False-Positive Perturbations** (corrupt PDF, scanned PDF w/o OCR, no attachments, `0.94` clean-car YOLO FP) | **`4 / 4`** abstained cleanly to **`human_review`** (`coherence_passed=true`, `0` fraud signals) | Model errors and unreadable files cannot force automatic approval or fraud escalation |

---

## Evaluation & Measured Results

All numbers come from local offline execution (`scripts/evaluation/run_evaluation.py`, `early_exit_mode="shadow"`, zero paid LLM calls).

| Evaluation Suite & Conditions | Measured Result |
|---|---|
| **Offline Backend Regression** (`uv run pytest -q`) | **`499 passed, 6 skipped, 0 failed`** (`11.75 s`) |
| **Official 4-Claim Pack** (`4` synthetic scenarios) | Coverage **`3 / 4`**, Fraud Risk **`4 / 4`**, Route **`3 / 4`** (`CLM-SYN-004` policy-scope mismatch documented) |
| **Citation & Structural Integrity** (`4` synthetic claims) | **`25 / 25`** valid evidence IDs (`0` invalid); **`6 / 6`** valid clauses (`0` invalid); **`0 / 4`** validation/coherence failures |
| **Deterministic Pipeline Latency** (`N = 40` runs: `4` claims × `10`, CPU) | Mean **`23.13 ms`**, Median `23.81 ms`, Min `17.69 ms`, Max `31.45 ms` (RSS `+2.05 MB`) |
| **Digital PDF / `.txt` Extraction** (`pypdf 7.3.1`, controlled synthetic, `4` pos + `5` neg, `N = 20`) | **`19 / 19`** fields (`100%`), **`5 / 5`** error cases handled, mean **`1.41 ms`** |
| **Scanned PDF OCR** (`tesseract 5.4` + `pdftoppm`, `eng+fra`, clean 200-DPI synthetic renders, `4` pos + `3` neg, `N = 12`) | **`18 / 18`** fields, **`CER = 0.0`** (`0/604`), **`WER = 0.0`** (`0/82`), **`3 / 3`** failure cases, mean **`974.03 ms`** |
| **Local YOLO11m Smoke** (`cpu`, `torch 2.15+cpu`, `conf = 0.25`, `2` openly licensed photos) | Cold load **`261.50 ms`** (`+101.47 MB` RSS), warmup `3574.18 ms`, warm mean **`356.96 ms`** (`N = 10`, median `323.46 ms`) |

---

## Limitations & Lessons Learned

We separate verified capabilities from unmeasured benchmarks and real runtime constraints:

- **Not Evaluated — Statistical Fraud Performance**: Fraud Precision, Recall, F1, and confusion matrix require an independent labeled corpus beyond 4 synthetic scenarios.
- **Not Evaluated — Vision Detection Accuracy**: Precision, Recall, F1, and mAP (`@0.50` / `@0.50:0.95`) are unmeasured (`data/vehide/` is not downloaded locally).
- **Not Evaluated — Real-World Scanned OCR**: Controlled 200-DPI renders do not represent noisy, skewed, or handwritten garage estimates.
- **Observed YOLO11m False Positives & Runtime Edge Case**: Undamaged Renault Clio photo triggered 2 reflection false positives (`shattered_glass 0.9354`, `scratch 0.5641`); corrupt JPEGs after in-process `ultralytics` import hit a `ModuleNotFoundError: pi_heif` monkey-patch edge case.
- **Licensing**: `ultralytics` (`AGPL-3.0`) and `shanexf/car-damage-yolo11m-ft` (CarDD license) are isolated for prototype evaluation only — **not commercially cleared**.
- **Operational Scope**: Ephemeral in-memory run storage (`in_memory_ephemeral`, cleared on restart); no automated live browser E2E run executed; live external LLM cost per claim is **Not evaluated**.

> **Architectural Containment**: Unverified model outputs stay bounded (`vehicle_zone="zone non identifiee"`, `severity="unknown"`), so `ReflectionAgent` and `DecisionRouter` escalate uncertainty to `human_review` without false approvals or accusations.

---

## Conclusion & Future Work

### Core Value Delivered
- **Explainable Decisions**: Policy-grounded Kleene logic with transparent deductible math.
- **Verifiable Evidence**: `100%` valid evidence and clause citations enforced by code.
- **Independent Analysis**: Coverage, fraud indicators, and human-review routing never conflated.
- **Safe Human Escalation**: Graceful abstention under missing, corrupt, or noisy inputs.
- **Reproducibility**: Automated offline test suite (`499` tests) and reproducible evaluation CLI.

### Concrete Next Engineering Steps
1. **Ground-Truth Benchmarking**: Evaluate vision mAP on VehiDE (`0Val_via_annos.json`) and fraud/OCR metrics on independent labeled corpora.
2. **Commercially Cleared Vision & Panel Localization**: Replace AGPL-3.0/CarDD weights with an Apache-2.0/MIT detector plus vehicle-part segmentation.
3. **Input Hardening**: Catch post-`ultralytics`-import `ModuleNotFoundError` in `_inspect_raster_image()` for corrupt JPEGs.
4. **Production Readiness**: Add durable database/object storage, RBAC, persisted adjuster overrides, expanded contract clauses (`third_party_liability`, `theft`, `glass`), and Playwright E2E tests.

> **VeriClaim turns opaque multimodal AI into auditable, policy-grounded claim verification.**
> **CORLEONE DUO** — Yassir Bahraoui & Laghrib Salim
