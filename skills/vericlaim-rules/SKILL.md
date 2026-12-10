---
name: vericlaim-rules
description: Defines VeriClaim's fixed decision values, routing order, fraud rules and citation invariants. Use when writing or changing the arbiter, routing, fraud score, citation validator or letter, or when a test of the four synthetic cases fails.
---

# VeriClaim decision rules

Read `docs/IMPLEMENTATION_PLAN.md` sections 3 to 6 before editing. These invariants must never break.

## Output values (fixed)

- decision: `covered` | `not_covered` | `undetermined`
- route: `automatic` | `human_review` | `fraud_review`
- fraud_risk: `low` | `medium` | `high` | `unknown`
- error_state: `invalid_input` | `low_quality` | `extraction_failed` | `citation_invalid` | `needs_human_review` | null

## Routing order (first match wins)

1. invalid claim or unknown policy -> undetermined, human_review, invalid_input
2. incident outside policy dates -> not_covered, automatic, C-01
3. excluded type or guarantee not bought -> not_covered, automatic, C-02
4. required document missing -> undetermined, human_review, fraud_risk unknown, C-03
5. fraud score >= 0.5 or consistency inconsistent -> undetermined, fraud_review, C-01 + C-04
6. low confidence, ambiguous, or amount > 10000 EUR -> undetermined, human_review
7. otherwise -> covered, automatic, C-01 + C-05, eligible = min(claimed, estimate) - deductible

## Invariants

- The arbiter takes only an `EvidenceStore`. Never pass file paths or raw text to it.
- `citations` is never empty, and every id exists in the EvidenceStore or the clause list. On failure: regenerate once, then `citation_invalid` + human_review.
- A fraud signal is never proof (C-04). Wording: "requires review", never "fraud" or "fraudulent".
- Missing evidence or low quality is never a fraud signal (C-03). It lowers confidence.
- `attachment_reused` only counts claims declared earlier.
- Letters are drafts built from a template and cited facts only.
- Guards can only make a route stricter, never looser.

## After any change

Run `pytest tests/test_four_cases.py tests/test_citations.py tests/test_arbiter_blind.py`. All four cases must still match `data/synthetic-dataset/expected-results.json`. If a rule change alters an expected result, stop and ask the team; do not edit the expected file.
