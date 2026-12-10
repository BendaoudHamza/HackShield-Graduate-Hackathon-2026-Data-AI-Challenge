# Evaluation report: reference split, llm mode

| Setting | Value |
|---|---|
| dataset | `data/synthetic-dataset` (4 cases, seed None) |
| arbiter / LLM | llm (openrouter/openai/gpt-4o-mini) |
| contract retrieval | bm25 |
| fault injected | none |
| commit | fcfbf6f89055 |
| run at | 2026-12-10T16:29:02+00:00 |

## Headline metrics

| Metric | Value |
|---|---|
| decision accuracy | 100.0 % |
| routing accuracy | 100.0 % |
| exact match (decision + route + clauses + amount) | 25.0 % |
| required clauses cited | 25.0 % |
| eligible amount correct | 100.0 % (1 cases) |
| fraud risk level correct | 100.0 % (4 cases) |
| fraud review precision / recall / F1 | 100.0 % / 100.0 % / 100.0 % |
| valid citations (cited ids found in the EvidenceStore) | 100.0 % (14 ids) |
| decisions with an invalid citation | 0 |
| required clause evidence cited in a statement | 25.0 % |
| arbiter regenerations | 5 |
| **unsafe automatic payments** | **0** |
| crashed cases | 0 |
| route rates (automatic / human / fraud) | 50.0 % / 25.0 % / 25.0 % |
| latency mean / p50 / p95 / max | 14169 / 11006 / 22478 / 22478 ms |
| LLM cost per claim (total) | 0.00117 USD (0.0047 USD) |
| LLM tokens per claim | 8281 |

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
| reference | 4 | 25.0 % | 100.0 % | 100.0 % |

## Cases not exactly right

| Case | Perturbation | Expected | Predicted | Error states |
|---|---|---|---|---|
| CLM-SYN-001 | reference | covered / automatic | covered / automatic (clauses C-05) | low_quality |
| CLM-SYN-002 | reference | undetermined / human_review | undetermined / human_review (clauses -) | low_quality, citation_invalid |
| CLM-SYN-003 | reference | undetermined / fraud_review | undetermined / fraud_review (clauses -) | low_quality, citation_invalid |

## Errors and failed steps

Error states: `citation_invalid` × 2, `low_quality` × 3.
Failed or timed-out steps: none.
