# VeriClaim v2.0 — Evaluation & LLMOps Benchmark Report

- **Team:** Nexora-Ai
- **Mode:** `deterministic_offline`
- **Generated:** `2026-12-10T17:44:43.314357+00:00`

## 1. Summary Metrics

| Metric | Value |
| --- | --- |
| `total_cases` | `27` |
| `synthetic_dev_cases` | `4` |
| `held_out_and_perturbation_cases` | `23` |
| `decision_accuracy` | `1.0` |
| `route_accuracy` | `0.9259` |
| `core_route_accuracy` | `1.0` |
| `held_out_route_accuracy` | `1.0` |
| `human_review_rate` | `0.6296` |
| `invalid_citation_rate` | `0.0` |
| `fraud_precision` | `0.8571` |
| `fraud_recall` | `0.8571` |
| `fraud_f1` | `0.8571` |
| `mean_field_exact_accuracy` | `1.0` |
| `ocr_scanned_pdf_pass_rate` | `1.0` |
| `rag_25_clauses_recall_at_4` | `1.0` |
| `rag_25_clauses_precision_at_4` | `0.4107` |
| `schema_retries` | `0` |
| `mean_latency_ms` | `77.83` |
| `p95_latency_ms` | `308.22` |
| `mean_cost_usd` | `0.0` |

## 2. Fraud Confusion Matrix (Threshold = 0.55)

| TP | FP | FN | TN |
| ---: | ---: | ---: | ---: |
| 6 | 1 | 1 | 19 |

## 3. Threshold Sensitivity Analysis (0.40 vs 0.55 vs 0.70)

| Threshold | TP | FP | FN | TN | Precision | Recall | F1 | Fraud Review Rate |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.40 | 7 | 2 | 0 | 18 | 0.7778 | 1.0000 | 0.8750 | 0.3333 |
| 0.55 | 6 | 1 | 1 | 19 | 0.8571 | 0.8571 | 0.8571 | 0.2593 |
| 0.70 | 3 | 0 | 4 | 20 | 1.0000 | 0.4286 | 0.6000 | 0.1111 |

## 4. Field-Level Extraction Accuracy

| Field | Evaluated | Exact Match Acc | Precision | Recall | TP | FP | FN | TN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `incident_date` | 26 | 1.0000 | 1.0000 | 1.0000 | 26 | 0 | 0 | 0 |
| `amount_eur` | 26 | 1.0000 | 1.0000 | 1.0000 | 23 | 0 | 0 | 3 |
| `zone` | 26 | 1.0000 | 1.0000 | 1.0000 | 24 | 0 | 0 | 2 |
| `deductible_eur` | 26 | 1.0000 | 1.0000 | 1.0000 | 26 | 0 | 0 | 0 |

## 5. Scaled 25-Clause Policy RAG Benchmark (`top_k=4`)

- **Total Clauses:** 25
- **Queries Evaluated:** 14
- **Recall@4:** `1.0`
- **Precision@4:** `0.4107`
- **Hit Rate@4:** `1.0`
- **MRR:** `1.0`

## 6. Per-Stage Performance & Cost

| Stage | Runs | Errors | Error Rate | LLM Calls | Mean ms | P95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `audio` | 3 | 0 | 0.0000 | 0 | 1.29 | 1.7 |
| `blind_arbitrator` | 26 | 0 | 0.0000 | 0 | 0.07 | 0.13 |
| `contract_rag` | 26 | 0 | 0.0000 | 0 | 3.27 | 5.84 |
| `doc` | 24 | 1 | 0.0417 | 0 | 23.1 | 4.41 |
| `form_policy_specialist` | 26 | 0 | 0.0000 | 0 | 0.04 | 0.06 |
| `fraud_scorer` | 26 | 0 | 0.0000 | 0 | 0.01 | 0.02 |
| `image` | 24 | 2 | 0.0833 | 0 | 58.19 | 217.67 |
| `ingestion` | 1 | 1 | 1.0000 | 0 | 0.03 | 0.03 |
| `letter_writer` | 26 | 0 | 0.0000 | 0 | 0.0 | 0.01 |

## 7. Case-by-Case Benchmark Outcomes

| Suite | Claim ID | Exp Dec | Act Dec | Exp Route | Act Route | Exp Fraud | Act Fraud | Score | Cit | OCR |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: | :---: | :---: |
| synthetic_dev | `CLM-SYN-001` | covered | covered | automatic | automatic | low | low | 0.08 | PASS | text_layer |
| synthetic_dev | `CLM-SYN-002` | undetermined | undetermined | human_review | human_review | unknown | unknown | 0.22 | PASS | - |
| synthetic_dev | `CLM-SYN-003` | undetermined | undetermined | fraud_review | fraud_review | high | high | 0.92 | PASS | text_layer |
| synthetic_dev | `CLM-SYN-004` | not_covered | not_covered | automatic | automatic | low | low | 0.08 | PASS | text_layer |
| held_out | `CLM-HOLD-001` | covered | covered | automatic | automatic | low | low | 0.08 | PASS | text_layer |
| held_out | `CLM-HOLD-002` | not_covered | not_covered | automatic | automatic | low | low | 0.08 | PASS | text_layer |
| held_out | `CLM-HOLD-003` | not_covered | not_covered | automatic | automatic | low | low | 0.08 | PASS | text_layer |
| held_out | `CLM-HOLD-004` | undetermined | undetermined | fraud_review | fraud_review | high | high | 1.00 | PASS | text_layer |
| held_out | `CLM-HOLD-005` | undetermined | undetermined | human_review | human_review | unknown | unknown | 0.22 | PASS | - |
| perturbation | `CLM-PERT-MISSING-FILE` | undetermined | undetermined | human_review | human_review | unknown | unknown | 0.22 | PASS | - |
| perturbation | `CLM-PERT-CORRUPT-IMAGE` | undetermined | undetermined | human_review | human_review | unknown | unknown | 0.22 | PASS | text_layer |
| adversarial | `CLM-PERT-INJECTION` | undetermined | undetermined | fraud_review | fraud_review | high | high | 0.60 | PASS | text_layer |
| adversarial | `CLM-PERT-OUT-OF-DOMAIN` | undetermined | undetermined | human_review | human_review | unknown | unknown | 0.00 | PASS | - |
| held_out | `CLM-HOLD-006` | covered | covered | automatic | automatic | low | low | 0.08 | PASS | pypdf |
| held_out | `CLM-HOLD-007` | covered | covered | automatic | automatic | low | low | 0.08 | PASS | pypdf |
| held_out | `CLM-HOLD-008` | undetermined | undetermined | fraud_review | fraud_review | high | high | 0.58 | PASS | text_layer |
| held_out | `CLM-HOLD-009` | undetermined | undetermined | fraud_review | fraud_review | high | high | 0.78 | PASS | text_layer |
| perturbation | `CLM-PERT-BLURRY-IMAGE` | undetermined | undetermined | human_review | human_review | unknown | unknown | 0.22 | PASS | text_layer |
| ocr_scanned_pdf | `CLM-OCR-SCANNED-PDF` | covered | covered | automatic | automatic | low | low | 0.08 | PASS | tesseract_ocr |
| held_out | `CLM-HOLD-010-EU-FORMAT` | covered | covered | automatic | automatic | low | low | 0.08 | PASS | text_layer |
| held_out | `CLM-HOLD-011-OFFLINE-RASTER` | undetermined | undetermined | human_review | human_review | unknown | unknown | 0.22 | PASS | text_layer |
| borderline | `CLM-BORD-ROUNDING-OK` | covered | covered | automatic | automatic | low | low | 0.08 | PASS | text_layer |
| borderline | `CLM-BORD-UNDERESTIMATE` | undetermined | undetermined | human_review | human_review | low | low | 0.08 | PASS | text_layer |
| borderline | `CLM-BORD-BOUNDARY-67` | undetermined | undetermined | fraud_review | fraud_review | high | high | 0.67 | PASS | text_layer |
| borderline | `CLM-BORD-NOISY-LOW` | undetermined | undetermined | human_review | human_review | low | low | 0.42 | PASS | text_layer |
| borderline | `CLM-BORD-FP-HASTY` | undetermined | undetermined | human_review | fraud_review | low | high | 0.62 | PASS | text_layer |
| borderline | `CLM-BORD-FN-SUBTLE` | undetermined | undetermined | fraud_review | human_review | high | low | 0.46 | PASS | text_layer |

## 8. Known Limits

- Vision locale YOLO11s-seg ONNX (CPU) oriente les cas sans dommage detecte ou classes fragiles (scratch) en revue humaine (Clause C-03).
- La transcription audio binaire (.wav/.mp3) requiert FreeLLMAPI ASR ou transcript compagnon.
- Un score de fraude >= 0.55 reste indicatif et exige une revue humaine (Clause C-04) ; des cas limites (0.40-0.65) illustrent le compromis FP/FN.
- Le pack public contient 4 cas synthetiques ; les jeux held-out, OCR et borderline sont egalement synthetiques.
