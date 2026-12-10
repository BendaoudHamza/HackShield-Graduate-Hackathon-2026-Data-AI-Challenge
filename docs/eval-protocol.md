# Evaluation protocol

How VeriClaim is measured, and what the numbers do and do not show. Everything is reproducible:
`python -m vericlaim evaluate` regenerates `results/metrics.json`, `results/metrics.md` and
`results/figures/` (CPU only, about 5 seconds). The round-1 results are frozen in
`results/eval_v1/`.

## 1. Data sets

| Set | Content | Role |
|---|---|---|
| **Dev** | The 4 cases of `data/synthetic-dataset/` and the sample claim `data/sample-claim/` | Used to build and tune the rules. Reported, but not evidence of generalisation. |
| **Hidden v1** | 70 claims in `data/hidden-eval/`, `eval/generate_hidden.py --version v1` (seed 2026) | Round 1. Frozen. Its round-1 result is the original honest number. The extractor was changed after seeing it, so it is no longer independent (section 2). |
| **Hidden v2** | 70 claims in `data/hidden-eval-v2/`, `--version v2` (seed 2027), with 3 new estimate layout families | Round 2. Generated and committed before the extractor change; nothing tuned on it. **This is the headline result.** |
| **Perturbations** | The 4 dev cases plus 10 hidden v1 claims (seeded sample), each with 9 perturbation types (`eval/perturb.py`). Kept on v1 bases in both rounds so they compare like for like. | Robustness: does the system explain its failure and keep a usable state? |
| **Vision** | VehiDE test half (seed 42), `training/eval_yolo.py` | Vision mAP, on real photos only. |

### Hidden split scenarios (same templates in v1 and v2)

Each template writes its expected label explicitly from the contract rules (`docs/design.md`
sections 7 and 11). The pipeline is never called to produce a label.

| Scenario | n | Expected |
|---|---|---|
| Covered clean collision (amount, deductible, dates and estimate layout vary) | 12 | covered, automatic, low, C-01 + C-05 |
| Covered, estimate in an undocumented layout (v1: `unusual`; v2: one of the new families) | 3 | covered, automatic, low (tests extraction robustness) |
| Mechanical failure | 6 | not_covered, automatic, low, C-02 |
| Incident type not in the policy coverage (collision, theft, glass) | 5 | not_covered, automatic, low, C-01 |
| Incident outside the policy period (before start / after end) | 6 | not_covered, automatic, low, C-01 |
| Missing estimate / missing photo / photos show no damage | 4 / 3 / 3 | undetermined, human_review, unknown, C-03 |
| Estimate dated before the incident (0.35) | 3 | undetermined, fraud_review, medium, C-01 + C-04 |
| Declared amount > 1.5x estimate (0.30) | 3 | undetermined, fraud_review, medium, C-01 + C-04 |
| "Major" words vs one moderate zone alone (0.20, minor issue) | 3 | undetermined, human_review, low, C-04 |
| Combinations (date+amount, amount+severity, date+severity, all three) | 4 | undetermined, fraud_review, high, C-01 + C-04 |
| Borderlines: ratio 1.4 vs 1.6, estimate dated the incident day, deductible above the amount (eligible 0), incident within 30 days of policy start (0.10), severity words with two damaged zones | 12 | as the rules dictate |
| Unknown policy period | 3 | undetermined, human_review, low, C-01 |

`expected.json` also stores the ground truth of each generated estimate (amount, date, zone,
layout) for the extraction metrics.

Estimate layouts: v1 draws from `fr`, `en`, `fr_alt`, plus `unusual` for the 3 undocumented-layout
claims. v2 draws every estimate from `fr`, `en`, `fr_alt`, `unusual` and three families that did not
exist in round 1: `table` (Total HT / TVA / Total TTC table, French long date), `en_garage`
("Grand total: EUR 2,140.00", "21 Nov 2026") and `fr_letter` (a letter, with the date inside a sentence
and "Net a payer : 1850 €").

## 2. Rules of the protocol

1. The dev set was used to design the rules. Its scores are reported but labelled as dev.
2. Each hidden split is generated **once**, before any pipeline run on it, and is frozen.
   `tests/test_eval.py` fails if the committed files differ from the generator output.
3. **No rule is changed to improve hidden-set scores.** If a rule is changed after hidden
   results have been seen, the change, the reason and the before/after scores are logged in
   `docs/eval-log.md`. Such a change makes the hidden split partly a dev set, and the report says so.
4. Generator bugs (a template that writes a label contradicting the contract) may be fixed. The
   fix is logged in `docs/eval-log.md`, and the split is regenerated with the same seed.

### Two rounds (iteration with a fresh split)

Round 1 showed 3 failures on v1, all from an estimate layout the document extractor could not read.
That was a genuine extractor limitation, not a rule problem. To improve the extractor without
reporting a tuned-on number, the work followed a fixed order, with a commit at each step:

1. **Freeze round 1.** The v1 results with the old extractor are copied to `results/eval_v1/`
   (commit "Freeze evaluation v1 results"). `data/hidden-eval/` is never modified again.
2. **Generate v2 first.** v2 (seed 2027, 3 new layout families) is generated and committed
   **before** the extractor is touched. The pipeline is not run on it, and its files are not
   opened while the extractor is being changed.
3. **Change the extractor** using only the dev estimate, the 3 v1 failure documents and a list of
   common amount, label and date formats. No decision rule changes. Logged in `docs/eval-log.md`.
4. **Evaluate once** on dev, v1 and v2. `results/metrics.md` opens with a before/after table:
   v1 with the old extractor (read from `results/eval_v1/metrics.json`, the original honest number),
   v1 with the new extractor (marked **not independent**, partly tuned on), and v2 with the new
   extractor (**the independent number to report**). v2 extraction is also reported per layout family.
5. **No tuning on v2.** New v2 failures are reported as limitations and explained, not fixed. A
   further fix would need a v3 generated before that fix.

## 3. Circularity risk (honest statement)

The hidden labels come from templates written against the **same contract** that the rules
implement, by the same person who wrote the rules. A high hidden score therefore shows that the
rules are implemented as specified and are robust to varied values (amounts, dates, zones,
layouts, attachment combinations). It does **not** show that the rules are the right reading of
the contract, or that they generalise to real claims, real documents or real photos. In particular:

- The scenario families mirror the rule families, so a reading of the contract shared by the
  templates and the rules cannot be detected here.
- The estimate layouts were chosen by the builder. Three "undocumented layout" claims are
  included on purpose to measure what happens outside the known formats.
- The same person wrote the v2 layouts and the new extractor. v2 is independent of
  tuning-by-observation, but not of the builder's idea of what an estimate looks like. Real garage
  PDFs and scans would be a stronger test.
- All synthetic images are SVG illustrations whose embedded text states the answer. The image
  agent reads that text (SVG fallback). This is **not** vision. Vision quality is only claimed
  from the VehiDE mAP.

## 4. Metrics

- **Decisions:** decision, route and fraud-label accuracy, all-fields match, per-route
  precision and recall, route confusion matrix, human-review (abstention) rate, eligible-amount
  exact match.
- **Citations:** invalid-citation rate (must be 0), required-citation recall, share of cited
  `ev-*` that exist in the EvidenceStore.
- **Fraud review** (positive = route `fraud_review`): precision, recall, F1, confusion matrix,
  score histogram with the 0.25 and 0.50 thresholds, false positives and negatives with signals.
- **Extraction:** exact match of estimate amount, date and zone against ground truth, per split and
  per layout family (marked round 1, v1 failure / tuned on, or new in v2).
- **Operations:** latency mean and p95 per claim and per step, CPU time per claim, failure rate
  per agent, schema errors, citation regenerations, vision vs SVG-fallback usage. API cost is
  0 EUR because everything runs locally.
- **Perturbations:** each case has an expected behaviour derived from its base label and the
  rules (e.g. corrupt estimate leads to `human_review` with `extraction_failed`; inflated amount
  on a covered claim leads to `fraud_review` with the `amount_gap` signal). A case passes when the
  decision is usable (a decision file is written and its citations are valid), the failure is
  explained (error states or clause citations, and an error in the trace for error perturbations),
  and the expectation is met.
- **Processing date:** every evaluation run uses the fixed processing date 2026-12-10
  (`eval.perturb.EVAL_PROCESSING_DATE`), so the metrics do not depend on the day they are computed.
  Since the stress-test fixes (2026-12-10), a date shifted by +200 days that lands after it is an
  "incident date in the future": the expected outcome is `human_review` with `invalid_input`
  (11 of the 14 `shift_date_plus_200` cases) instead of `not_covered` for a date outside the period.

## 5. Seeds

| What | Seed |
|---|---|
| Hidden split v1 | 2026 |
| Hidden split v2 | 2027 |
| Perturbation sampling and random bytes | 2026 |
| VehiDE val/test split | 42 |
| YOLO training | 42 |
