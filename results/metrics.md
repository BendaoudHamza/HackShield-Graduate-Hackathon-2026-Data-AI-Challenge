# VeriClaim evaluation

Generated 2026-12-10T04:20:16+00:00 · hidden v1 seed 2026, hidden v2 seed 2027 · perturbation seed 2026 · protocol: docs/eval-protocol.md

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
| Citations supporting the conclusion | 100.0% | 100.0% | 100.0% |

### Routes on hidden v2

| Expected \ predicted | automatic | human_review | fraud_review | Recall |
|---|---|---|---|---|
| automatic | 42 | 0 | 0 | 100.0% |
| human_review | 0 | 16 | 0 | 100.0% |
| fraud_review | 0 | 0 | 12 | 100.0% |
| Precision | 100.0% | 100.0% | 100.0% |  |

![Route confusion](figures/route_confusion_hidden_v2.png)

## Citations supporting the conclusion

For every rule R1-R7, `vericlaim/traceability.py` defines the evidence the conclusion depends on (e.g. R7 covered: policy period, coverage, incident date and type, estimate amount, deductible and a damaged image; R5/R6: the evidence IDs of each fraud signal and consistency issue; R2: incident type and policy coverage; R4: the evidence showing what is present, plus C-03). A decision passes when (a) every cited `ev-*` is in that supporting set and (b) all required evidence and the rule's clauses are cited. Metric only: no decision is changed by it.

| Set | Decisions | Supported | Rate |
|---|---|---|---|
| dev | 5 | 5 | 100.0% |
| hidden v1 | 70 | 70 | 100.0% |
| hidden v2 | 70 | 70 | 100.0% |
| perturbations | 116 | 116 | 100.0% |

Every decision passes both checks.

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
| Latency per claim, mean / p95 | 9.51 / 15.43 ms |
| CPU time per claim (total CPU / claims) | 9.16 ms (1.328 s for 145 claims) |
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
| intake | 3.604 | 6.48 |
| outputs | 2.592 | 4.56 |
| evidence_store | 0.806 | 1.36 |
| store_validation | 0.734 | 1.34 |
| agent:image | 0.364 | 0.69 |
| agent:document | 0.291 | 0.59 |
| agent:form | 0.17 | 0.31 |
| arbiter | 0.092 | 0.2 |
| consistency | 0.062 | 0.13 |
| fraud | 0.047 | 0.1 |
| agent:policy | 0.025 | 0.04 |
| validator | 0.02 | 0.03 |
| contract | 0.0 | 0.0 |

![Latency per step](figures/latency_per_step.png)

## Vision (YOLO11s fine-tuned on VehiDE, test split)

### Box level (strict benchmark)

| Split | imgsz | mAP50 | mAP50-95 | Precision | Recall |
|---|---|---|---|---|---|
| test | 640 | 0.476 | 0.3008 | 0.5653 | 0.4659 |

| Class | Precision | Recall | AP50 | AP50-95 |
|---|---|---|---|---|
| scratch | 0.4323 | 0.3045 | 0.298 | 0.1681 |
| dent | 0.5061 | 0.2823 | 0.3106 | 0.1368 |
| crack | 0.4318 | 0.2794 | 0.2749 | 0.1676 |
| missing_part | 0.638 | 0.6226 | 0.6343 | 0.4631 |
| broken_lamp | 0.6542 | 0.5197 | 0.525 | 0.2948 |
| puncture | 0.5033 | 0.4612 | 0.451 | 0.267 |
| broken_glass | 0.7914 | 0.7914 | 0.8382 | 0.6084 |

### Image level (how the pipeline uses the detector)

The pipeline asks whether a photo shows damage and of which kinds, not where each box is, so these per-image numbers match its use; mAP50 above is the strict box-level benchmark. Threshold 0.25. 1161 of 1161 test images have labelled damage, so 'damage present' precision says little about false alarms on undamaged cars.

| Damage present | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|
| any detection vs any ground-truth box | 100.0% | 89.8% | 94.6% | 1042 | 0 | 119 | 0 |

| Class present in image | Images with class | Precision | Recall | F1 |
|---|---|---|---|---|
| scratch | 563 | 85.2% | 70.7% | 77.3% |
| dent | 385 | 86.4% | 49.4% | 62.8% |
| crack | 325 | 83.1% | 51.4% | 63.5% |
| missing_part | 199 | 85.2% | 77.9% | 81.4% |
| broken_lamp | 204 | 88.5% | 67.7% | 76.7% |
| puncture | 175 | 70.1% | 61.7% | 65.6% |
| broken_glass | 182 | 93.0% | 87.4% | 90.1% |

### Detector comparison (test split)

VehiDE test half, 1,162 images, the same split for every model (training/vehide_to_yolo.py). CPU latency: Ultralytics predict, batch 1, 5 warm-up runs, then 50 test images, device=cpu, Intel Core i5 (13th gen); the same protocol for the three models. GPU: inference time per image on the training GPU.

| Model | mAP50 | mAP50-95 | Precision | Recall | CPU mean s | CPU p95 s | GPU ms | Size MB | Shipped |
|---|---|---|---|---|---|---|---|---|---|
| YOLO11s @ 640 | 0.476 | 0.301 | 0.565 | 0.466 | 0.103 | 0.120 | 4.7 | 19.0 | yes |
| YOLO11s @ 896 | 0.478 | 0.295 | 0.588 | 0.456 | 0.174 | 0.219 | 8.7 | 19.0 | no |
| YOLO11m @ 896 | 0.471 | 0.292 | 0.574 | 0.444 | 0.455 | 0.504 | 19.8 | 40.5 | no |

| Class (mAP50) | YOLO11s @ 640 | YOLO11s @ 896 | YOLO11m @ 896 |
|---|---|---|---|
| scratch | 0.298 | 0.309 | 0.331 |
| dent | 0.311 | 0.311 | 0.284 |
| crack | 0.275 | 0.301 | 0.285 |
| missing_part | 0.634 | 0.613 | 0.606 |
| broken_lamp | 0.525 | 0.522 | 0.519 |
| puncture | 0.451 | 0.463 | 0.456 |
| broken_glass | 0.838 | 0.825 | 0.818 |

**Decision:** Keep YOLO11s @ 640. Same overall accuracy as the 896 px runs, the best box precision (mAP50-95) and the best results on large damage (missing part, broken glass), which drives the severity checks; and the fastest on CPU (0.103 s per photo vs 0.174 s and 0.455 s).

**Finding:** 896 px input helps thin or small damage (YOLO11s @ 896: crack +2.6, puncture +1.2, scratch +1.1 mAP50 points; YOLO11m @ 896 is the best on scratches, +3.3) but loses on large damage (missing part -2.1 to -2.8, broken glass -1.3 to -2.0) and costs more CPU time. The bigger model did not help overall.

### CPU inference latency (separate benchmark, shipped model)

| Device | Images (warm) | Mean ms | p95 ms | Torch threads |
|---|---|---|---|---|
| cpu | 50 | 85.3 | 105.7 | 8 |

Includes JPEG decoding and resizing of full-resolution VehiDE photos. Measured while a GPU training run was using the same machine, so CPU contention may inflate the numbers.

## Explanation writer (optional LLM)

A local LLM (qwen2.5:3b, Ollama, `num_gpu=0`, processor reported by `ollama ps`: 100% CPU) rewrites the **final** decision into a short explanation and a draft letter. It never changes the decision: `decision.explanation` stays the template, and the LLM text goes to the optional `explanation_natural` / `letter_natural` fields only after the validator accepts it (citation IDs, required clauses, numbers and dates present in the input, forbidden wording, DRAFT marking; at most 2 regenerations, then the template). Measured on the 4 dev cases and 20 hidden-v2 claims (seed 2026), outside `evaluate`; nothing in the decision metrics above depends on it.

| Metric | Value |
|---|---|
| Claims | 24 |
| Accepted on the first try | 29.2% |
| Accepted after regeneration | 58.3% |
| Regenerated at least once | 70.8% |
| Fell back to the template | 12.5% |
| Backend failures (timeout, unreachable) | 0 |
| Mean attempts per claim | 2.00 |
| Writer latency per claim, mean / p95 | 63.9 s / 119.4 s |
| Latency per attempt (CPU) | 31.9 s |

Rejection reasons (all attempts): `missing_required_clause` 34, `letter_not_draft` 4, `missing_field` 2.

## Mismatches

None.

## Limits

- Hidden labels come from templates written against the same contract the rules implement, so high accuracy shows the rules are implemented as specified, not that they generalise to real claims.
- The v2 estimate layouts and the new extractor were written by the same person, so v2 is independent of the tuning but not of the author's idea of what an estimate looks like.
- Estimate zone extraction (unchanged in round 2) fails on every v2 document in the new layout families (table, en_garage, fr_letter) and on the unusual layout: it only reads a 'Zone:' / 'Damaged area:' label line. Decisions are unaffected on v2 because the zone only feeds the estimate-relevance check (body vs mechanical), and mechanical failures are excluded under C-02 anyway. A real gap remains: a body-work estimate on a non-body incident in one of these layouts would not be flagged as not applicable. Reported, not fixed (no tuning on v2).
- Images in all synthetic sets are SVG illustrations read through their embedded text (SVG fallback). This is not vision; vision quality is reported separately on VehiDE photos.
- Estimates are generated in a few text layouts; real PDFs and scans (OCR) are not covered.
- Format B has no declaration date, so the late-declaration signal is only exercised on format A.
- Pipeline latency is measured on one laptop CPU with warm caches on SVG claims, so it excludes YOLO inference; YOLO CPU latency per photo is reported in the Vision section.
