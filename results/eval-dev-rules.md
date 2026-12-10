# Evaluation report: dev split, rules mode

| Setting | Value |
|---|---|
| dataset | `eval/dev` (22 cases, seed 7) |
| arbiter / LLM | rules (no LLM) |
| contract retrieval | bm25 |
| fault injected | none |
| commit | 7b8df5700fc6 |
| run at | 2026-12-10T02:20:28+00:00 |

## Headline metrics

| Metric | Value |
|---|---|
| decision accuracy | 100.0 % |
| routing accuracy | 100.0 % |
| exact match (decision + route + clauses + amount) | 100.0 % |
| required clauses cited | 100.0 % |
| eligible amount correct | 100.0 % (4 cases) |
| fraud risk level correct | 100.0 % (18 cases) |
| fraud review precision / recall / F1 | 100.0 % / 100.0 % / 100.0 % |
| valid citations (cited ids found in the EvidenceStore) | 100.0 % (92 ids) |
| decisions with an invalid citation | 0 |
| required clause evidence cited in a statement | 100.0 % |
| arbiter regenerations | 0 |
| **unsafe automatic payments** | **0** |
| crashed cases | 0 |
| route rates (automatic / human / fraud) | 36.4 % / 36.4 % / 27.3 % |
| latency mean / p50 / p95 / max | 6 / 6 / 8 / 9 ms |
| LLM cost per claim (total) | 0.00000 USD (0.0000 USD) |
| LLM tokens per claim | 0 |

## Confusion matrices

**Routes** (rows = expected, columns = predicted)

| expected \ predicted | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 8 | 0 | 0 |
| human_review | 0 | 8 | 0 |
| fraud_review | 0 | 0 | 6 |

**Decisions** (rows = expected, columns = predicted)

| expected \ predicted | covered | not_covered | undetermined | none |
|---|---|---|---|---|
| covered | 4 | 0 | 0 | 0 |
| not_covered | 0 | 6 | 0 | 0 |
| undetermined | 0 | 0 | 12 | 0 |

## Fraud score distribution

Thresholds: `medium` from 0.3, `high` from 0.6. A signal is never proof of fraud.

| fraud score | expected fraud review | other cases |
|---|---|---|
| [0.0, 0.1) | 0 | 13 |
| [0.1, 0.3) | 0 | 3 |
| [0.3, 0.6) | 4 | 0 |
| [0.6, 1.0] | 2 | 0 |

## Per perturbation

| Perturbation | Cases | Exact | Decision | Route |
|---|---|---|---|---|
| clean_collision | 2 | 100.0 % | 100.0 % | 100.0 % |
| coverage_missing | 2 | 100.0 % | 100.0 % | 100.0 % |
| inflated_amount | 2 | 100.0 % | 100.0 % | 100.0 % |
| inflated_and_predated | 2 | 100.0 % | 100.0 % | 100.0 % |
| mechanical_failure | 2 | 100.0 % | 100.0 % | 100.0 % |
| minor_mismatch | 2 | 100.0 % | 100.0 % | 100.0 % |
| missing_estimate | 2 | 100.0 % | 100.0 % | 100.0 % |
| outside_period | 2 | 100.0 % | 100.0 % | 100.0 % |
| predated_estimate | 2 | 100.0 % | 100.0 % | 100.0 % |
| unknown_policy | 2 | 100.0 % | 100.0 % | 100.0 % |
| unreadable_estimate | 2 | 100.0 % | 100.0 % | 100.0 % |

## Cases not exactly right

None.

## Errors and failed steps

Error states: `low_quality` × 20, `needs_human_review` × 2.
Failed or timed-out steps: none.
