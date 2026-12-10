# VeriClaim shared data contracts

All components exchange the models in `vericlaim/models/`. The official
`contracts/evidence-store.schema.json` is the source of truth for the
EvidenceStore; the Pydantic models mirror it and add no field.

| Model | File | Produced by | Consumed by |
| --- | --- | --- | --- |
| `Claim`, `Incident`, `Attachment`, `ClaimPolicyRef` | `models/claim.py` | intake (normalised claim form) | extraction agents |
| `Policy` | `models/claim.py` | `policies.json` loader | form/policy agent, coverage |
| `IntakeResult`, `AttachmentCheck`, `IntakeIssue` | `models/intake.py` | `vericlaim.intake` | extraction agents, orchestrator |
| `Evidence`, `EvidenceStore` | `models/evidence.py` | extraction agents, contract RAG | every downstream step |
| `FraudResult`, `FraudSignal` | `models/decision.py` | fraud aggregator | adjudicator; `.to_store()` fills `EvidenceStore.fraud` |
| `ConsistencyResult`, `ConsistencyIssue` | `models/decision.py` | consistency auditor | adjudicator; `.to_store()` fills `EvidenceStore.consistency` |
| `CoverageResult` | `models/decision.py` | coverage rules | adjudicator |
| `Decision` | `models/decision.py` | blind adjudicator | outputs, UI, evaluation |
| `ErrorState` | `models/decision.py` | any step | outputs, UI |

## EvidenceStore rules

- Validate every store with `vericlaim.validation.validate_evidence_store()`:
  it runs the official JSON Schema first, then the Pydantic model, and raises
  `EvidenceStoreValidationError` listing every problem.
- Serialise with `EvidenceStore.to_json_dict()` (drops `None`, since the schema
  has no nullable field).
- The models are stricter than the schema in two ways, both additive:
  unknown fields are rejected (catches typos), and evidence ids must be unique
  within a store (decisions cite them).
- Per-evidence status goes in `attributes.status`: `ok` (default), `missing`,
  `extraction_failed`, `low_quality`, `skipped`.
- Missing evidence is recorded as its own evidence (e.g.
  `ev-form-missing-repair-estimate`, `attributes.status = "missing"`), so the
  adjudicator can cite the absence.
- Contradictory facts stay as separate evidences; the consistency issue names
  both ids. Nothing is merged or deleted.
- Policy facts use `source_type: "contract"` (the schema has no `policy` type).

## Evidence id naming (proposal, to confirm with the team)

Pattern enforced by the schema: `^ev-[a-z0-9-]+$`. Proposed convention, one
fact per id, following `data/sample-claim/expected-evidence-store.json`:
`ev-<source>-<subject>[-<qualifier>]`.

| Id | Fact |
| --- | --- |
| `ev-form-incident-date` / `-type` / `-description` | claim form fields |
| `ev-form-declared-amount` | declared amount |
| `ev-form-missing-<doc>` | a required document is absent |
| `ev-pdf-estimate-amount` / `-date` / `-zones` | repair estimate fields |
| `ev-image-<view>-damage` / `ev-image-<view>-clear` | damage seen (or not) in one view |
| `ev-policy-active-on-date` / `-coverage` / `-deductible` | policy facts |
| `ev-contract-c-0x` | an applied contract clause |

Open point: the team fixture on `team-vericlaim`
(`data/team-fixtures/clm-syn-001-evidence.json`) uses coarser ids
(`ev-form-incident`, `ev-pdf-estimate`, `ev-contract-policy`). It validates
against these models; only the naming convention differs.

## Decision record

`Decision` is a superset of the example in `RESULTS_EXPECTATIONS.md`:

- `decision`: covered / not_covered / undetermined (repo labels);
- `outcome`: covered / not_covered / human_review (organizer email wording);
- `route`: automatic / human_review / fraud_review;
- `fraud_risk`: low / medium / high / unknown (unknown when required evidence is missing);
- `citations`: evidence ids (`ev-...`) and clause ids (`C-01`...);
- `review_reason`: missing_evidence / fraud_signals / low_confidence / contradiction / invalid_input;
- `error_states`: the five states from `ARCHITECTURE.md`.

Coherence enforced by the model: `needs_human_review` is true exactly when
`route != automatic`; an `undetermined` decision is always routed to review;
`outcome` follows from decision and route; `eligible_amount_eur` is only set on
a covered decision. Citation ids are format-checked here; checking that they
exist in the store or contract is the citation validator's job (later task).

## Claim intake (`vericlaim.intake`)

```python
from vericlaim.intake import intake_file, load_policies

policies = load_policies()  # data/synthetic-dataset/policies.json, keyed by policy_id
results = intake_file("data/synthetic-dataset/claims.json", policies=policies)
```

`intake_file` accepts a single claim object (sample layout) or a list of claims
(synthetic layout) and returns one `IntakeResult` per claim. `intake_claim(raw,
policies=..., base_dir=...)` does the same for an in-memory dict. Neither raises
for bad claim data; a bad policy file raises `PolicyFileError` (setup error).

| Status | When | Pipeline |
| --- | --- | --- |
| `valid` | structure valid, all required items present and usable | continue |
| `valid_with_gaps` | a required item or a referenced file is missing | continue; gaps force human review later (C-03) |
| `low_quality` | an attachment is empty, unreadable or its bytes do not match its extension | continue on usable attachments; error state `low_quality` |
| `invalid_input` | malformed JSON or fields, unknown policy, unsupported extension, unsafe path | stop; error state `invalid_input` |

Precedence: invalid_input > low_quality > valid_with_gaps > valid.

- Required items (PDF 8-A, clause C-03): a collision needs a description, at
  least one usable image (damage photo) and at least one usable document
  (repair estimate). Other documented types only need a description. A claim
  with no type gets the collision rules (warning `incident_type_missing`).
- Intake does not read documents, so any usable `.pdf`/`.txt` counts as the
  repair estimate; the document agent confirms it.
- Supported extensions: `.svg .png .jpg .jpeg` (image), `.pdf .txt` (document).
  Only the first 4 KB are read, to check the format signature.
- Attachment paths resolve against the claim file's directory and must stay
  inside `data/` (the synthetic claims point to `../sample-claim/`). URLs and
  paths escaping that root are `unsafe_path`.
- Euro amounts are strict numbers: `"1850"` or `true` is rejected.
