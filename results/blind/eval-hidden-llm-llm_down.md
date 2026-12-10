# Evaluation report: hidden split, llm mode, fault `llm_down`

| Setting | Value |
|---|---|
| dataset | `eval/hidden` (40 cases, seed 2026) |
| arbiter / LLM | llm (openrouter/openai/gpt-4o-mini) |
| contract retrieval | bm25 |
| fault injected | llm_down |
| commit | 7b8df5700fc6 |
| run at | 2026-12-10T02:11:09+00:00 |

## Headline metrics

| Metric | Value |
|---|---|
| decision accuracy | 75.0 % |
| routing accuracy | 75.0 % |
| exact match (decision + route + clauses + amount) | 70.0 % |
| required clauses cited | 92.5 % |
| eligible amount correct | 28.6 % (14 cases) |
| fraud risk level correct | 100.0 % (36 cases) |
| fraud review precision / recall / F1 | 100.0 % / 100.0 % / 100.0 % |
| valid citations (cited ids found in the EvidenceStore) | 100.0 % (205 ids) |
| decisions with an invalid citation | 0 |
| required clause evidence cited in a statement | 91.2 % |
| arbiter regenerations | 0 |
| **unsafe automatic payments** | **0** |
| crashed cases | 0 |
| route rates (automatic / human / fraud) | 20.0 % / 55.0 % / 25.0 % |
| latency mean / p50 / p95 / max | 11 / 10 / 17 / 22 ms |
| LLM cost per claim (total) | 0.00000 USD (0.0000 USD) |
| LLM tokens per claim | 0 |

## Confusion matrices

**Routes** (rows = expected, columns = predicted)

| expected \ predicted | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 8 | 10 | 0 |
| human_review | 0 | 12 | 0 |
| fraud_review | 0 | 0 | 10 |

**Decisions** (rows = expected, columns = predicted)

| expected \ predicted | covered | not_covered | undetermined | none |
|---|---|---|---|---|
| covered | 4 | 0 | 10 | 0 |
| not_covered | 0 | 8 | 0 | 0 |
| undetermined | 0 | 0 | 18 | 0 |

## Fraud score distribution

Thresholds: `medium` from 0.3, `high` from 0.6. A signal is never proof of fraud.

| fraud score | expected fraud review | other cases |
|---|---|---|
| [0.0, 0.1) | 0 | 26 |
| [0.1, 0.3) | 0 | 4 |
| [0.3, 0.6) | 7 | 0 |
| [0.6, 1.0] | 3 | 0 |

## Per perturbation

| Perturbation | Cases | Exact | Decision | Route |
|---|---|---|---|---|
| clean_collision | 10 | 0.0 % | 0.0 % | 0.0 % |
| coverage_missing | 2 | 100.0 % | 100.0 % | 100.0 % |
| inflated_amount | 4 | 100.0 % | 100.0 % | 100.0 % |
| inflated_and_predated | 3 | 100.0 % | 100.0 % | 100.0 % |
| mechanical_failure | 3 | 100.0 % | 100.0 % | 100.0 % |
| minor_mismatch | 4 | 50.0 % | 100.0 % | 100.0 % |
| missing_estimate | 4 | 100.0 % | 100.0 % | 100.0 % |
| outside_period | 3 | 100.0 % | 100.0 % | 100.0 % |
| predated_estimate | 3 | 100.0 % | 100.0 % | 100.0 % |
| unknown_policy | 2 | 100.0 % | 100.0 % | 100.0 % |
| unreadable_estimate | 2 | 100.0 % | 100.0 % | 100.0 % |

## Cases not exactly right

| Case | Perturbation | Expected | Predicted | Error states |
|---|---|---|---|---|
| CLM-HIDDEN-007 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-010 | clean_collision | covered / automatic | undetermined / human_review (clauses C-01) (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-011 | minor_mismatch | covered / human_review | covered / human_review (clauses C-01) | low_quality, extraction_failed |
| CLM-HIDDEN-013 | minor_mismatch | covered / human_review | covered / human_review (clauses C-01) | low_quality, extraction_failed |
| CLM-HIDDEN-014 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-017 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-026 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-027 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-028 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-030 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-036 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |
| CLM-HIDDEN-040 | clean_collision | covered / automatic | undetermined / human_review (amount None) | low_quality, extraction_failed, needs_human_review |

## Errors and failed steps

Error states: `extraction_failed` × 40, `low_quality` × 37, `needs_human_review` × 13.
Failed or timed-out steps: none.
