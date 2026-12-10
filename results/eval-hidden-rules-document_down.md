# Evaluation report: hidden split, rules mode, fault `document_down`

| Setting | Value |
|---|---|
| dataset | `eval/hidden` (40 cases, seed 2026) |
| arbiter / LLM | rules (no LLM) |
| contract retrieval | bm25 |
| fault injected | document_down |
| commit | 7b8df5700fc6 |
| run at | 2026-12-10T02:20:28+00:00 |

## Headline metrics

| Metric | Value |
|---|---|
| decision accuracy | 65.0 % |
| routing accuracy | 50.0 % |
| exact match (decision + route + clauses + amount) | 40.0 % |
| required clauses cited | 40.0 % |
| eligible amount correct | 0.0 % (14 cases) |
| fraud risk level correct | 72.2 % (36 cases) |
| fraud review precision / recall / F1 | n/a / 0.0 % / n/a |
| valid citations (cited ids found in the EvidenceStore) | 100.0 % (60 ids) |
| decisions with an invalid citation | 0 |
| required clause evidence cited in a statement | 29.4 % |
| arbiter regenerations | 0 |
| **unsafe automatic payments** | **0** |
| crashed cases | 0 |
| route rates (automatic / human / fraud) | 20.0 % / 80.0 % / 0.0 % |
| latency mean / p50 / p95 / max | 5 / 4 / 6 / 7 ms |
| LLM cost per claim (total) | 0.00000 USD (0.0000 USD) |
| LLM tokens per claim | 0 |

## Confusion matrices

**Routes** (rows = expected, columns = predicted)

| expected \ predicted | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 8 | 10 | 0 |
| human_review | 0 | 12 | 0 |
| fraud_review | 0 | 10 | 0 |

**Decisions** (rows = expected, columns = predicted)

| expected \ predicted | covered | not_covered | undetermined | none |
|---|---|---|---|---|
| covered | 0 | 0 | 14 | 0 |
| not_covered | 0 | 8 | 0 | 0 |
| undetermined | 0 | 0 | 18 | 0 |

## Fraud score distribution

Thresholds: `medium` from 0.3, `high` from 0.6. A signal is never proof of fraud.

| fraud score | expected fraud review | other cases |
|---|---|---|
| [0.0, 0.1) | 10 | 30 |
| [0.1, 0.3) | 0 | 0 |
| [0.3, 0.6) | 0 | 0 |
| [0.6, 1.0] | 0 | 0 |

## Per perturbation

| Perturbation | Cases | Exact | Decision | Route |
|---|---|---|---|---|
| clean_collision | 10 | 0.0 % | 0.0 % | 0.0 % |
| coverage_missing | 2 | 100.0 % | 100.0 % | 100.0 % |
| inflated_amount | 4 | 0.0 % | 100.0 % | 0.0 % |
| inflated_and_predated | 3 | 0.0 % | 100.0 % | 0.0 % |
| mechanical_failure | 3 | 100.0 % | 100.0 % | 100.0 % |
| minor_mismatch | 4 | 0.0 % | 0.0 % | 100.0 % |
| missing_estimate | 4 | 100.0 % | 100.0 % | 100.0 % |
| outside_period | 3 | 100.0 % | 100.0 % | 100.0 % |
| predated_estimate | 3 | 0.0 % | 100.0 % | 0.0 % |
| unknown_policy | 2 | 100.0 % | 100.0 % | 100.0 % |
| unreadable_estimate | 2 | 100.0 % | 100.0 % | 100.0 % |

## Cases not exactly right

| Case | Perturbation | Expected | Predicted | Error states |
|---|---|---|---|---|
| CLM-HIDDEN-001 | predated_estimate | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-002 | inflated_amount | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-005 | inflated_and_predated | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-007 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-008 | predated_estimate | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-010 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-011 | minor_mismatch | covered / human_review | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-012 | minor_mismatch | covered / human_review | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-013 | minor_mismatch | covered / human_review | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-014 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-015 | inflated_amount | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-017 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-022 | inflated_amount | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-023 | inflated_and_predated | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-026 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-027 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-028 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-029 | minor_mismatch | covered / human_review | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-030 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-032 | inflated_and_predated | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-034 | predated_estimate | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-036 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |
| CLM-HIDDEN-039 | inflated_amount | undetermined / fraud_review | undetermined / human_review (clauses -) | extraction_failed, low_quality |
| CLM-HIDDEN-040 | clean_collision | covered / automatic | undetermined / human_review (clauses -) (amount None) | extraction_failed, low_quality |

## Errors and failed steps

Error states: `extraction_failed` × 40, `low_quality` × 37, `needs_human_review` × 3.
Failed or timed-out steps: `agent.document` × 40.
