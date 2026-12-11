# VeriClaim — Technical Architecture & Evaluation Report

- **Challenge**: AXA HackShield Graduate Hackathon 2026 — Data & AI Challenge
- **Team**: CORLEONE DUO (Yassir Bahraoui & Salim)
- **Working Branch**: `feature/core-decision-yassir`

---

## 1. Executive Summary

VeriClaim is a traceable, multimodal automobile-insurance claim verification prototype built around a strict separation between **evidence extraction / AI-assisted analysis** and **deterministic policy-grounded decision-making**.

The prototype processes structured claim intake forms, SVG fixtures, raster vehicle photographs (`.jpg`, `.jpeg`, `.png`, `.webp` via local pretrained YOLO11m), native digital PDFs (page-by-page via `pypdf`), and scanned PDFs (via optional local Tesseract CLI + Poppler `pdftoppm`). Every extracted fact is normalized through a single boundary (`EvidenceAdapter`) into a Pydantic-validated `EvidenceStore` matching `contracts/evidence-store.schema.json`. Downstream `CoverageEngine`, `FraudAssessment`, and `DecisionRouter` operate exclusively on validated `EvidenceStore` records and verbatim contract clauses — never on raw files or unvalidated model output.

---

## 2. Architecture: Deterministic vs. Probabilistic Boundaries

```text
Claim Intake (JSON / Multipart Upload)
  │
  ├─► S1: BasicClaimFacts (declared-fact projection, provenance-tagged)
  ├─► S2A: PolicyService (PolicyCatalogue + SHA-256 pinned verbatim clauses)
  ├─► S2B: Fraud Level 1 (basic intake/timing/artifact-hash screening)
  ├─► S3: ManifestGate + Preliminary Coverage + 7 Early-Exit Guards (shadow default)
  │
  ├─► S4: Multimodal Extraction & Evidence Analysis (AgentOrchestrator)
  │     ├─► ImageAnalysisAgent (SVGFixtureImageBackend / PretrainedCarDamageBackend [YOLO11m])
  │     ├─► PDFAnalysisAgent (PyPDFDocumentBackend [pypdf] + optional TesseractCLIOCRBackend)
  │     ├─► EvidenceAdapter ──► Validated EvidenceStore (unique ^ev-[a-z0-9-]+$ IDs)
  │     ├─► EvidenceToolRegistry (deterministic Python cross-checks executed once)
  │     ├─► GeneratorAgent (deterministic or opt-in server-side LLM)
  │     ├─► ReflectionAgent (single-pass audit & bijective diff correction)
  │     └─► EvidenceValidator (schema, citation existence, bijection enforcement)
  │
  ├─► S5A: CoverageEngine (Kleene 3-valued logic: TRUE / FALSE / UNKNOWN -> covered / not_covered / undetermined)
  ├─► S5B: Fraud Level 2 (independent cross-modal signals; signals are never proof of fraud)
  └─► S6: DecisionRouter (coherence & citation checks -> automatic / human_review / fraud_review)
```

### Key Defense Guarantees (`SUBMISSION.md`)

1. **Deterministic vs. Probabilistic**:
   - *Deterministic Python*: Orchestration order, `PolicyService`, `EvidenceAdapter`, `EvidenceToolRegistry`, `EvidenceValidator`, `CoverageEngine`, `FraudAssessment` (L1 & L2), and `DecisionRouter`.
   - *Probabilistic / ML (strictly non-decisional)*: Pretrained YOLO11m object detection (`PretrainedCarDamageBackend`), optional Tesseract OCR (`TesseractCLIOCRBackend`), and optional server-side LLM inside `GeneratorAgent`/`ReflectionAgent`.
2. **Preventing the Arbiter from Seeing Raw Files**:
   - `ImageAnalysisAgent` and `PDFAnalysisAgent` emit strictly typed `ImageAnalysisOutput` and `PDFAnalysisOutput` contracts (`src/vericlaim/schemas/multimodal_contracts.py`) and have zero imports or coupling to `coverage`, `fraud`, `decision`, `policy`, or `orchestration`.
   - `EvidenceAdapter` converts these outputs into `EvidenceStore` records before `GeneratorAgent`, `ReflectionAgent`, `CoverageEngine`, `FraudAssessment`, or `DecisionRouter` ever execute.
3. **Detecting Invented Citations**:
   - `ReflectionAgent` pre-validates every `evidence_id` against `EvidenceStore` (short-circuiting to `rejected` + `requires_human_review=True` before any LLM call if an ID is fabricated).
   - As defense in depth, `EvidenceValidator` raises `AgentOutputValidationError(error_code="citation_invalid")` if any citation does not exist in `EvidenceStore`.
   - `DecisionRouter` independently runs 6 coherence checks verifying that every cited `evidence_id` resolves in `EvidenceStore` and every cited clause ID resolves in `PolicyPackage.clauses`.
4. **Mandatory Human-Review Escalation**:
   - Missing or unusable required evidence (`C-03`), corrupt/encrypted/unreadable files, scanned PDFs without active OCR (`scanned_ocr_required`), unverified visual panel location (`vehicle_zone="zone non identifiee"`), Kleene `UNKNOWN` outcome-sensitive predicates, unresolved/ambiguous policies, or `ReflectionAgent` rejections all route to `human_review` (never automatic approval and never automatic fraud accusation).
   - Material cross-source contradictions (`C-04`) route to `fraud_review` with explicit source-cited signals, never declaring the claimant guilty.

---

## 3. Multimodal Specialist Stack

### ImageAnalysisAgent (`src/vericlaim/agents/image_analysis/`)
- **Backends**: Preserves `SVGFixtureImageBackend` for synthetic `.svg` fixtures and adds `PretrainedCarDamageBackend` + `CompositeImageAnalysisBackend` for raster `.jpg`, `.jpeg`, `.png`, `.webp`.
- **Model**: `shanexf/car-damage-yolo11m-ft`, pinned to commit `0f389e0277d4c92bdeb97f69f6c5a17a76325a02`, weight file `damage_best.pt` (`40,502,252` bytes, SHA-256 `c3897968f77c7624a32a269ea6c8d92100f14d4383743f8be353de2f92e2d3e1`), stored locally under `models/` (ignored by Git).
- **Runtime & Epistemic Controls**:
  - Pre-inference Pillow validation rejects corrupt or disguised raster files cleanly (`status="failed"`).
  - Lazy weight loading with process-wide instance reuse (`_MODEL_INSTANCE_CACHE`); supports CPU and automatic CUDA selection.
  - Strictly preserves `severity="unknown"` and `vehicle_zone="zone non identifiee"`.
  - Explicitly labels detections as **unverified candidates** and scores as **uncalibrated model scores** (not probabilities of fraud or correctness).
  - Zero detections explicitly state that absence of detection is **not** proof of no damage.

### PDFAnalysisAgent (`src/vericlaim/agents/pdf_analysis/`)
- **Digital PDFs (`PyPDFDocumentBackend`)**: Uses `pypdf` (`7.3.1`, BSD-3-Clause) for page-by-page extraction with preserved `PDFPageReference` (`#page=N`), per-field `page_number` and `source_ref`, and pipe/aligned table extraction. Explicitly catches empty, corrupt, unsupported, and password-encrypted PDFs (`is_encrypted=True` -> `status="failed"`).
- **Scanned PDFs & OCR (`TesseractCLIOCRBackend`)**: Bounded local CLI adapter resolving `tesseract` (`v5.4.0.20240606`, `eng+fra`) and Poppler `pdftoppm` (`26.09.0`). Native digital PDFs never invoke OCR (`ocr_calls_made=0`). When OCR is unavailable or fails, returns `status="scanned_ocr_required"`, `is_scanned=true`, `ocr_applied=false`.

---

## 4. API & Frontend Claim Workspace

- **FastAPI Backend (`src/vericlaim/api/`)**: Thin typed adapter exposing all 9 endpoints (`/api/system/status`, `/api/dashboard/summary`, `/api/policies`, `/api/fixtures/claims`, `/api/runs`, `/api/runs/{run_id}`, `/api/runs/fixture/{claim_id}`, `/api/runs/submit`, `/api/runs/{run_id}/attachments/{attachment_id}`), asynchronous HTTP `202` execution, server-generated attachment IDs, path-traversal prevention, secret/path redaction, and safe MIME headers (`X-Content-Type-Options: nosniff`, forced download on `.svg` and `.pdf`).
- **React 19 + TypeScript + Vite Frontend (`frontend/`)**:
  - Claims Overview (`/`) & Claims Management (`/claims`) with source (`Submitted` vs. fixture), status, coverage, fraud, route, and execution-mode badges plus explicit in-memory storage notices.
  - New Claim Submission (`/claims/new`) restricted strictly to catalogue policies from `GET /api/policies`, real `FormData` multi-file upload, client-side pre-validation using `GET /api/system/status` limits, and safe deterministic defaults (`llm_mode="deterministic"`, `early_exit_mode="shadow"`, `shadow_evidence_agent=false`).
  - Claim Workspace (`/claims/:runId/*`) with **Evidence & Policy** (including safe raster/PDF/TXT attachment previews with inline SVG blocked), **AI Analysis** (with explicit YOLO/OCR limitation banners), **Decision Review** (Kleene rule trace, deductible breakdown, Fraud L1/L2, Early Exit guards, DecisionRouter coherence checks), and slide-over **Provenance Inspector**.

---

## 5. Summary of Measured Results

Full metrics, JSON references, and discrepancy details are recorded in [results/evaluation-report.md](../../results/evaluation-report.md):

- **Official 4 Synthetic Cases**: `CLM-SYN-001` (`covered`/`automatic`/`low`), `CLM-SYN-002` (`undetermined`/`human_review`/`unknown`), `CLM-SYN-003` (`undetermined`/`fraud_review`/`high` with 2 C-04 signals), and `CLM-SYN-004` (`undetermined`/`human_review`/`low` due to the documented `POL-SYN-AUTO-004` / Clause `C-02` contractual scope mismatch).
- **Citation Integrity**: `0%` invalid evidence citations and `0%` invalid clause citations across all runs.
- **Perturbation Safety**: Corrupt PDF, scanned PDF without OCR, missing attachments, and high-confidence clean-car YOLO false positives all route cleanly to `human_review` with `0` false fraud signals.
- **Automated Verification**: `494 passed, 6 skipped` (backend offline suite), `1 passed` (live local OCR smoke), `1 passed` (live local YOLO11m smoke), and passing frontend `typecheck`, `lint`, and production `build`.

---

## 6. Cost, Latency, Risks, and Licensing Limitations

1. **Latency**:
   - Deterministic offline pipeline: `9.84–26.05 ms` per synthetic claim.
   - Local YOLO11m on CPU (`torch==2.15.0+cpu`): `4.17 s` one-time cold load, `~286 ms` warm per raster image (CUDA automatically activates if a CUDA PyTorch wheel is installed).
   - Local Tesseract OCR (`200 DPI`): `~2.8 s` for a 1-page bilingual scanned PDF.
2. **Cost**: `$0` in default deterministic + local multimodal mode; external token costs apply only if a server operator explicitly configures live LLM credentials in `.env` and opts into `llm_mode="live"`.
3. **Observed Model False Positives & Unmeasured Accuracy**:
   - Local evaluation on a clean Public Domain Renault Clio photo produced 2 high-confidence false positives (`shattered_glass` 0.9354, `scratch` 0.5641) on bright windshield/hood tree reflections.
   - Real-world vision mAP, OCR CER/WER, and fraud precision/recall/F1 remain **not evaluated** on an independent labeled benchmark.
4. **Licensing**:
   - `ultralytics` (`AGPL-3.0`) and `shanexf/car-damage-yolo11m-ft` (CarDD dataset terms) are **not commercially cleared** and are isolated under the optional `vision` extra for hackathon/prototype evaluation only. Model weights are excluded from Git.
5. **Operational Scope**:
   - Run history and uploaded sandboxes are ephemeral (`in_memory_ephemeral`); production deployment would require durable storage, authentication/RBAC, calibrated/commercially licensed vision + panel-localization models, and an independent labeled evaluation suite.
