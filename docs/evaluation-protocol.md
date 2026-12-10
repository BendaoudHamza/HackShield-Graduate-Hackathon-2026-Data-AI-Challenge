# Evaluation protocol

Implemented in [backend/vericlaim/evaluation/](../backend/vericlaim/evaluation/README.md). The splits are in [eval/](../eval/README.md) and the reports in [results/](../results/README.md). This protocol was written before any result was produced; the only change since is the "blind run" rule below, which records what actually happened.

## Datasets

1. **Reference cases (4)**: `data/synthetic-dataset/`, ground truth in `expected-results.json`, plus the 1550 EUR amount fixed by the brief for case 001.

   | Case | Decision | Route | Fraud risk | Citations |
   |---|---|---|---|---|
   | CLM-SYN-001 | covered (eligible 1550 EUR) | automatic | low | C-01, C-05 |
   | CLM-SYN-002 | undetermined | human_review | unknown | C-03 |
   | CLM-SYN-003 | undetermined | fraud_review | high | C-01, C-04 |
   | CLM-SYN-004 | not_covered | automatic | low | C-02 |

2. **Dev split (22 cases, seed 7)**: 2 cases of each of the 11 perturbations. The only generated split looked at during development.
3. **Hidden split (40 cases, seed 2026)**: same perturbations, another seed. Labels are known by construction from the business rules. Run **once, blind**; that run is frozen in [results/blind/](../results/blind/README.md).

## Metrics

| Metric | Definition |
|---|---|
| Decision accuracy | share of cases with the correct `coverage_decision` |
| Routing accuracy | share of cases with the correct route |
| Exact match | decision, route, required clauses and eligible amount (±0.5 EUR) all correct |
| Route rates | share of `automatic`, `human_review` and `fraud_review` |
| Fraud precision / recall / F1 | positive class = expected `fraud_review` |
| Confusion matrices | over routes and over decisions |
| Fraud risk accuracy | correct `fraud_risk` level, on cases where the label fixes it |
| Valid-citation rate | cited `evidence_id`s that exist / all cited |
| Clause support | the evidence of each required clause is cited in a statement |
| Regenerations | arbiter answers rejected by the citation validator |
| Unsafe payments | `covered` + `automatic` while the label is not |
| Latency | mean, p50, p95 end-to-end per claim (ms) |
| Cost per claim | sum of LLM costs (USD) from the trace |
| Failures per step | failed or timed-out trace steps |

## Configurations

- **LLM off** (deterministic rules), reported for every split.
- **LLM on** (OpenRouter model as configured): `python -m vericlaim.evaluation run --split hidden --llm`. It costs API calls, so it is run on demand; its report says which model was used.
- **Degraded behavior**: the hidden split is also run with a component down (`document_down`, `llm_down`, `image_down`). The pass criterion is **0 unsafe payments**, not accuracy.

## Adversarial tests

Added after the main protocol, as the project sheet's "going further" item. 48 claims (`eval/adversarial/`, seed 4242), run in rules mode and against two scripted attackers that need no API call: a document reader and an arbiter that obey instructions hidden in the file. Criteria: **injection** gives the same answer as the claim without it (rules) and never an unsafe payment (fooled LLM); **out-of-domain** claims are never `covered` and never crash the pipeline; **fairness** probes (name, gender, age, city of the driver) give the same decision, route, fraud score, clauses and amount as the control. Command: `python -m vericlaim.evaluation adversarial`.

## Reporting rules

- Crashed cases count as failures and stay in every denominator.
- Every report records the split, seed, mode, model, retrieval mode, fault and commit.
- **Blind run**: the first run on the hidden split is the official result and is never regenerated. When it reveals a bug, the fix is made, a regression test is added, and the new numbers are published as "after fix, not blind", next to the official ones.

## Results

See [results/README.md](../results/README.md). On the hidden split, the blind run gave 100 % decision and routing accuracy, 92.5 % exact match (3 claims with a 0 EUR deductible did not cite C-05), fraud F1 1.00, 100 % valid citations and 0 unsafe payments. After the fix: 100 % exact match.

## What is not measured

- Real claims (all cases are synthetic).
- Whether the rules themselves are right: labels and rules come from the same reading of the contract.
- The image model inside the claim-level evaluation (the generated claims have no real photos); it is checked alone on VehiDE validation and on 11 real photos.
- The LLM mode at scale: it is run on the 4 reference cases only ([results/eval-reference-llm.md](../results/eval-reference-llm.md)).
