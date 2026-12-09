# VeriClaim evaluation

Generated 2026-12-09T19:38:51+00:00 · hidden split seed 2026 · perturbation seed 2026 · protocol: docs/eval-protocol.md

The dev set (4 synthetic cases + sample claim) was used to build the rules. The hidden split was generated once from scenario templates and never used for tuning. Labels come from templates based on the same contract the rules implement (circularity risk, see the protocol).

## Decisions and routing

| Metric | dev | hidden |
|---|---|---|
| Claims | 5 | 70 |
| Decision accuracy | 100.0% | 95.7% |
| Route accuracy | 100.0% | 95.7% |
| Fraud-risk label accuracy | 100.0% | 95.7% |
| All fields match | 100.0% | 95.7% |
| Human-review rate (predicted) | 60.0% | 44.3% |
| Human-review rate (expected) | 60.0% | 40.0% |
| Eligible amount exact match | 100.0% | 88.0% |
| Invalid-citation rate (must be 0) | 0.0% | 0.0% |
| Required-citation recall | 100.0% | 94.4% |
| Cited evidence that exists | 100.0% | 100.0% |

### Routes on the hidden split

| Expected \ predicted | automatic | human_review | fraud_review | Recall |
|---|---|---|---|---|
| automatic | 39 | 3 | 0 | 92.9% |
| human_review | 0 | 16 | 0 | 100.0% |
| fraud_review | 0 | 0 | 12 | 100.0% |
| Precision | 100.0% | 84.2% | 100.0% |  |

![Route confusion](figures/route_confusion_hidden.png)

## Fraud review (positive = route `fraud_review`)

| Set | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|
| dev | 100.0% | 100.0% | 100.0% | 1 | 0 | 0 | 4 |
| hidden | 100.0% | 100.0% | 100.0% | 12 | 0 | 0 | 58 |

![Fraud score histogram](figures/fraud_score_histogram.png)

No false positives or false negatives.

## Extraction (repair estimate vs ground truth)

| Layout | Documents | Amount | Date | Zone |
|---|---|---|---|---|
| en | 11 | 100.0% | 100.0% | 100.0% |
| fr | 31 | 100.0% | 100.0% | 100.0% |
| fr_alt | 22 | 100.0% | 100.0% | 100.0% |
| unusual | 3 | 0.0% | 0.0% | 0.0% |
| **all** | 67 | 95.5% | 95.5% | 95.5% |

## Perturbations (explains its failure and keeps a usable state)

| Perturbation | Cases | Pass | Usable | Explained |
|---|---|---|---|---|
| drop_attachment | 13 | 13 | 13 | 13 |
| shift_date_plus_200 | 14 | 14 | 14 | 14 |
| shift_date_minus_200 | 14 | 14 | 14 | 14 |
| truncate_estimate | 11 | 11 | 11 | 11 |
| corrupt_estimate | 11 | 11 | 11 | 11 |
| image_random_bytes | 11 | 11 | 11 | 11 |
| inflate_amount_x3 | 14 | 14 | 14 | 14 |
| remove_policy_reference | 14 | 14 | 14 | 14 |
| malformed_json | 14 | 14 | 14 | 14 |
| **all** | 116 | 100.0% | 100.0% | 100.0% |

## Operations (dev + hidden, CPU only)

| Metric | Value |
|---|---|
| Latency per claim, mean / p95 | 5.48 / 7.06 ms |
| CPU time per claim (total CPU / claims) | 6.04 ms (0.453 s for 75 claims) |
| API cost per claim | 0 EUR (local only) |
| Schema errors | 0 |
| Citation regenerations / forced reviews | 0 / 0 |
| Image analysis methods | {"svg_text_metadata": 62} |
| Claims using the SVG fallback | 62 |
| Vision model used | False |

| Agent | Failure rate (dev + hidden) | Failure rate (perturbations) |
|---|---|---|
| document | 4.0% | 21.6% |
| form | 0.0% | 0.0% |
| image | 0.0% | 10.8% |
| policy | 0.0% | 13.7% |

| Step | Mean ms | p95 ms |
|---|---|---|
| outputs | 1.507 | 2.05 |
| intake | 1.295 | 2.22 |
| evidence_store | 0.73 | 0.92 |
| store_validation | 0.569 | 0.74 |
| agent:image | 0.334 | 0.68 |
| agent:document | 0.215 | 0.34 |
| agent:form | 0.132 | 0.19 |
| arbiter | 0.055 | 0.08 |
| consistency | 0.044 | 0.06 |
| fraud | 0.033 | 0.04 |
| agent:policy | 0.021 | 0.02 |
| validator | 0.017 | 0.02 |
| contract | 0.0 | 0.0 |

![Latency per step](figures/latency_per_step.png)

## Vision (YOLO11s on the VehiDE test split)

Not available yet (results/vision/test_metrics.json is written by training/eval_yolo.py).

## Mismatches

| Set | Claim | Scenario | Failed | Expected | Got | Rule |
|---|---|---|---|---|---|---|
| hidden | HID-007 | covered_unusual_estimate_layout | decision, route, fraud_risk, citations | covered/automatic/low | undetermined/human_review/unknown | R1_blocking_error |
| hidden | HID-012 | covered_unusual_estimate_layout | decision, route, fraud_risk, citations | covered/automatic/low | undetermined/human_review/unknown | R1_blocking_error |
| hidden | HID-027 | covered_unusual_estimate_layout | decision, route, fraud_risk, citations | covered/automatic/low | undetermined/human_review/unknown | R1_blocking_error |

## Limits

- Hidden labels come from templates written against the same contract the rules implement, so high accuracy shows the rules are implemented as specified, not that they generalise to real claims.
- Images in all synthetic sets are SVG illustrations read through their embedded text (SVG fallback). This is not vision; vision quality is reported separately on VehiDE photos.
- Estimates are generated in a few text layouts; real PDFs and scans (OCR) are not covered.
- Format B has no declaration date, so the late-declaration signal is only exercised on format A.
- Latency is measured on one laptop CPU with warm caches; it excludes YOLO inference.
