# VeriClaim evaluation

Generated 2026-12-09T20:10:25+00:00 · hidden v1 seed 2026, hidden v2 seed 2027 · perturbation seed 2026 · protocol: docs/eval-protocol.md

The dev set (4 synthetic cases + sample claim) was used to build the rules. Hidden splits are generated from scenario templates; labels come from templates based on the same contract the rules implement (circularity risk, see the protocol).

## Before / after the extractor change (two-round protocol)

| Metric | v1, old extractor | v1, new extractor | v2, new extractor |
|---|---|---|---|
| Claims | 70 | 70 | 70 |
| **All fields match** | **95.7% (67/70)** | **100.0% (70/70)** | **100.0% (70/70)** |
| Decision accuracy | 95.7% | 100.0% | 100.0% |
| Route accuracy | 95.7% | 100.0% | 100.0% |
| Fraud-risk label accuracy | 95.7% | 100.0% | 100.0% |
| Eligible amount exact match | 88.0% | 100.0% | 100.0% |
| Invalid-citation rate (must be 0) | 0.0% | 0.0% | 0.0% |
| Required-citation recall | 94.4% | 100.0% | 100.0% |
| Fraud-review F1 | 100.0% | 100.0% | 100.0% |
| Estimate amount extracted exactly | 95.2% | 100.0% | 100.0% |
| Estimate date extracted exactly | 95.2% | 100.0% | 100.0% |
| Estimate zone extracted exactly | 95.2% | 95.2% | 43.8% |

- **v1, old extractor**: the original honest number, frozen in `results/eval_v1/metrics.json` (2026-12-09T19:38:51+00:00). Extraction recomputed on the v1 documents only from its miss list.
- **v1, new extractor**: *not independent*. The extractor was changed after seeing the three v1 failures, so this column is partly tuned on.
- **v2, new extractor**: **the independent number to report.** v2 (seed 2027) was generated and committed before the extractor change, and nothing was tuned on it.

## Decisions and routing

| Metric | dev | hidden v1 | hidden v2 |
|---|---|---|---|
| Role | built the rules | round 1; the extractor was changed after seeing it: NOT independent | round 2; generated before the extractor change: the independent number |
| Claims | 5 | 70 | 70 |
| Decision accuracy | 100.0% | 100.0% | 100.0% |
| Route accuracy | 100.0% | 100.0% | 100.0% |
| Fraud-risk label accuracy | 100.0% | 100.0% | 100.0% |
| All fields match | 100.0% | 100.0% | 100.0% |
| Human-review rate (predicted) | 60.0% | 40.0% | 40.0% |
| Human-review rate (expected) | 60.0% | 40.0% | 40.0% |
| Eligible amount exact match | 100.0% | 100.0% | 100.0% |
| Invalid-citation rate (must be 0) | 0.0% | 0.0% | 0.0% |
| Required-citation recall | 100.0% | 100.0% | 100.0% |
| Cited evidence that exists | 100.0% | 100.0% | 100.0% |

### Routes on hidden v2

| Expected \ predicted | automatic | human_review | fraud_review | Recall |
|---|---|---|---|---|
| automatic | 42 | 0 | 0 | 100.0% |
| human_review | 0 | 16 | 0 | 100.0% |
| fraud_review | 0 | 0 | 12 | 100.0% |
| Precision | 100.0% | 100.0% | 100.0% |  |

![Route confusion](figures/route_confusion_hidden_v2.png)

## Fraud review (positive = route `fraud_review`)

| Set | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|
| dev | 100.0% | 100.0% | 100.0% | 1 | 0 | 0 | 4 |
| hidden v1 | 100.0% | 100.0% | 100.0% | 12 | 0 | 0 | 58 |
| hidden v2 | 100.0% | 100.0% | 100.0% | 12 | 0 | 0 | 58 |

![Fraud score histogram](figures/fraud_score_histogram.png)

No false positives or false negatives.

## Extraction (repair estimate vs ground truth)

| Set | Documents | Amount | Date | Zone |
|---|---|---|---|---|
| dev | 4 | 100.0% | 100.0% | 100.0% |
| hidden v1 | 63 | 100.0% | 100.0% | 95.2% |
| hidden v2 | 64 | 100.0% | 100.0% | 43.8% |

### hidden v1 extraction per layout family

| Layout | Status | Documents | Amount | Date | Zone |
|---|---|---|---|---|---|
| en | round 1 (dev / v1) | 11 | 100.0% | 100.0% | 100.0% |
| fr | round 1 (dev / v1) | 27 | 100.0% | 100.0% | 100.0% |
| fr_alt | round 1 (dev / v1) | 22 | 100.0% | 100.0% | 100.0% |
| unusual | v1 failure, tuned on | 3 | 100.0% | 100.0% | 0.0% |

| Claim | Layout | Field | Expected | Got |
|---|---|---|---|---|
| HID-007 | unusual | zone | capot | None |
| HID-012 | unusual | zone | capot | None |
| HID-027 | unusual | zone | pare-chocs arriere | None |

### hidden v2 extraction per layout family

| Layout | Status | Documents | Amount | Date | Zone |
|---|---|---|---|---|---|
| en | round 1 (dev / v1) | 7 | 100.0% | 100.0% | 100.0% |
| en_garage | new in v2 | 12 | 100.0% | 100.0% | 0.0% |
| fr | round 1 (dev / v1) | 10 | 100.0% | 100.0% | 100.0% |
| fr_alt | round 1 (dev / v1) | 11 | 100.0% | 100.0% | 100.0% |
| fr_letter | new in v2 | 8 | 100.0% | 100.0% | 0.0% |
| table | new in v2 | 11 | 100.0% | 100.0% | 0.0% |
| unusual | v1 failure, tuned on | 5 | 100.0% | 100.0% | 0.0% |

| Claim | Layout | Field | Expected | Got |
|---|---|---|---|---|
| HV2-001 | table | zone | portiere arriere gauche | None |
| HV2-003 | fr_letter | zone | portiere avant droite | None |
| HV2-004 | fr_letter | zone | pare-chocs avant | None |
| HV2-006 | table | zone | capot | None |
| HV2-007 | fr_letter | zone | pare-chocs arriere | None |
| HV2-010 | en_garage | zone | aile avant droite et portiere avant droite | None |
| HV2-013 | en_garage | zone | pare-brise | None |
| HV2-014 | table | zone | pare-chocs avant | None |
| HV2-018 | en_garage | zone | hayon | None |
| HV2-019 | table | zone | aile avant droite | None |
| HV2-020 | unusual | zone | portiere arriere gauche | None |
| HV2-021 | fr_letter | zone | aile avant gauche et pare-chocs avant | None |
| HV2-022 | fr_letter | zone | circuit de refroidissement moteur | None |
| HV2-023 | en_garage | zone | aile avant gauche | None |
| HV2-024 | table | zone | pare-chocs avant | None |
| HV2-026 | fr_letter | zone | pare-chocs arriere | None |
| HV2-027 | unusual | zone | aile arriere droite | None |
| HV2-031 | en_garage | zone | aile arriere droite | None |
| HV2-032 | table | zone | aile avant droite | None |
| HV2-035 | fr_letter | zone | capot | None |
| HV2-036 | table | zone | pare-brise | None |
| HV2-042 | table | zone | aile arriere droite | None |
| HV2-049 | table | zone | portiere arriere gauche | None |
| HV2-050 | unusual | zone | aile arriere droite | None |
| HV2-054 | unusual | zone | moteur | None |
| HV2-056 | en_garage | zone | pare-chocs arriere | None |
| HV2-057 | en_garage | zone | capot | None |
| HV2-058 | en_garage | zone | aile avant gauche | None |
| HV2-059 | en_garage | zone | capot | None |
| HV2-061 | fr_letter | zone | portiere avant droite | None |
| HV2-064 | en_garage | zone | capot | None |
| HV2-065 | table | zone | pare-chocs arriere | None |
| HV2-066 | en_garage | zone | aile avant gauche | None |
| HV2-067 | table | zone | boite de vitesses | None |
| HV2-068 | en_garage | zone | portiere avant droite | None |
| HV2-070 | unusual | zone | capot | None |

## Perturbations (explains its failure and keeps a usable state)

Bases: 4 dev + 10 seeded claims from data/hidden-eval.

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

## Operations (dev + hidden v1 + hidden v2, CPU only)

| Metric | Value |
|---|---|
| Latency per claim, mean / p95 | 6.55 / 11.64 ms |
| CPU time per claim (total CPU / claims) | 7.0 ms (1.016 s for 145 claims) |
| API cost per claim | 0 EUR (local only) |
| Schema errors | 0 |
| Citation regenerations / forced reviews | 0 / 0 |
| Image analysis methods | {"svg_text_metadata": 121} |
| Claims using the SVG fallback | 121 |
| Vision model used | False |

| Agent | Failure rate (clean sets) | Failure rate (perturbations) |
|---|---|---|
| document | 0.0% | 21.6% |
| form | 0.0% | 0.0% |
| image | 0.0% | 10.8% |
| policy | 0.0% | 13.7% |

| Step | Mean ms | p95 ms |
|---|---|---|
| outputs | 1.743 | 3.1 |
| intake | 1.72 | 3.08 |
| evidence_store | 0.762 | 1.39 |
| store_validation | 0.642 | 0.99 |
| agent:image | 0.419 | 0.9 |
| agent:document | 0.259 | 0.6 |
| agent:form | 0.165 | 0.28 |
| arbiter | 0.067 | 0.14 |
| consistency | 0.049 | 0.07 |
| fraud | 0.036 | 0.05 |
| agent:policy | 0.028 | 0.05 |
| validator | 0.018 | 0.03 |
| contract | 0.0 | 0.0 |

![Latency per step](figures/latency_per_step.png)

## Vision (YOLO11s on the VehiDE test split)

Not available yet (results/vision/test_metrics.json is written by training/eval_yolo.py).

## Mismatches

None.

## Limits

- Hidden labels come from templates written against the same contract the rules implement, so high accuracy shows the rules are implemented as specified, not that they generalise to real claims.
- The v2 estimate layouts and the new extractor were written by the same person, so v2 is independent of the tuning but not of the author's idea of what an estimate looks like.
- Estimate zone extraction (unchanged in round 2) fails on every v2 document in the new layout families (table, en_garage, fr_letter) and on the unusual layout: it only reads a 'Zone:' / 'Damaged area:' label line. Decisions are unaffected on v2 because the zone only feeds the estimate-relevance check (body vs mechanical), and mechanical failures are excluded under C-02 anyway. A real gap remains: a body-work estimate on a non-body incident in one of these layouts would not be flagged as not applicable. Reported, not fixed (no tuning on v2).
- Images in all synthetic sets are SVG illustrations read through their embedded text (SVG fallback). This is not vision; vision quality is reported separately on VehiDE photos.
- Estimates are generated in a few text layouts; real PDFs and scans (OCR) are not covered.
- Format B has no declaration date, so the late-declaration signal is only exercised on format A.
- Latency is measured on one laptop CPU with warm caches; it excludes YOLO inference.
