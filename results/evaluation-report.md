# VeriClaim — Evaluation Report

- **Team**: CORLEONE DUO (Yassir Bahraoui `<yassir.bahraoui.87@edu.uiz.ac.ma>` & Laghrib Salim `<sa.laghrib@edu.umi.ac.ma>`)
- **Official Submission Branch**: `BRANCH_CORLEONE-DUO` (development branch: `feature/core-decision-yassir`)
- **Pipeline Mode Measured**: `ClaimsPipeline(early_exit_mode="shadow")` (deterministic offline S0–S6 full execution)
- **Date**: 2026-12-11
- **Companion Artifacts**:
  - Machine-readable evaluation bundle: [`results/evaluation-metrics.json`](./evaluation-metrics.json)
  - Detailed model, PDF/OCR & operational evaluation: [`results/model-evaluation.md`](./model-evaluation.md)
  - Reproducible evaluation tool: [`scripts/evaluation/run_evaluation.py`](../scripts/evaluation/run_evaluation.py)

> **Evaluation Honesty Policy**: Every number below comes from direct local execution of the VeriClaim codebase on this workstation via `scripts/evaluation/run_evaluation.py`. Metrics requiring an independent labeled dataset (real-world fraud precision/recall/F1, YOLO object-detection mAP/precision/recall on labeled vehicle damage photos, real-world scanned OCR CER/WER, and live LLM cost per claim) are explicitly marked **Not evaluated**.

---

## 1. Official Four-Case Synthetic Pack (`data/synthetic-dataset/`)

Each official claim was discovered programmatically from `data/synthetic-dataset/claims.json` and executed `10` repeated times (`40` runs total) via `ClaimsPipeline(early_exit_mode="shadow").run_from_synthetic_claim(...)`. Raw JSON outputs are stored in:

- [`results/example-decision.json`](./example-decision.json) (`CLM-SYN-001` evaluator-compatible decision summary)
  - **Schema mapping note (`RESULTS_EXPECTATIONS.md`)**: The evaluator-compatible example intentionally **does not contain a top-level `confidence` field** (it exposes deterministic `coverage_determinacy="determinate"` and `coherence_passed=true` instead of fabricating an uncalibrated scalar probability), and **`fraud_score` is `null` in deterministic mode** (`fraud_risk="low"`, `fraud_signals=[]`).
- [`results/claims/CLM-SYN-001.json`](./claims/CLM-SYN-001.json)
- [`results/claims/CLM-SYN-002.json`](./claims/CLM-SYN-002.json)
- [`results/claims/CLM-SYN-003.json`](./claims/CLM-SYN-003.json)
- [`results/claims/CLM-SYN-004.json`](./claims/CLM-SYN-004.json)

### Separate Dimension Agreement vs. Organizer Expectations (`expected-results.json`)

| Dimension | Agreement | Notes |
|---|---|---|
| Coverage decision | `3 / 4` (`75.0%`) | `CLM-SYN-001`, `002`, `003` match; `CLM-SYN-004` contractual mismatch documented in Section 2 |
| Fraud risk band | `4 / 4` (`100.0%`) | `low`, `unknown`, `high`, `low` all match organizer expectations |
| Final routing | `3 / 4` (`75.0%`) | `CLM-SYN-001`, `002`, `003` match; `CLM-SYN-004` routes to `human_review` instead of `automatic` |
| Required clauses present | `3 / 4` (`75.0%`) | `CLM-SYN-001` (`C-01, C-05`), `CLM-SYN-002` (`C-03` + extra `C-01`), `CLM-SYN-003` (`C-01, C-04`); `CLM-SYN-004` (`[]` vs. `C-02`) |
| Exact clause set match | `2 / 4` (`50.0%`) | Differs on `CLM-SYN-002` (adds valid triggered `C-01`) and `CLM-SYN-004` (contractual mismatch) |

### Per-Claim Actual Outcomes & Repeated Latency (`N=10` deterministic runs per claim)

| Claim ID | Actual Coverage (Expected) | Actual Fraud Risk (Expected) | Actual Route (Expected) | Eligible / Deductible | Actual Clauses (Expected) | Fraud Signals | Mean / Median Latency (ms, `N=10`) |
|---|---|---|---|---|---|---|---|
| `CLM-SYN-001` | `covered` (`covered`) | `low` (`low`) | `automatic` (`automatic`) | `1550.00 EUR` / `300.00 EUR` | `C-01`, `C-05` (`C-01`, `C-05`) | None (`0`) | `26.280` / `25.613` |
| `CLM-SYN-002` | `undetermined` (`undetermined`) | `unknown` (`unknown`) | `human_review` (`human_review`) | `null` / `null` | `C-03`, `C-01` (`C-03`) | None (`0`) | `22.680` / `21.370` |
| `CLM-SYN-003` | `undetermined` (`undetermined`) | `high` (`high`) | `fraud_review` (`fraud_review`) | `null` / `null` | `C-01`, `C-04` (`C-01`, `C-04`) | `l2-c04-date-contradiction`, `l2-c04-amount-contradiction` (`2`) | `24.817` / `24.253` |
| `CLM-SYN-004` | `undetermined` (`not_covered`) | `low` (`low`) | `human_review` (`automatic`) | `null` / `null` | `[]` (`C-02`) | None (`0`) | `18.727` / `18.643` |

### Evidence & Clause Citation Integrity Audit (Exact Numerators & Denominators)

| Claim ID | Valid / Total Evidence Citations | Invalid Evidence Citations | Valid / Total Clause Citations | Invalid Clause Citations | `validation_passed` | `coherence_passed` (Checks) | `not_applicable` Evidences Isolated |
|---|---:|---:|---:|---:|---|---|---|
| `CLM-SYN-001` | `9 / 9` | `0 / 9` | `2 / 2` | `0 / 2` | `true` (`0` failures) | `true` (`6 / 6`) | `0` `not_applicable` (`pass`) |
| `CLM-SYN-002` | `4 / 4` | `0 / 4` | `2 / 2` | `0 / 2` | `true` (`0` failures) | `true` (`6 / 6`) | `0` `not_applicable` (`pass`) |
| `CLM-SYN-003` | `9 / 9` | `0 / 9` | `2 / 2` | `0 / 2` | `true` (`0` failures) | `true` (`6 / 6`) | `0` `not_applicable` (`pass`) |
| `CLM-SYN-004` | `3 / 3` | `0 / 3` | `0 / 0` | `0 / 0` | `true` (`0` failures) | `true` (`6 / 6`) | `4 / 4` isolated (`0` contradictions / `0` fraud signals) |
| **Totals** | **`25 / 25` (`100.0%`)** | **`0 / 25` (`0.0%`)** | **`6 / 6` (`100.0%`)** | **`0 / 6` (`0.0%`)** | **`4 / 4` (`0` failures)** | **`4 / 4` (`24 / 24` checks, `0` failures)** | **`4 / 4` claims passed** |

---

## 2. Explicit Discrepancy Analysis — `CLM-SYN-004` Contract Mismatch & `CLM-SYN-002` Clause Set

### `CLM-SYN-004` Contractual Scope Mismatch
- **Organizer expectation (`expected-results.json`)**: `coverage_decision="not_covered"`, `route="automatic"`, `fraud_risk="low"`, `required_citations=["C-02"]`.
- **Actual VeriClaim output**: `coverage_decision="undetermined"`, `route="human_review"`, `fraud_risk="low"`, `all_clause_ids=[]`.
- **Root Cause in Organizer Fixtures**:
  1. In `data/synthetic-dataset/policies.json`, `POL-SYN-AUTO-004` declares **only** `coverage: ["third_party_liability"]` (not `collision_damage`).
  2. In `data/synthetic-dataset/contracts/auto-policy-synthetic.md`, **Clause C-02** is explicitly scoped to `collision_damage`: *"Mechanical failure without an insured collision is excluded from `collision_damage` coverage."*
  3. No contractual wording exists in `auto-policy-synthetic.md` for `third_party_liability`.
  4. VeriClaim's Kleene three-valued `CoverageEngine` refuses to fabricate an undocumented `third_party_liability` rule or stretch `C-02` beyond its stated scope, recording `reason_codes=["coverage_undetermined", "c02_scope_limited_to_collision_damage", "unsupported_declared_coverage_rule", "collision_damage_not_declared"]` and routing to `human_review`.
  5. **Irrelevant-evidence (`not_applicable`) isolation verified**: The 4 bodywork repair-estimate evidences (`ev-pdf-estimate-amount`, `ev-pdf-estimate-date`, `ev-pdf-estimate-reference`, `ev-pdf-estimate-zone`) are classified `not_applicable` for `mechanical_failure`, producing `0` contradiction findings and `fraud_risk="low"`.

### `CLM-SYN-002` Clause-Reference Difference (Separate from Outcome Match)
- Outcome matches on all three dimensions (`undetermined` / `unknown` / `human_review`).
- `expected-results.json` lists `required_citations=["C-03"]`; VeriClaim cites `["C-03", "C-01"]` because `C-01` is the triggered collision coverage part whose consistency predicate remained `UNKNOWN` under `C-03` evidence insufficiency. Both clauses exist verbatim in `auto-policy-synthetic.md`.

---

## 3. Degraded & False-Positive Perturbation Suite (Controlled Synthetic)

Executed via `scripts/evaluation/pipeline_eval.py` against `POL-SYN-AUTO-001` (`collision_damage` active):

| Perturbation Scenario | Specialist Status | Reflection Decision | Coverage | Fraud Risk | Fraud Signals | Final Route | Latency (ms) |
|---|---|---|---|---|---:|---|---:|
| Corrupt PDF (`NOT_A_VALID_PDF_PAYLOAD_0000`) | `pdf_status="failed"` | `approved` | `undetermined` | `unknown` | `0` | `human_review` | `9.265` |
| Scanned image-only PDF without OCR | `pdf_status="scanned_ocr_required"` (`is_scanned=true`, `ocr_applied=false`) | `approved` | `undetermined` | `unknown` | `0` | `human_review` | `86.167` |
| Missing all attachments | `no_attachments` | `approved` | `undetermined` | `unknown` | `0` | `human_review` | `5.313` |
| High-confidence raster false positive (`0.94` `shattered_glass`, `zone non identifiee`, `severity="unknown"`) | `image_status="analyzed"` | `corrected` | `undetermined` | `unknown` | `0` | `human_review` | `21.916` |

All `4 / 4` degraded/adversarial perturbations safely abstained (`undetermined` -> `human_review`) with `0` false fraud signals and `4 / 4` `coherence_passed=true`.

---

## 4. Multimodal & Operational Evaluation Summary

Full methodology, tier separation, per-document tables, and hardware details are documented in [`results/model-evaluation.md`](./model-evaluation.md) and [`results/evaluation-metrics.json`](./evaluation-metrics.json).

| Metric | Measured Value | Evaluation Tier / Notes |
|---|---|---|
| Official 4-case agreement (`coverage` / `fraud` / `route`) | `3/4` (`75%`) / `4/4` (`100%`) / `3/4` (`75%`) | Controlled synthetic scenario pack (`CLM-SYN-004` mismatch documented) |
| Valid evidence citation rate | `25 / 25` (`100.0%`; `0 / 25` invalid) | Enforced by `EvidenceValidator` + `DecisionRouter` |
| Valid contract clause citation rate | `6 / 6` (`100.0%`; `0 / 6` invalid) | Validated against `PolicyPackage.clauses` |
| Validation & coherence failure counts | `0 / 4` validation; `0 / 4` coherence (`24 / 24` checks) | Full 4-case audit |
| Deterministic pipeline latency (`N=40`, `4×10` runs) | Mean `23.126 ms`, Median `23.805 ms`, Min `17.691 ms`, Max `31.445 ms` | Offline CPU; RSS `+2.05 MB`, `tracemalloc` peak `840.97 KB` |
| Digital PDF / `.txt` field exact match (`pypdf==7.3.1`) | `19 / 19` (`100.0%`); `5 / 5` negative error cases; mean `1.410 ms` (`N=20`) | Controlled synthetic digital corpus (`vehicle_registration` N/A by design) |
| Controlled synthetic scanned OCR (`tesseract 5.4`, `eng+fra`) | CER `0.0` (`0/604`), WER `0.0` (`0/82`), fields `18 / 18` (`100.0%`), `3 / 3` failure cases, mean `974.025 ms` (`N=12`) | **Controlled clean 200-DPI renders only** — NOT real-world noisy scan accuracy |
| Local YOLO11m smoke & latency (`cpu`, `conf=0.25`) | Cold load `261.501 ms` (`+101.47 MB` RSS); first call `3574.177 ms`; warm mean `356.956 ms` (`N=10`, median `323.458 ms`) | Smoke observation (`7` boxes on damaged car; `2` reflection FPs on clean car); `2/3` error checks passed (post-import `pi_heif` edge case documented) |
| Vision Precision / Recall / F1 / mAP@0.50 / mAP@0.50:0.95 | **Not evaluated** | No independent ground-truth bbox annotations locally (`data/vehide/` not downloaded) |
| Fraud Precision / Recall / F1 / Confusion Matrix | **Not evaluated** | 4 synthetic scenario cases are not a statistical fraud benchmark |
| Real-world scanned repair-estimate OCR CER / WER | **Not evaluated** | Requires an independent corpus of real scanned garage documents |
| External LLM cost per claim & scale p95 latency | **Not evaluated** | No external paid LLM calls executed in offline evaluation |
