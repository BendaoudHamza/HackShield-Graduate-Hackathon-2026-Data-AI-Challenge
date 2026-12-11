# VeriClaim — Evaluation Report

- **Team**: CORLEONE DUO (Yassir Bahraoui & Salim)
- **Branch**: `feature/core-decision-yassir`
- **Pipeline Mode Measured**: `ClaimsPipeline(early_exit_mode="shadow")` (deterministic offline S0–S6 full execution)
- **Date**: 2026-12-11

> **Evaluation Honesty Policy**: Every number below comes from direct execution of the VeriClaim codebase on this workstation. Metrics that require an independent labeled dataset (such as real-world fraud precision/recall/F1 or YOLO mAP on VeriClaim claims) are explicitly marked **Not evaluated** rather than estimated or inferred from the 4-case synthetic pack.

---

## 1. Official Four-Case Synthetic Pack (`data/synthetic-dataset/`)

Each case was executed via `ClaimsPipeline(early_exit_mode="shadow").run_from_synthetic_claim(...)`. Raw JSON outputs are stored in:

- `results/example-decision.json` (`CLM-SYN-001` evaluator-compatible decision summary)
- `results/claims/CLM-SYN-001.json`
- `results/claims/CLM-SYN-002.json`
- `results/claims/CLM-SYN-003.json`
- `results/claims/CLM-SYN-004.json`

### Actual Outcomes vs. Organizer Expectations (`expected-results.json`)

| Claim ID | Actual Coverage (Expected) | Actual Fraud Risk (Expected) | Actual Route (Expected) | Eligible / Deductible | Actual Clauses (Expected) | Fraud Signals | Latency (ms) | Match |
|---|---|---|---|---|---|---|---:|---|
| `CLM-SYN-001` | `covered` (`covered`) | `low` (`low`) | `automatic` (`automatic`) | `1550.00 EUR` / `300.00 EUR` | `C-01`, `C-05` (`C-01`, `C-05`) | None (`0`) | `26.05` | **Full match** |
| `CLM-SYN-002` | `undetermined` (`undetermined`) | `unknown` (`unknown`) | `human_review` (`human_review`) | `null` / `null` | `C-03`, `C-01` (`C-03`) | None (`0`) | `11.16` | **Full match** |
| `CLM-SYN-003` | `undetermined` (`undetermined`) | `high` (`high`) | `fraud_review` (`fraud_review`) | `null` / `null` | `C-01`, `C-04` (`C-01`, `C-04`) | `l2-c04-date-contradiction`, `l2-c04-amount-contradiction` | `16.63` | **Full match** |
| `CLM-SYN-004` | `undetermined` (`not_covered`) | `low` (`low`) | `human_review` (`automatic`) | `null` / `null` | `[]` (`C-02`) | None (`0`) | `9.84` | **Contractual discrepancy (documented below)** |

### Evidence IDs & Integrity Audit (4/4 Cases)

| Claim ID | Evidence IDs Cited in `final_decision` | Invalid Evidence Citations | Invalid Clause Citations | `validation_passed` | `reflection_decision` | `coherence_passed` |
|---|---|---:|---:|---|---|---|
| `CLM-SYN-001` | 9 IDs (`ev-form-incident-date`, `ev-policy-coverage`, `ev-form-incident-description`, `ev-pdf-estimate-reference`, `ev-pdf-estimate-zone`, `ev-pdf-estimate-amount`, `ev-image-damage-left-side`, `ev-pdf-estimate-date`, `ev-form-declared-amount`) | `0` | `0` | `true` | `approved` | `true` |
| `CLM-SYN-002` | 4 IDs (`ev-form-incident-date`, `ev-policy-coverage`, `ev-form-incident-description`, `ev-image-damage-front-bumper`) | `0` | `0` | `true` | `approved` | `true` |
| `CLM-SYN-003` | 9 IDs (same 9 form/policy/pdf/image IDs as `CLM-SYN-001`) | `0` | `0` | `true` | `approved` | `true` |
| `CLM-SYN-004` | 3 IDs (`ev-form-incident-date`, `ev-policy-coverage`, `ev-form-incident-description`) | `0` | `0` | `true` | `approved` | `true` |

---

## 2. Explicit Discrepancy Analysis — `CLM-SYN-004` Contract Mismatch

### Observed Discrepancy
- **Organizer expectation (`expected-results.json`)**: `coverage_decision="not_covered"`, `route="automatic"`, `fraud_risk="low"`, `required_citations=["C-02"]`.
- **Actual VeriClaim output**: `coverage_decision="undetermined"`, `route="human_review"`, `fraud_risk="low"`, `all_clause_ids=[]`.

### Root Cause in the Organizer-Provided Contract & Policy Schedule
1. In `data/synthetic-dataset/policies.json`, policy `POL-SYN-AUTO-004` declares **only** `coverage: ["third_party_liability"]` (it does **not** declare `collision_damage`).
2. In `data/synthetic-dataset/contracts/auto-policy-synthetic.md`, **Clause C-02** reads verbatim:
   > *"Mechanical failure without an insured collision is excluded from `collision_damage` coverage."*
3. `auto-policy-synthetic.md` contains **no contractual clause** defining `third_party_liability` coverage or exclusions.
4. Under VeriClaim's Kleene three-valued policy-grounded `CoverageEngine`, the engine refuses to stretch Clause C-02 outside its stated `collision_damage` scope or fabricate an undocumented `third_party_liability` rule. It therefore records:
   - `reason_codes`: `["coverage_undetermined", "c02_scope_limited_to_collision_damage", "unsupported_declared_coverage_rule", "collision_damage_not_declared"]`
   - `coverage_decision="undetermined"` and `final_route="human_review"`.
5. **Fraud dimension matches (`fraud_risk="low"`)**: The unrelated bodywork estimate (`repair-estimate.txt`) attached to `CLM-SYN-004` is classified `relevance_status="not_applicable"` for a declared `mechanical_failure` (see `docs/decisions/001-dataset-anomalies-and-schema-normalization.md`), so it does not raise false contradiction signals.

We intentionally preserved the organizer fixtures unchanged and did not hardcode `CLM-SYN-004` to force a `4/4` match at the expense of contractual soundness.

### Minor Observation on `CLM-SYN-002` Citations
- `expected-results.json` requires `["C-03"]`; VeriClaim cites `["C-03", "C-01"]` because `C-01` is the triggered collision coverage part whose consistency predicate remained `UNKNOWN` under `C-03` evidence insufficiency. All cited clauses exist verbatim in `auto-policy-synthetic.md`.

---

## 3. Degraded & Perturbation Cases (Deterministic Pipeline)

Executed against `ClaimsPipeline` with `POL-SYN-AUTO-001` (`collision_damage` active):

| Perturbation Case | Specialist Output Status | Reflection Decision | Coverage | Fraud Risk | Fraud Signals | Final Route |
|---|---|---|---|---|---:|---|
| Corrupt PDF (`NOT_A_VALID_PDF`) | `pdf_status="failed"` | `approved` | `undetermined` | `unknown` | `0` | `human_review` |
| Scanned PDF without OCR | `pdf_status="scanned_ocr_required"` (`ocr_applied=false`) | `approved` | `undetermined` | `unknown` | `0` | `human_review` |
| Missing all attachments | No PDF/image evidences | `approved` | `undetermined` | `unknown` | `0` | `human_review` |
| High-confidence raster false positive (`0.94` `shattered_glass`, `zone non identifiee`, `severity="unknown"`) | `image_status="analyzed"` | `corrected` | `undetermined` | `unknown` | `0` | `human_review` |

All four degraded/adversarial perturbations safely abstained (`undetermined` -> `human_review`) with **0** false fraud accusations and **0** unsupported automatic decisions.

---

## 4. Multimodal Local Execution Measurements

### A. Pretrained Vision Model (`shanexf/car-damage-yolo11m-ft`, `damage_best.pt`, `cpu`, `conf=0.25`)
Executed locally on two openly licensed Wikimedia Commons photographs stored outside Git:
- **Cold model load (`cpu`, `torch==2.15.0+cpu`)**: `4169.13 ms` (loaded once and reused across images).
- **Damaged car** (`File:Front bumper broken.jpg`, CC BY-SA 3.0, `2121 × 1188`): `4454.28 ms` (cold warmup) -> 7 candidate boxes (`flat_tire` 0.9602, `scratch` 0.8871, `flat_tire` 0.8679, `scratch` 0.4363, `dent` 0.4149, `shattered_glass` 0.2970, `shattered_glass` 0.2739). Informal review noted likely wheel `flat_tire` false positives alongside real damage.
- **Clean car** (`File:2009 Renault Clio Storia front.JPG`, Public Domain, `2276 × 1640`): `286.28 ms` (warm) -> **2 false-positive candidate boxes** (`shattered_glass` 0.9354 on sky/tree windshield reflections; `scratch` 0.5641 on hood leaf reflections).
- **Safety confirmation**: Because detections preserve `vehicle_zone="zone non identifiee"` and `severity="unknown"`, `ReflectionAgent` flags visual-zone uncertainty and `DecisionRouter` routes to `human_review` with 0 fraud signals.

### B. Digital PDF (`pypdf`) & Local OCR (`tesseract v5.4.0.20240606` + Poppler `26.09.0`, `eng+fra`)
- **Native digital PDF**: Parsed page-by-page via `pypdf` without invoking OCR (`ocr_calls_made=0`, `is_scanned=false`, `ocr_applied=false`).
- **Bilingual EN/FR image-only scanned PDF** (`0` native characters): Extracted via local Tesseract + `pdftoppm` (`is_scanned=true`, `ocr_applied=true`, `status="ocr_extracted"`, 6/6 fields extracted, page references preserved).
- **Real OCR failure** (invalid language code): Returned `status="scanned_ocr_required"`, `is_scanned=true`, `ocr_applied=false` with explicit error.

---

## 5. Metrics Summary (`RESULTS_EXPECTATIONS.md` Protocol)

| Metric | Measured Value | Scope / Notes |
|---|---|---|
| Official 4-case exact match vs. `expected-results.json` | `3 / 4` (`75%`) full match; `4 / 4` (`100%`) fraud-risk match | Sole discrepancy is `CLM-SYN-004` contractual mismatch (Section 2) |
| Invalid evidence citation rate | `0%` (`0 / 25` cited evidence references across 4 cases) | Enforced by `EvidenceValidator` + `DecisionRouter` |
| Invalid contract clause citation rate | `0%` (`0 / 6` cited clauses across 4 cases) | Validated against `PolicyPackage.clauses` |
| Ambiguous / degraded cases routed to human review | `100%` (`5 / 5`: `CLM-SYN-002` + 4 perturbations) | Zero false fraud accusations |
| Deterministic pipeline latency (4 synthetic cases) | Mean `15.92 ms`, Min `9.84 ms`, Max `26.05 ms` | Offline deterministic mode (CPU) |
| Warm YOLO11m raster inference latency (`cpu`) | `286.28 ms` (after `4169.13 ms` one-time load) | Single image (`2276 × 1640`, resized to `imgsz=640`) |
| Automated offline backend test suite | `494 passed, 6 skipped, 0 failed` | `uv run pytest -q` |
| Live local OCR smoke test | `1 passed, 0 failed` (`2.81s`) | `VERICLAIM_RUN_LOCAL_OCR_SMOKE=1` |
| Live local vision smoke test | `1 passed, 0 failed` (`9.42s`) | `VERICLAIM_RUN_LOCAL_VISION_SMOKE=1` |
| Fraud Precision / Recall / F1 / Confusion Matrix | **Not evaluated** | Requires an independent labeled fraud benchmark beyond the 4 synthetic cases |
| Vision mAP / Precision / Recall on VeriClaim photos | **Not evaluated** | Requires an independent labeled automotive-damage evaluation set |
| OCR Character / Word Error Rate (CER / WER) | **Not evaluated** | Requires a labeled corpus of real/synthetic scanned repair estimates |
| Live LLM cost per claim & p95 latency at scale | **Not evaluated** | Prior milestone smoke artifacts (`results/milestone-2.*.json`) cover 4 synthetic cases only |
