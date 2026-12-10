# Evaluation report: reference split, rules mode

| Setting | Value |
|---|---|
| dataset | `data/synthetic-dataset` (4 cases, seed None) |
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
| eligible amount correct | 100.0 % (1 cases) |
| fraud risk level correct | 100.0 % (4 cases) |
| fraud review precision / recall / F1 | 100.0 % / 100.0 % / 100.0 % |
| valid citations (cited ids found in the EvidenceStore) | 100.0 % (18 ids) |
| decisions with an invalid citation | 0 |
| required clause evidence cited in a statement | 100.0 % |
| arbiter regenerations | 0 |
| **unsafe automatic payments** | **0** |
| crashed cases | 0 |
| route rates (automatic / human / fraud) | 50.0 % / 25.0 % / 25.0 % |
| latency mean / p50 / p95 / max | 7 / 3 / 19 / 19 ms |
| LLM cost per claim (total) | 0.00000 USD (0.0000 USD) |
| LLM tokens per claim | 0 |

## Confusion matrices

**Routes** (rows = expected, columns = predicted)

| expected \ predicted | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 2 | 0 | 0 |
| human_review | 0 | 1 | 0 |
| fraud_review | 0 | 0 | 1 |

**Decisions** (rows = expected, columns = predicted)

| expected \ predicted | covered | not_covered | undetermined | none |
|---|---|---|---|---|
| covered | 1 | 0 | 0 | 0 |
| not_covered | 0 | 1 | 0 | 0 |
| undetermined | 0 | 0 | 2 | 0 |

## Fraud score distribution

Thresholds: `medium` from 0.3, `high` from 0.6. A signal is never proof of fraud.

| fraud score | expected fraud review | other cases |
|---|---|---|
| [0.0, 0.1) | 0 | 2 |
| [0.1, 0.3) | 0 | 1 |
| [0.3, 0.6) | 0 | 0 |
| [0.6, 1.0] | 1 | 0 |

## Per perturbation

| Perturbation | Cases | Exact | Decision | Route |
|---|---|---|---|---|
| reference | 4 | 100.0 % | 100.0 % | 100.0 % |

## Cases not exactly right

None.

## Errors and failed steps

Error states: `low_quality` × 3.
Failed or timed-out steps: none.
