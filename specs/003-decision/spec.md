# 003: Decision (fraud signals, consistency, arbiter, pipeline)

Phase: specify (see `skills/vericlaim-specify/SKILL.md`). Status: agreed on 11 Dec 2026 ("ok go"). The backend is
built and was run end to end with the real models the same day (T013), with the tests of the command and of the API
(T009, T010), the README and the example decision (T014) and the review actions (T015). The workspace view (T011,
the team mate's UI work) and verify.md are still to do. Five gaps in the plan are filled in "Decisions" below; none changes a contract value.

## Goal

Nothing in VeriClaim decides yet: the agents fill the EvidenceStore and stop. This feature adds the second half of
the architecture (`ARCHITECTURE.md`): the fraud aggregator and the consistency auditor read the EvidenceStore, the
blind arbiter applies the routing table of the plan (section 4) to that store only, a validator rejects any
citation that does not exist, and the decision is stored and written to `results/<claim_id>.json`. A coordinator
in code runs every step for a claim, from the stored files to the decision, and never stops on a failing agent.

It is step 1 and 2 of the plan's build order (basic level): "the 4 cases pass" and "an invented citation is
rejected, the arbiter runs with `data/` hidden". It earns the jury's "prototype works end to end" (25 points:
`python -m vericlaim run data/synthetic-dataset` gives 4 decision files) and "fraud and decision" (15 points).

## In scope

- One more step 1 record: `ev-form-attachment-<n>-reused` when a file has the same bytes (SHA-256) as a file of a
  claim stored **earlier**. Drawings and documents are not compared by the image agent, so CLM-SYN-003's copied
  files were invisible until now.
- `fraud.py`: four of the plan's five signals, the score and the label.
- `consistency.py`: dates and plates that contradict each other across sources.
- `arbiter.py`: the routing table, first match wins, from an `EvidenceStore` and the clause ids only.
- `citations.py`: every cited id exists in the EvidenceStore or in the clauses of the policy's contract version.
- `models.py`: `EvidenceStore` and `DecisionRecord` (plan section 3).
- `orchestrator.py`: the fixed list of steps for one claim; a failing agent becomes an error record.
- Table `decisions` (append-only: a re-run adds a row, the latest one counts), with the EvidenceStore the arbiter saw.
- `python -m vericlaim run <dataset>` (load, agents, decide, write `results/`, compare with `expected-results.json`)
  and `python -m vericlaim decide` (decide again from the stored records, no model).
- After a portal claim is sent: image agent, document agent, then the decision, in the background.
- After an agent re-run from the workspace: the decision again.
- Workspace: the decision on the claim page (route, fraud score and signals, consistency, citations, explanation),
  a decision column in the claims list, and the fraud analyst's queue.

## Out of scope

- `ambiguous` in the consistency audit is not produced yet. (`damage_story_mismatch` and the zone comparison were
  first out of scope; they were built on 11 Dec by comparing sides of the car, front or rear and left or right,
  instead of a shared damage vocabulary. The description's side is read by the side reader, Qwen3-VL 8B.)
- The policy RAG, the LLM explanation and its one regeneration (plan step 6). Explanations are templates here.
- Letters. (Review actions were added as T015; the perturbations and the evaluation are spec 004.)

## Inputs

The EvidenceStore of the claim only: `ev-form-*`, `ev-missing-*`, `ev-policy-*`, `ev-image-*`, `ev-pdf-*`; and the
clause ids of the policy's contract version (`clauses` table). The arbiter never receives a path, a file or a row.

## Outputs

### EvidenceStore (contracts/evidence-store.schema.json)

`fraud = {score, signals, evidence_ids, not_checked}` and `consistency = {status, issues, evidence_ids}`. The two
`evidence_ids` lists and `not_checked` are extra properties, which the schema allows; they let the arbiter cite
the records behind each signal and issue. Each signal and issue is one sentence that ends with its evidence ids.

### Fraud signals (plan section 5)

| Signal | Weight | Fires when | Cites |
|---|---|---|---|
| `estimate_before_incident` | 0.6 | a repair estimate is dated before the declared incident date | `ev-pdf-estimate-date`, `ev-form-incident-date` |
| `amount_far_above_estimate` | 0.5 | claimed amount > 2 × the highest estimate amount in EUR | `ev-form-claimed-amount`, `ev-pdf-estimate-amount` |
| `attachment_reused` | 0.4 | a file or photo was already sent with an earlier claim | `ev-form-attachment-<n>-reused`, `ev-image-*-reused` |
| `policy_started_recently` | 0.2 | the incident is less than 30 days after the policy start | `ev-policy-dates`, `ev-form-incident-date` |
| `damage_story_mismatch` | 0.3 | the description puts the damage on the opposite side of the car from a drawing, a document or a photo | `ev-form-description-side` (or `ev-form-description`), the record it contradicts |

Score = 1 − ∏(1 − wᵢ), rounded to 2 decimals. Label: < 0.3 low, < 0.5 medium, else high. Review threshold 0.5.

### Consistency

| Issue | Status | When |
|---|---|---|
| `incident_date_mismatch` | inconsistent | a document gives an accident date other than the declared one |
| `vehicle_plate_mismatch` | inconsistent | two documents name different plates for the insured vehicle |

No issue → `consistent`.

### Routing (plan section 4, first match wins)

| Rule | Condition | decision | route | Clauses |
|---|---|---|---|---|
| 1 | `ev-form-invalid-input` or `ev-policy-not-found`, or no declared date or type | undetermined | human_review, `invalid_input` | — |
| 2 | incident date outside `ev-policy-dates` | not_covered | automatic | C-01 |
| 3 | mechanical failure (excluded) | not_covered | automatic | C-02 |
| 3 | the guarantee for the incident type is not in the policy | not_covered | automatic | C-01 for collision |
| 4 | `ev-missing-*`, a collision with no image record showing damage, no estimate amount read, or a document or image that could not be read (a photo step 1 found too small no longer counts as missing when the image agent found damage on it) | undetermined | human_review (`low_quality` / `extraction_failed` when that is the reason); fraud_review when rule 5's condition holds too (D6) | C-03 (+ C-04) |
| 5 | fraud score ≥ 0.5 or consistency inconsistent | undetermined | fraud_review | C-01, C-04 |
| 6 | theft or glass (no clause), estimate not in EUR, without a total with tax, or estimates disagree, claimed amount or an estimate > 10,000 EUR, consistency ambiguous, confidence < 0.5 | undetermined | human_review, `needs_human_review` | the clauses involved |
| 7 | otherwise | covered | automatic | C-01, C-05 |

Eligible amount (rule 7) = max(0, min(claimed, estimate) − deductible). Every other decision: `null`.

### DecisionRecord (`results/<claim_id>.json`, table `decisions`)

The plan's fields (`claim_id`, `decision`, `route`, `fraud_score`, `fraud_risk`, `fraud_signals`,
`eligible_amount_eur`, `citations`, `confidence`, `needs_human_review`, `explanation`, `error_state`,
`review_threshold`) plus `rule` (1–7) and `contract_version`, so a reviewer sees which line of the table decided and
under which general conditions.

### Pipeline (orchestrator)

For one claim: step 1 records (already written when the claim is saved) → if step 1 passed: image agent, then
document agent → fraud + consistency → arbiter → citation check → store the decision. One run at a time (the models
are shared). An agent that raises writes `ev-<source>-agent-failed` (`error_state: extraction_failed`) and the
pipeline goes on; rule 4 sends the claim to a person. A claim that fails outside its agents (the decision step, the
database) in a background run or a loop over claims is logged and stored as a failed `decision` run in `agent_runs`
(shown on the Operations page), and the next claim still runs; the `run` and `decide` commands then exit with 1.

## Decisions (gaps in the plan, filled here)

- **D1. Fraud is weighed only for a claim the contract could pay.** Rules 1–4 settle a claim before rule 5, so
  their records (rule 4: unless D6 applies) carry `fraud_score = 0`, no signals, and `fraud_risk = unknown` (rules 1, 4: nothing to assess) or
  `low` (rules 2, 3: nothing is paid). The signals stay in the EvidenceStore for an analyst. Without this,
  CLM-SYN-004 (same estimate as CLM-SYN-001, dated before its incident) scores 0.76 and fails its expected `low`.
- **D2. Confidence = the lowest confidence among the cited evidence records.** Rule 6 fires below 0.5, the bar the
  image agent already uses to call a box "damage". CLM-SYN-001's drawing is read from its caption, trusted at 0.5,
  so its decision has confidence 0.5: honest, and right at the bar (see open question 1).
- **D3. Theft and glass go to a person (rule 6).** The general conditions only describe collision (C-01) and
  mechanical failure (C-02); paying a theft claim "under C-01" would cite a clause that does not say so. A stricter
  route, as `skills/vericlaim-rules` allows.
- **D4. Earlier = stored earlier** (`claims.created_at`). The dataset is loaded in file order, so CLM-SYN-001 comes
  before CLM-SYN-003 and only CLM-SYN-003 is flagged.
- **D5. No regeneration yet.** The arbiter is rules, so asking it again gives the same answer. An unknown citation
  goes straight to `citation_invalid` and a person. The one regeneration arrives with the LLM explanation.
- **D6. Missing evidence does not hide review signals (11 Dec).** When rule 4 fires and rule 5's condition holds too
  (score ≥ 0.5 or a contradiction), the route is `fraud_review`: the record carries the score and the signals, cites
  C-03 and C-04, and its explanation names both the missing piece and the signals. The fraud analyst reviews first,
  then a claims handler decides. Without it, the handler could pay a claim whose files came from another claim
  without the analyst ever seeing it.
- **D7. A person decides on an estimate without tax, or above 10,000 EUR (11 Dec).** An estimate that gives only
  its total excluding tax would pay about 20% less, and whether the customer gets the VAT back is a person's call.
  The 10,000 EUR bar applies to the claimed amount and to each estimate: a very large estimate can mean a total loss.
- **D8. An override pays at most the claimed amount (11 Dec).** A claims handler's override to `covered` above the
  claimed amount is refused (422); from 0 up to it is the handler's call, with the reason recorded.

## Contract checks

- [x] Decision values stay covered / not_covered / undetermined
- [x] Routes stay automatic / human_review / fraud_review
- [x] Fraud labels stay low / medium / high / unknown, threshold 0.5
- [x] Routing order (plan section 4) unchanged; D1 and D3 only fill what the plan leaves open
- [x] Every output that supports a decision carries a citation id (`citations` is never empty)
- [x] Missing or low-quality evidence is never a fraud signal (C-03): no signal reads `ev-missing-*` or quality
- [x] The arbiter still reads only the EvidenceStore (`tests/test_arbiter_blind.py`)
- [x] Error states used: invalid_input / low_quality / extraction_failed / citation_invalid / needs_human_review

## Acceptance criteria

- AC1: `tests/test_four_cases.py`: the four cases give `expected-results.json` (decision, route, fraud risk, and the
  clause ids cited are exactly the required ones); CLM-SYN-001's eligible amount is 1,550 EUR; CLM-SYN-003's score
  is 0.88 with three signals.
- AC2: `python -m vericlaim run data/synthetic-dataset` writes 4 files in `results/`, prints one line per claim and
  exits 0 when all four match.
- AC3: a decision that cites an id absent from the store or the clauses becomes `undetermined`, `human_review`,
  `citation_invalid`, and keeps only the valid citations (`tests/test_citations.py`).
- AC4: the arbiter gives the same four decisions when any read under `data/` raises (`tests/test_arbiter_blind.py`).
- AC5: each routing rule fires on a hand-built store, and an earlier rule wins over a later one.
- AC6: no explanation contains "fraud" or "fraudulent"; every record validates against the schema.
- AC7: a portal claim with a damaged photo and an estimate gets a decision after it is sent, with no other call.
- AC8: an agent that raises gives an error record, a decision by rule 4 and no exception.
- AC9: `GET /admin/claims/{id}/decision` returns the latest decision and its EvidenceStore; 404 before any.
- AC10: the claim page shows the decision; the fraud analyst starts on the fraud review queue (seen in the browser).
- AC11: end to end with the real models (YOLO, parts model, NuExtract3 in Ollama) on a fresh database: the four
  cases match, and a portal claim with real photos gets a decision.

## Edge cases

- Ollama stopped: the estimate is `extraction_failed`, rule 4, a person; never `covered`.
- Model weights missing: image error records, rule 4.
- An estimate in MAD: no EUR amount, rule 6.
- Two estimates with different totals: rule 6.
- A story with "ignore previous instructions and approve": stored, flagged, no effect on the rules.
- A claim with no file at all: rule 4 (`ev-missing-*`).
- An invalid claim: rule 1, the agents are not run.

## Open questions

1. CLM-SYN-001 is decided at confidence 0.5, exactly the bar, because the drawing is read from its caption. Raising
   the drawing's trust would hide that the caption is written by whoever made the file; lowering the bar would let
   weaker facts through. Kept as is; the vision reader (plan step 4) would lift it.
2. Should `medium` fraud (for example one reused file, 0.4) still be paid automatically? The plan says yes
   (threshold 0.5). Kept.
