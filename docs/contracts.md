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
| `CoverageResult` | `models/decision.py` | coverage rules (`vericlaim.contract.assess_coverage`, Task 05) | adjudicator |
| `Decision`, `ExplanationStatement` | `models/decision.py` | blind adjudicator (`vericlaim.adjudicator`, Task 06) | outputs, UI, evaluation |
| `CitationProblem`, `RejectedDecision` | `models/decision.py` | citation validator (`vericlaim.citations`, Task 06) | `decision.rejected.json`, UI |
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

## Evidence id naming

Pattern enforced by the schema: `^ev-[a-z0-9-]+$`. Convention: one fact per id,
`ev-<source>-<subject>[-<qualifier>]`, as in
`data/sample-claim/expected-evidence-store.json`. The ids below are the ones the
agents actually emit (Task 03) and contract analysis (Task 05); image ids are reserved for a later task.

| Id | Fact | Agent |
| --- | --- | --- |
| `ev-form-incident-date` / `-incident-type` / `-description` | claim form fields | form/policy |
| `ev-form-declared-amount` | declared estimated amount | form/policy |
| `ev-form-incident-location` / `-declared-at` / `-reported-by` | optional form fields, only when present | form/policy |
| `ev-form-missing-<item>` | required item absent (`repair-estimate`, `damage-photo`, `description`, `incident-type`) | form/policy |
| `ev-policy-reference` / `-product` / `-effective-from` / `-effective-to` / `-coverage` / `-deductible` | policy facts | form/policy |
| `ev-policy-missing-effective-period` | policy dates unavailable (embedded policy only) | form/policy |
| `ev-form-policy-deductible` | claimant-stated deductible that contradicts the registry | form/policy |
| `ev-pdf-document[-d<n>]` | what the n-th document is, or why it could not be read | document |
| `ev-pdf-estimate-<field>[-d<n>][-v<k>]` | estimate field: `amount`, `date`, `zones`, `reference`, `vehicle` | document |
| `ev-image-<view>-damage` / `ev-image-<view>-clear` | damage seen (or not) in one view | image (later) |
| `ev-contract-c-0x` | an applicable contract clause, with its exact text | contract analysis (Task 05) |

`-d<n>` marks the n-th usable document (n > 1); `-v<k>` the k-th distinct value
of a field inside one document (k > 1). Facts that judge the claim (e.g. "policy
active on the incident date") are not extracted facts: coverage rules derive them.

Open point: the team fixture on `team-vericlaim`
(`data/team-fixtures/clm-syn-001-evidence.json`) uses coarser ids
(`ev-form-incident`, `ev-pdf-estimate`, `ev-contract-policy`) that hold two facts
each. It validates against the models, but must be renamed to this convention.

## Extraction agents (`vericlaim.agents`)

```python
from vericlaim.agents import document, form_policy

evidences = form_policy.run(intake) + document.run(intake)  # both: run(IntakeResult) -> list[Evidence]
```

- Both raise `IntakeNotProcessableError` when `intake.can_proceed` is false.
- Ids never collide between the two agents (`ev-form-*`/`ev-policy-*` vs `ev-pdf-*`).
- Confidence (PDF 8-C): 1.0 for form and policy-registry facts and for certain
  absences (`status: missing`); 0.99 for regex matches on labelled fields; 0.0
  with `status: extraction_failed` and a `reason` when extraction fails. Facts read
  through OCR take the mean Tesseract confidence, capped at 0.99, and
  `status: low_quality` below 0.6.
- A failed required estimate field keeps its normal id (e.g. `ev-pdf-estimate-date`)
  with `status: extraction_failed`; always check `Evidence.status` before using a value.
- Sources: form facts point into the original claim JSON
  (`data/synthetic-dataset/claims.json#/0/incident/date`); policy facts to
  `policy-registry#<policy_id>/<field>`; document facts to the attachment path as
  written in the claim plus the label (`repair-estimate.txt#Montant total TTC`,
  `estimate.pdf#page=1&field=Montant total TTC`).
- Text: `.txt` decoded as UTF-8, then CP1252; `.pdf` via PyMuPDF. No LLM.
- OCR fallback (Task 03.1): a PDF page with fewer than `VERICLAIM_OCR_MIN_CHARS`
  (default 20) characters of digital text is rendered at 300 dpi and read with
  Tesseract (`VERICLAIM_OCR_LANG`, default `fra+eng`; executable from
  `TESSERACT_CMD` or `PATH`). OCR never runs when digital text is usable, nor on
  `.txt` or image attachments. Ids do not change; the evidences add
  `extraction_method` (`pymupdf`, `ocr:tesseract`, `pymupdf+ocr:tesseract`),
  `ocr_pages`, `ocr_confidence`, and `ocr_warning` when OCR failed on a page but
  other pages had text. A scanned PDF that OCR cannot read (Tesseract missing,
  error, nothing recognised) gives `ev-pdf-document` with
  `status: extraction_failed` and the reason; nothing is guessed.
- The document agent checks the content: a document without an estimate title
  or labelled estimate field yields only `ev-pdf-document` with
  `document_type: unknown` and `status: extraction_failed`.
- Agents do not judge contradictions: two different values are two evidences.

## Orchestrator (`vericlaim.pipeline`, Tasks 04 and 09)

```python
from vericlaim.pipeline import Orchestrator, save_results

pipeline = Orchestrator.full()  # full pipeline (Task 09); Orchestrator() stops at the store (Task 04)
results = pipeline.process_file("data/synthetic-dataset/claims.json")  # one ProcessingResult per claim
result = pipeline.process_claim(raw_dict, base_dir=upload_dir)        # or an IntakeResult
store = result.evidence_store  # validated EvidenceStore (assessed when analysis ran), or None
decision = result.decision     # validated Decision, or None (see decision_status)
save_results(results, "runs")  # runs/<claim_id>/evidence-store.json + result.json + decision.json
```

CLI: `python -m vericlaim.pipeline <claims.json> [--policies FILE] [--allowed-root DIR] [--runs-dir DIR]
[--no-save] [--extract-only [--contract]] [-v]`. The full pipeline is the default; `--extract-only`
gives the Task 04 output. Deterministic and offline: no LLM, no network.

**Full pipeline (Task 09).** `Orchestrator.full()` adds the image agent
(`image_analysis`), contract analysis (`contract_analysis`) and, with
`analysis=True`, four steps on the validated store: `consistency_audit`,
`fraud_scoring` (the store's blocks are replaced, `analysis_complete: true`),
`adjudication` (blind adjudicator) and `citation_validation`.

- `decision_status`: `decided` (validated decision in `result.decision`,
  written to `decision.json`), `citation_invalid` (`result.rejected_decision`,
  written to `decision.rejected.json`, error state `citation_invalid`),
  `refused` (the adjudicator refused the store), `not_run` (analysis off,
  invalid input, no valid store, or an assessment step failed).
- A failing analysis step is recorded (`failed`, error, status `partial`) and
  the later steps are `skipped`; the extracted evidence is kept. If consistency
  or fraud fails, the store stays provisional and nothing is decided.
- `error_states` add `needs_human_review` (decision routed to review) and
  `citation_invalid`; extraction states are carried into the decision.
- Saving never leaves an older output beside a new one: a run without a
  decision removes earlier `decision*.json` files.
- `results/example-decision.json` is CLM-SYN-001's decision from the pipeline;
  `tests/test_cases.py` fails if it drifts.

- Steps, in order: `claim_loading` (file entry only), `intake`,
  `form_policy_extraction`, `document_extraction`, `image_analysis`,
  `evidence_collection`, `store_assembly`, `model_validation`,
  `schema_validation`, then `output_persistence` when saved. Each has a status
  (`ok` / `failed` / `skipped`), a duration and a message.
- `image_analysis` is `skipped: image agent not implemented` unless an image
  `Extractor` is passed as `image_extractor` (`Orchestrator.full()` does); no image evidence is invented.
- `processing_status`: `completed` (store valid; the claim may still have gaps),
  `partial` (store valid but an extraction step failed; other evidence kept),
  `invalid_input` (intake rejected the claim; nothing extracted), `store_invalid`
  (the store broke the model or schema; kept only as `rejected_store` for
  diagnosis, never passed on), `failed` (unexpected error, e.g. intake crashed).
- **Provisional blocks.** Until fraud and consistency run (extract-only mode), every store has
  `fraud = {score: 0.0, signals: ["not_assessed: fraud aggregator not run"]}` and
  `consistency = {status: "ambiguous", issues: ["not_assessed: consistency analysis not run"]}`,
  and the result says `analysis_complete: false`. The 0.0 is a schema placeholder,
  not a low-risk score. `is_provisional(store)` detects them; the adjudicator
  must not decide on a provisional store.
- `missing_information` lists required items not usably provided: intake's
  `missing`, plus a required estimate that the document agent rejected or could
  not read (`repair_estimate`) or whose required field failed
  (`repair_estimate.amount` / `.date` / `.zones`). It never creates evidence.
- `warnings` keep intake warnings, `extraction_failed` / `low_quality` evidences,
  OCR warnings and the skipped image step; `errors` keep step failures and
  validation errors; `error_states` use the ARCHITECTURE.md names.
- Extractors are injectable (`Extractor(name, run)`), as is the intake service.
- In extract-only mode, contract analysis is opt-in:
  `Orchestrator(contract_analyzer=ContractAnalyzer.default())` or `--extract-only --contract`
  adds a `contract_analysis` step after validation (see below).

## Perturbations (`vericlaim.perturb`, issue #6)

```python
from vericlaim.perturb import Perturbation, perturb_claim

run = perturb_claim(raw_claim, base_dir, Perturbation(swap_estimate="backdated"),
                    orchestrator=lambda root: Orchestrator.full(allowed_root=root))
run.baseline, run.perturbed  # ProcessingResult each; run.applied lists what changed
kept, lost = run.kept_evidence()  # form/policy evidences of the baseline still in the perturbed store
```

CLI: `python -m vericlaim perturb <claim id | claim file> [--claims FILE] [--policies FILE]
[--allowed-root DIR] [--drop estimate|photo]... [--shift-date +Nd|-Nd|ISO] [--corrupt estimate|photo]...
[--swap-estimate backdated|normal] [--swap-image front-bumper|left-side|rear-view]
[--inject-fake-citation [fabricated|irrelevant]] [--runs-dir DIR] [--no-save] [--json OUT]`.

- Attachments are copied into a temporary workspace (only from inside `allowed_root`); the
  originals are never modified. Order: drop, swap, corrupt, shift, then citation injection.
- `corrupt` writes a truncated PDF (estimate) or malformed SVG (photo): `extraction_failed`.
- `inject_citation` adds `ev-fake-999` (fabricated) or an uncited real id, preferably
  `ev-form-reported-by` (irrelevant), to the decision and re-runs the citation validator: the result
  becomes `citation_invalid` with the `RejectedDecision` and a failed `citation_injection` step.
- Outputs: `<runs>/perturb/<claim_id>/baseline/` and `.../perturbed/` (same files as the pipeline).

| Flag on CLM-SYN-001 | Perturbed decision | Error states |
| --- | --- | --- |
| `--swap-estimate backdated`, `--shift-date +8d` | undetermined / fraud_review (C-04) | needs_human_review |
| `--shift-date 2025-06-01` | not_covered / automatic (C-01) | (none) |
| `--drop estimate`, `--drop photo` | undetermined / human_review / unknown (C-03) | needs_human_review |
| `--corrupt estimate`, `--corrupt photo` | undetermined / human_review / unknown | extraction_failed, needs_human_review |
| `--swap-image front-bumper` | undetermined / human_review | needs_human_review |
| `--inject-fake-citation [irrelevant]` | rejected | citation_invalid |

## Contract analysis (`vericlaim.contract`, Task 05)

```python
from vericlaim.contract import ContractAnalyzer, assess_coverage

coverage = assess_coverage(store)                      # CoverageResult, from the store only
analyzer = ContractAnalyzer.default()                  # real contract + hybrid retriever (cached)
enriched, analysis = analyzer.apply(store)             # new store + ev-contract-c-0x evidences
```

CLI: `python -m vericlaim.contract [claims.json] [--top-k 3] [--bm25-only] [--json OUT]`
evaluates clause selection and retrieval against `expected-results.json`.

- **Clauses:** `data/synthetic-dataset/contracts/auto-policy-synthetic.md` is split on
  `## Clause C-xx - Title`; one unit per whole clause, text kept verbatim.
  `source_ref`: `<contract path>#clause-c-0x`.
- **Rules decide, retrieval cites.** Coverage rules read only the EvidenceStore (blind) and
  never the claim id:
  - C-01 for a collision claim (governing guarantee `collision_damage`, policy dates,
    also when it fails: outside the dates or guarantee absent);
  - C-02 when the incident type is `mechanical_failure` (`exclusion_applies`);
  - C-03 when a required item is missing (`ev-form-missing-description` /
    `-damage-photo` / `-repair-estimate`) or a document gave no readable estimate amount;
  - C-05 when the contract side allows cover (guarantee present, within dates, not excluded)
    and a deductible is known; the adjudicator still decides acceptance;
  - C-04 (fraud review) is **not** decided here: it needs fraud and consistency results.
    Later steps add it with `clause_evidence(index, "C-04", reason, evidence_ids)`.
  - A policy only named on the claim form (not in the registry) gives `policy_found: false`
    and an unknown period; an unknown incident type gives `guarantee_present: null`. These are
    noted in `CoverageResult.notes`, never guessed.
- **Contract evidence:** `ev-contract-c-0x`, `source_type: contract`, confidence 1.0,
  `claim` = clause id, title and exact text; attributes `clause_id`, `title`, `text`,
  `applies_because`, `basis_evidence_ids`, `retrieval` (`purpose`, `query`, `mode`, `top_k`,
  `rank`, `score`; `rank: null` when retrieval missed it). Appended after the extraction
  evidences; fraud and consistency blocks are left untouched (still provisional).
- **Retrieval:** BM25 (`rank_bm25`) + dense (`BAAI/bge-small-en-v1.5`, sentence-transformers,
  CPU, NumPy matrix) fused by reciprocal-rank fusion (k = 60); fused ties broken by dense score,
  then BM25 score, then clause order. Queries are built from store facts (incident type +
  description, missing items, deductible). Model from `VERICLAIM_EMBEDDING_MODEL`
  (`none` = BM25 only); loaded from the local cache first, downloaded once otherwise.
- **Warnings:** `retrieval_bm25_only` (dense unavailable or disabled, with the reason) and
  `clause_not_retrieved` (a rule-selected clause outside the top k: still cited).

## Decision record

`Decision` is a superset of the example in `RESULTS_EXPECTATIONS.md`:

- `decision`: covered / not_covered / undetermined (repo labels);
- `outcome`: covered / not_covered / human_review (organizer email wording);
- `route`: automatic / human_review / fraud_review;
- `fraud_risk`: low / medium / high / unknown (unknown when required evidence is missing);
- `citations`: evidence ids (`ev-...`) and clause ids (`C-01`...);
- `review_reason`: missing_evidence / fraud_signals / low_confidence / contradiction / invalid_input;
- `error_states`: the five states from `ARCHITECTURE.md`;
- `explanation`: the text of `reasoning`, the structured explanation, one
  `{statement, kind, cites}` per reason (`ExplanationStatement`).

Coherence enforced by the model: `needs_human_review` is true exactly when
`route != automatic`; an `undetermined` decision is always routed to review;
`outcome` follows from decision and route; `eligible_amount_eur` is only set on
a covered decision. Citation ids are format-checked here; checking that they
exist and support the decision is the citation validator's job (below).

## Blind adjudicator (`vericlaim.adjudicator`, Task 06)

```python
from vericlaim.adjudicator import decide
from vericlaim.pipeline import save_decision

outcome = decide(store, error_states=result.error_states)  # store: fraud + consistency assessed
save_decision(outcome.record(), run_dir)  # decision.json, or decision.rejected.json (citation_invalid)
```

- **Blind:** `adjudicate(store)` is a pure function of the EvidenceStore. The
  module imports no file or network library; tests check this, and check the
  decision is unchanged with the attachments deleted and with `open` /
  `Path.read_*` / sockets patched to raise. It never branches on the claim id.
- **Precedence** (first match wins):
  1. `invalid_input` from intake, or a provisional store (`is_provisional`):
     raises `AdjudicationRefused` / `ProvisionalStoreError`, no decision;
  2. exclusion (C-02): `not_covered`, `automatic`, fraud risk `low`;
  3. outside the policy period, or the required guarantee absent (C-01):
     `not_covered`, `automatic`;
  4. required evidence missing or unreadable (C-03): `undetermined`,
     `human_review`, fraud risk `unknown`;
  5. fraud score >= 0.60, or any material consistency issue (C-04, e.g. a
     backdated estimate at 0.35): `undetermined`, `fraud_review`;
  6. fraud `medium`, a minor issue (`ambiguous`), a key fact with confidence
     < 0.70 or `low_quality` (OCR), or a coverage condition the store cannot
     establish (policy not in the registry, unknown incident type, conflicting
     estimate amounts...): `undetermined`, `human_review`;
  7. `covered`, `automatic`, `eligible_amount_eur = max(0, estimate - deductible)`.
- **Inputs read:** the evidences (through the Task 05 coverage rules), the fraud
  score (bands from `vericlaim.fraud`: low < 0.30 <= medium < 0.60 <= high) and
  the parsed lines of the `fraud.signals` / `consistency.issues` blocks. An
  unreadable block is refused rather than guessed.
- **`confidence`:** the lowest confidence among the cited store evidences.
- **`review_reason`** (rule 6, several triggers): fraud_signals >
  missing_evidence > contradiction > low_confidence.

## Citation validator (`vericlaim.citations`, Task 06)

`validate_citations(decision, store, contract_clauses=None)` returns a
`CitationReport`; `check_decision` turns a failing decision into a
`RejectedDecision` (`error_state: citation_invalid`, with every problem).

| Problem | Meaning |
| --- | --- |
| `unknown_evidence` | an `ev-*` id absent from the store (`ev-fake-999`) |
| `unknown_clause` | a clause id not in the contract (default: the rules' C-01..C-05 plus `ev-contract-*` clauses in the store) |
| `irrelevant` | a real id that does not support its statement's kind |
| `missing_support` | a statement lacks a citation its kind requires |
| `contradicted` | the cited facts do not show what the statement or decision says |
| `not_explained` | a decision citation that no statement uses (an injected real id) |
| `not_listed` | a statement citation missing from `citations` |
| `incomplete_decision` | e.g. a covered decision without an `amount` statement |

Typed support per statement kind (required citations; anything else must be relevant to the kind):

| Kind | Must cite |
| --- | --- |
| `coverage` | C-01, incident date, policy effective-from and -to (dates must agree with the decision) |
| `guarantee` | C-01, incident type, policy coverage (the guarantee must be absent) |
| `exclusion` | C-02, incident type (the type must be excluded) |
| `evidence_gap` | C-03 and >= 1 missing / unreadable evidence |
| `chronology` | C-04, incident date, estimate date (the estimate must predate the incident) |
| `discrepancy` | C-04 and ids recorded together in one consistency issue or fraud signal |
| `fraud_risk` | C-04 and >= 1 id named by a fraud signal |
| `ambiguity` | ids recorded together in one consistency issue |
| `low_confidence` | >= 1 evidence with confidence < 0.70 or `low_quality` |
| `unverified` | >= 1 policy / incident / estimate fact documenting the gap |
| `amount` | C-05, estimate amount, policy deductible (eligible = estimate - deductible) |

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
