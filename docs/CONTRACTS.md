# Shared contracts

Sources: `contracts/evidence-store.schema.json` (official), `data/synthetic-dataset/expected-results.json` (official), `RESULTS_EXPECTATIONS.md` (official). **Official** = copied from the starter. **Proposed** = our choice, not yet agreed. A change here needs both developers.

## 1. EvidenceStore (official)

Required: `claim_id` (string), `domain` (`"auto"`), `evidences[]`, `fraud`, `consistency`.

| Field | Rule |
| --- | --- |
| `evidences[].evidence_id` | matches `^ev-[a-z0-9-]+$`, unique in the store |
| `evidences[].source_type` | `form` / `image` / `pdf` / `audio` / `contract` |
| `evidences[].claim` | the statement the evidence supports (string) |
| `evidences[].confidence` | number 0..1 |
| `evidences[].source_ref`, `attributes` | optional (string, object) |
| `fraud.score` | number 0..1 |
| `fraud.signals` | array of strings |
| `consistency.status` | `consistent` / `ambiguous` / `inconsistent` |
| `consistency.issues` | array of strings |

## 2. Extraction output (proposed)

What each extractor hands to the store builder. Each item becomes one `evidences[]` entry, so it uses the same fields: `evidence_id`, `source_type`, `claim`, `confidence`, optional `source_ref`, `attributes`.
- A failed or unreadable input is **not dropped**: it yields an error record (`error_state` from `ARCHITECTURE.md`: `invalid_input`, `low_quality`, `extraction_failed`) that the builder records in `consistency.issues`.

## 3. Provenance (starter convention, by example in `data/sample-claim/expected-evidence-store.json`)

`source_ref` = `<file name>#<location>` (page, region or field name), as in the sample: `claim.json#/incident/date`, `repair-estimate.txt#Montant total TTC`, `damage-left-side.svg#left-door`. Evidence ids follow `ev-<source>-<subject>` (`ev-form-incident-date`, `ev-pdf-estimate-amount`, `ev-image-left-side-damage`, `ev-policy-collision-coverage`); the `RESULTS_EXPECTATIONS.md` example reuses the first two. Policy facts enter the store as `source_type: contract` evidence. The `.txt` estimate is typed `pdf`. An image finding of "no notable damage" is still evidence. Missing key evidence leaves fraud risk `unknown` (SYN-002). Put the extraction method and any uncertainty note in `attributes` (for example `method`, `note`). Do not add new top-level fields.

## 4. Citation references (official forms, proposed rules)

- Evidence citation: an `evidence_id` that exists in the store.
- Policy citation: a clause id `C-01`..`C-05` that exists in `contracts/auto-policy-synthetic.md`.
- A decision with any missing citation target is rejected (`citation_invalid`).

## 5. Fraud signals

Official: signals are strings in `fraud.signals`. Proposed: each string starts with a stable code, then a short reason and the evidence ids it relies on. A signal is a risk indicator, never proof; missing information alone adds no fraud signal.

## 6. Coverage decision (official vocabulary)

`coverage_decision`: `covered` / `not_covered` / `undetermined` (from `expected-results.json`). The email wording "human review" is a routing, not a coverage value.

## 7. Routing decision (official vocabulary)

`route`: `automatic` / `human_review` / `fraud_review`. Fraud review is a routing, never a refusal.

## 8. Final result (starter example; names may differ if documented)

From `RESULTS_EXPECTATIONS.md:9-22`: `claim_id`, `decision`, `route`, `fraud_score`, `fraud_signals`, `eligible_amount_eur`, `citations` (evidence ids and clause ids), `confidence`, `needs_human_review`, `explanation`. Mandatory fields (`:24`): claim id, decision, route, fraud risk, cited evidence, confidence.

Also listed by the starter as an output: a draft letter (`README.md:3`; "Lettre de sortie" in `ARCHITECTURE.md`). Not in the minimum list; treat as an optional extra, see `DECISIONS.md`.

Naming gap to settle (see `DECISIONS.md`): the example uses `decision` and `fraud_score`; `expected-results.json` uses `coverage_decision` and `fraud_risk` (`low`/`high`/`unknown`). Until agreed, emit both families.

## Ownership of contract files

Schema and enums: Developer A. Extraction output shape: Developer B proposes, A approves.
