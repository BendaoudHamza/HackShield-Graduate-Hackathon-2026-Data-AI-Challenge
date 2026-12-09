# Shared contracts

**Version v1.1, 2026-12-09.** v1.1 adds section 13 (the web layer) and moves `checks.py` and `retrieve.py` to the extraction owner. Decided by Aymane; Achraf confirms at step 0 (the roadmap page has the confirm checklist). After confirmation, change anything here only with the rule in section 12. Source of truth for every copy of this contract (the guide page, the roadmap page, the handbook): this file.

Sources: `contracts/evidence-store.schema.json`, `data/synthetic-dataset/expected-results.json`, `RESULTS_EXPECTATIONS.md`, `ARCHITECTURE.md`, `EVALUATOR_GUIDE.md`, `data/sample-claim/` (all official). **Official** = copied from the starter. **Ours** = a team choice, labelled as such; the starter does not define it.

## 1. EvidenceStore (official)

Required: `claim_id` (string), `domain` (`"auto"`), `evidences[]`, `fraud`, `consistency`.

| Field | Rule |
| --- | --- |
| `evidences[].evidence_id` | matches `^ev-[a-z0-9-]+$`; unique in the store (ours) |
| `evidences[].source_type` | `form` / `image` / `pdf` / `audio` / `contract` |
| `evidences[].claim` | the statement the evidence supports (string; free text, never parsed by the rules) |
| `evidences[].confidence` | number 0..1 |
| `evidences[].source_ref`, `attributes` | optional (string, object); we always fill both |
| `fraud.score` | number 0..1 |
| `fraud.signals` | array of strings |
| `consistency.status` | `consistent` / `ambiguous` / `inconsistent` |
| `consistency.issues` | array of strings |

Unknown fields are rejected (ours). The decision rules read only `attributes`, never the free-text `claim`.

## 2. Claim intake and classification (ours, except where noted)

Intake accepts both starter shapes and produces one internal `Claim`:

| Internal field | `data/synthetic-dataset/claims.json` | `data/sample-claim/claim.json` |
| --- | --- | --- |
| `claim_id` | `claim_id` | `claim_id` |
| `incident.date / type / description` | `incident.*` | `incident.date`, `incident.description`; no `type` (default `collision` is NOT assumed: type is `unknown` and goes to human review) |
| `declared_amount_eur` | top-level `estimated_amount_eur` | `incident.estimated_amount_eur` |
| `policy` | looked up in `policies.json` by `policy_id` | embedded `policy` (id `POL-SYN-001` is not in `policies.json`); `coverage` string `"dommages collision"` maps to `["collision_damage"]`; no dates, so the date rule is skipped and noted |
| `attachments[]` | list of relative paths | list of `{type, path}`; the estimate is typed `pdf` but is a `.txt` |

- Paths resolve relative to the claim file and must stay inside an allowed root: the data folder, or `runs/<claim_id>/uploads` for web claims. File type is detected from content, not from the extension or the declared type; both are kept.
- **Validation (error `invalid_input`):** missing `claim_id`, unreadable or non-JSON claim, missing incident date, missing policy, an attachment outside the data folder or of an unsupported type. A missing attachment is NOT invalid input: it becomes a `MISSING_*` finding (section 5).
- **Classification** (`ARCHITECTURE.md:7` has a Classification step): `incident.type` `collision` -> `collision_damage`; `mechanical_failure` -> `mechanical`; any other value -> `other`.
- **Required evidence for an automatic decision (ours; the starter says only "an important piece is missing", `RESULTS_EXPECTATIONS.md:33`):** an incident description, damage evidence (at least one usable image), and a repair estimate.

## 3. Extraction output and evidence ids (ours, ids partly official)

Each extractor returns `list[Evidence]`. Ids follow `ev-<source>-<subject>`; the ones marked official appear in the starter examples.

| Evidence id | source_type | `attributes` keys | Notes |
| --- | --- | --- | --- |
| `ev-form-incident-date` (official) | form | `field`="incident.date", `value`="2026-11-17" | `source_ref` `claims.json#/<claim_id>/incident/date` |
| `ev-form-incident-type` | form | `field`="incident.type", `value` | drives classification |
| `ev-form-incident-description` | form | `field`="incident.description", `value` | required evidence |
| `ev-form-declared-amount` | form | `field`="estimated_amount_eur", `value`=1850 | compared with the estimate |
| `ev-pdf-estimate-amount` (official) | pdf | `amount_eur`=1850, `currency`="EUR" | `source_ref` `repair-estimate.txt#Montant total TTC` |
| `ev-pdf-estimate-date` | pdf | `date`="2026-11-18" | `repair-estimate.txt#Date du devis` |
| `ev-pdf-estimate-zone` | pdf | `zone`="aile avant gauche et portiere avant gauche" | `repair-estimate.txt#Zone` |
| `ev-image-<view>-damage` / `ev-image-<view>-clear` (official pattern) | image | `view`, `damage_detected` (bool), `bbox` ([x,y,w,h] in pixels or null), `area_ratio` (0..1), `method`="pixel-threshold" | `<view>` from the file name (`left-side`, `front-bumper`, `rear-view`); found from rendered pixels, never from the text inside the SVG |
| `ev-policy-coverage` | contract | `policy_id`, `coverage` (list) | built by the store step from the policy |
| `ev-policy-collision-coverage` (official) | contract | `policy_id` | only when the coverage list has `collision_damage` |
| `ev-policy-deductible` | contract | `deductible_eur` | |
| `ev-policy-dates` | contract | `effective_from`, `effective_to` | omitted when the policy has no dates |

- `confidence`: 1.0 for exact text fields; measured value for pixel findings.
- **Error record:** an unreadable or failed input becomes an evidence record with id `ev-error-<file-stem>`, `confidence` 0, and `attributes` {`error_state` (`low_quality` | `extraction_failed` | `invalid_input`), `file`, `detail`}. It is never dropped and can never be cited (section 10).
- **Missing attachment:** no record; the intake and checks steps add a `MISSING_*` finding.
- The demo claim `CLM-DEMO-001` has three images; its expected store (`data/sample-claim/expected-evidence-store.json`) is a parity target for extraction (ids and key attributes), not a decision label.

## 3b. Provenance (starter convention, by example in `data/sample-claim/expected-evidence-store.json`)

`source_ref` = `<file name>#<location>` (page, region or field name), as in the sample: `claim.json#/incident/date`, `repair-estimate.txt#Montant total TTC`, `damage-left-side.svg#left-door`. Evidence ids follow `ev-<source>-<subject>` (`ev-form-incident-date`, `ev-pdf-estimate-amount`, `ev-image-left-side-damage`, `ev-policy-collision-coverage`); the `RESULTS_EXPECTATIONS.md` example reuses the first two. Policy facts enter the store as `source_type: contract` evidence. The `.txt` estimate is typed `pdf`. An image finding of "no notable damage" is still evidence. Missing key evidence leaves fraud risk `unknown` (SYN-002). Put the extraction method and any uncertainty note in `attributes` (for example `method`, `note`). Do not add new top-level fields.


## 4. Citation references (official forms, our rules)

- Evidence citation: an `evidence_id` that exists in the store and is not an error record.
- Policy citation: a clause id from the supplied contract (`C-01`..`C-05` in `data/synthetic-dataset/contracts/auto-policy-synthetic.md`).
- A decision with any invalid citation is never emitted (section 10).

## 5. Findings: the single place where contradictions are detected (ours)

Owner: `checks.py` (extraction owner; moved from the core owner in v1.1). Consistency and fraud scoring both consume the findings; nobody recomputes them.

`Finding` = `{code, kind, message, evidence_ids, affects_payment}`.

| Code | kind | Raised when | evidence_ids |
| --- | --- | --- | --- |
| `DATE_ORDER` | contradiction | estimate date is earlier than the incident date | `ev-pdf-estimate-date`, `ev-form-incident-date` |
| `AMOUNT_MISMATCH` | contradiction | declared amount differs from the estimate amount by more than 10% of the estimate (tolerance is ours; tune on our own cases) | `ev-form-declared-amount`, `ev-pdf-estimate-amount` |
| `MISSING_DESCRIPTION`, `MISSING_IMAGE`, `MISSING_ESTIMATE` | missing | the required item has no usable evidence (absent file, or only an error record) | the error record id if any |
| `OUT_OF_POLICY_DATES` | condition | incident date outside `effective_from..effective_to` (skipped when the policy has no dates) | `ev-form-incident-date`, `ev-policy-dates` |

- `affects_payment` is true only for contradictions on a `collision_damage` claim (the estimate is the payment basis there). For a `mechanical` or `other` claim the checks still run and the findings still appear in `consistency.issues`, but `affects_payment` is false. Reason: C-02 settles an excluded claim before any amount is payable (our choice; the starter documents neither the mismatches in CLM-SYN-004 nor how to treat them).
- Consistency mapping: `inconsistent` if any contradiction finding exists; else `ambiguous` if any missing or condition finding exists; else `consistent`. `consistency.issues` holds one string per finding: `CODE: message [ev-id, ev-id]`.

## 6. Coverage decision and routing (official vocabulary)

### 6a. Coverage decision

`coverage_decision`: `covered` / `not_covered` / `undetermined` (from `expected-results.json`). The email wording "human review" is a routing, not a coverage value.

### 6b. Routing decision (official vocabulary)

`route`: `automatic` / `human_review` / `fraud_review`. Fraud review is a routing, never a refusal.

## 7. Clause retrieval, the RAG step (ours; `BRIEF.md:27` "RAG contractuel avec citations")

Owner: `retrieve.py` (extraction owner; moved from the core owner in v1.1). Retrieval proposes candidate clauses with their exact text; the deterministic adjudicator chooses which clause applies. Retrieval never decides coverage.

1. **Chunk** the contract on its headings (`## Clause C-xx - Title`), written generically so a different contract file with the same heading shape still parses. Each chunk keeps `clause_id`, `title`, exact `text`, `source_ref` = `<file>:<line>`.
2. **Query** is built from structured evidence, not free text: classification category (alias table: `mechanical` -> "mechanical failure", `collision_damage` -> "collision damage") plus words for the finding kinds (missing -> "evidence", contradiction -> "contradictions", payable -> "deductible").
3. **Rank** with BM25 (`rank_bm25`, named in the project description) over the chunks.
4. **Rule path (guaranteed):** a fixed table maps situations to required clauses: `mechanical` -> C-02; any missing finding -> C-03; any payment-affecting contradiction -> C-04 (and C-01); covered -> C-01 and C-05.
5. **Output:** `ClauseHit` = `{clause_id, text, source_ref, score, source}` with `source` = `rule` or `bm25`. The adjudicator cites only clauses the rule path requires; BM25 hits are shown as supporting context.
6. **Measured, not assumed:** the eval harness reports how often the BM25 top 3 contains the rule-required clause. Expected weak spot: "Engine failure" shares no word with "Mechanical failure", so lexical search alone can miss C-02. We report it as a limitation.
7. **Baseline and experiment:** the baseline is BM25 plus the rule path and downloads no model. Dense embeddings (`BAAI/bge-large-en-v1.5`) and a reranker (`BAAI/bge-reranker-v2-m3`), both named in the project description, are the gated experiment X2 on the roadmap: opt-in, measured against the baseline on the same cases, never required.
8. **Not possible:** C-04 mentions "available history"; the starter provides no claim history, so history checks are out of scope (limitation).

## 8. Fraud scoring (ours; strings in the store are official)

Owner: `fraud.py` plus `src/vericlaim/config/fraud_weights.json` (fraud owner). Reads only the store and the findings; deterministic.

- A signal is one string: `CODE: reason [ev-id, ev-id] (rule)`. One signal per contradiction finding with `affects_payment` true. Missing, condition and non-payment findings add no signal and no score.
- `fraud.score` = sum of weights, capped at 1.0. Starting weights (our guess, tune on our own extra cases, never on the four official ones): `DATE_ORDER` 0.5, `AMOUNT_MISMATCH` 0.4.
- Review threshold 0.4. **Invariant, covered by a test:** every payment-affecting contradiction code has weight >= the review threshold, so the score and the C-04 routing never disagree.
- A signal is a risk indicator, never proof. Missing information alone never raises the score (C-03).
- `fraud_risk` label (computed in the decision step, not here): `unknown` when required evidence is missing or unusable and the claim is not excluded; `high` when the score is >= 0.4; otherwise `low`. The starter's examples (`fraud_score` 0.12 in `RESULTS_EXPECTATIONS.md`) are illustrative.

## 9. Decision rules (ours; the starter fixes only the outcome values and the clause texts)

Fixed by the starter: `coverage_decision` / `route` values (`expected-results.json`), error states (`ARCHITECTURE.md:40-44`), the five clause texts, the four expected outcomes (`EVALUATOR_GUIDE.md:23-26`, `RESULTS_EXPECTATIONS.md:32-35`), and "no automatic accusation of fraud" (`RESULTS_EXPECTATIONS.md:34, :73`).

Rules, first match wins. "Refused" means `not_covered`. Automatic refusal happens only on an explicit exclusion or a missing cover, never on missing or contradictory information.

| # | Condition | coverage_decision | route | Cites |
| --- | --- | --- | --- | --- |
| R1 | invalid input | `undetermined` | `human_review` | `error_state` = `invalid_input`; no clause |
| R2 | category `mechanical`, or the policy has no `collision_damage` cover | `not_covered` | `automatic` | `mechanical`: C-02 and `ev-policy-coverage`; collision with no cover: C-01 and `ev-policy-coverage` (our choice; no official case) |
| R3 | category `other` (theft, glass, ...) | `undetermined` | `human_review` | none apply in the supplied contract |
| R4 | a required evidence item is missing or unusable | `undetermined` | `human_review` | C-03 |
| R5 | a payment-affecting contradiction finding | `undetermined` | `fraud_review` | C-01 and C-04 (see below) |
| R6 | incident outside the policy dates | `undetermined` | `human_review` | C-01 (our choice; alternative is an automatic refusal citing C-01; not chosen because no official case covers it) |
| R7 | otherwise | `covered` | `automatic` | C-01 and C-05 |

- `eligible_amount_eur` = max(0, estimate amount - deductible) for `covered`; 0 otherwise. SYN-001: 1850 - 300 = 1550.
- SYN-003 citations: `EVALUATOR_GUIDE.md:25` lists C-04; `expected-results.json` requires C-01 and C-04. We cite both, with C-01 as the unresolved coverage condition (compatibility choice, not an organizer instruction).
- `confidence` = lowest confidence among the cited evidence records; 0.0 when no evidence is cited (the starter requires the field but does not define it).
- Checked once with a throwaway script (not in the repo) on the four official cases: R7, R4, R5, R2 respectively; all four match `expected-results.json`. Extra cases of our own (a collision with a pre-dated estimate; a mechanical claim with mismatches; an incident after the policy end) are for the eval harness.

## 10. Citation validation (ours; `README.md:50-51`, `EVALUATOR_GUIDE.md:30-40`)

The project description names a "three-level citation validator" without defining it. Our three levels, in `validate.py`:

1. **Exists:** every cited `ev-*` is in the store and is not an error record; every cited clause id is in the contract file.
2. **Quotes:** any quoted text in the explanation is an exact substring of the cited evidence `claim` or of the clause text.
3. **Fits the decision:** the citation set matches the outcome: `covered` cites C-01, C-05, estimate and form evidence; `not_covered` cites C-02 (or C-01 with the policy evidence); a missing-evidence route cites C-03; `fraud_review` cites C-04 and the evidence ids of each contradiction finding.

A failing decision is never emitted. It becomes `citation_invalid`, route `human_review`, and the rejection is appended to `runs/<claim_id>/rejections.jsonl` (README: invalid output must be rejected explicitly and stay observable). There is no regeneration step because no model is involved; a failure here is a bug and a failing test.

Blind arbiter: `adjudicate(store, clauses, fraud)` receives only validated store content. The test required by `ARCHITECTURE.md:36` runs it with the raw files made unavailable and expects the same result.

## 11. Final result (starter example; we emit both name families)

From `RESULTS_EXPECTATIONS.md:9-24`. Fields: `claim_id`, `decision` and `coverage_decision` (same value), `route`, `fraud_score`, `fraud_risk`, `fraud_signals`, `eligible_amount_eur`, `citations` (evidence ids and clause ids), `confidence`, `needs_human_review` (route is not `automatic`), `explanation`, `error_state` (null unless set), and for non-automatic routes a `review_packet` {`reasons`, `findings`, `signals`, `missing`}.
- The explanation states facts and next steps; it never accuses anyone of fraud.
- Files: `runs/<claim_id>/` (ignored by Git) holds the store, the decision, timings and rejections; `results/` (committed) holds `example-decision.json`, per-case decisions and the metrics.
- Draft letter (`README.md:3`, `ARCHITECTURE.md` "Lettre de sortie", `BRIEF.md` "si possible"): optional, a fixed template per outcome filled from the decision; stretch task.

## 12. Module interfaces, ownership and the change rule

Python 3.12, typed, Pydantic models in `src/vericlaim/models.py` (core owner). Signatures are the contract:

| Module | Signature | Owner |
| --- | --- | --- |
| `intake.py` | `load_claim(path: Path, claim_id: str \| None = None) -> Claim`; `classify(claim: Claim) -> Classification` | core |
| `extract/form.py` | `extract_form(claim: Claim) -> list[Evidence]` | extraction |
| `extract/estimate.py` | `extract_estimate(path: Path) -> list[Evidence]` | extraction |
| `extract/image.py` | `extract_image(path: Path) -> list[Evidence]` | extraction |
| `store.py` | `build_store(claim: Claim, evidences: list[Evidence]) -> EvidenceStore`; `validate_store(store) -> None` (raises `StoreInvalid`) | core |
| `checks.py` | `run_checks(store: EvidenceStore, classification: Classification) -> list[Finding]` | extraction |
| `retrieve.py` | `retrieve_clauses(store, findings, contract: Path) -> list[ClauseHit]` | extraction |
| `fraud.py` | `score_fraud(store: EvidenceStore, findings: list[Finding]) -> Fraud` | extraction |
| `adjudicate.py` | `adjudicate(store, classification, findings, clauses, fraud) -> Decision` | core |
| `validate.py` | `validate_decision(decision, store, contract: Path) -> None` (raises `CitationInvalid`) | core |
| `output.py`, `cli.py` | `run_claim(source: Path, claim_id: str) -> Result`; CLI `python -m vericlaim run <claims.json> [--claim CLM-SYN-001]` and `run-all` | core |
| `api/`, `repository.py` | `create_app() -> FastAPI`; `Repository`: `save_claim`, `get_claim`, `set_status`, `list_reviews`, `save_review` (section 13). The API calls `run_claim`; it holds no decision logic | core |
| `web/templates`, `web/static` | pages for the claimant portal, the agent portal and the metrics view (section 13) | core |
| `eval/` | `run_eval(cases_dir: Path) -> Metrics` (writes `results/metrics.json`, `results/metrics.md`) | extraction |

The pipeline runner (core) puts `findings` into `consistency` and `fraud` into the store before adjudication. A failure inside an extractor is caught by the runner and becomes an error record; a step never raises into the user.

**Who edits which files**
- Core owner (Aymane): `src/vericlaim/` except `extract/`, `checks.py`, `retrieve.py`, `fraud.py` and `config/`, including `api/`, `repository.py` and `web/`; `tests/` except extractor, checks, retrieval, fraud, failure and eval tests; `tests/fixtures/`; `pyproject.toml`, `uv.lock`; `.github/workflows/`; `README.md`; this file; `results/example-decision.json` and per-case decisions.
- Extraction owner (Achraf): `src/vericlaim/extract/`, `checks.py`, `retrieve.py`, `fraud.py`, `src/vericlaim/config/`, `tests/extract/`, `tests/test_checks.py`, `tests/test_retrieve.py`, `tests/test_fraud.py`, `tests/test_failures.py`, `eval/`, `results/metrics.*`.
- Never edited by either: `contracts/`, `data/`, and the starter's top-level documents.

**Handoff fixture:** the core owner writes `tests/fixtures/syn_001_store.json` by hand with the ids in section 3. The extraction owner's output for CLM-SYN-001 must reproduce the same ids and attributes.

**Change rule.** Anything in this file changes only through a pull request labelled `contract` that both developers approve, with the version bumped (v1.2, ...) and the affected tests updated in the same pull request. Adding a dependency also needs both. Contract copies elsewhere (pages, handbook) are updated after the merge; this file wins on any difference.

## 13. Web layer: API, storage, statuses and portals (ours; v1.1)

Sources: `README.md:69-71` and `ARCHITECTURE.md:46-48` (an API and a database are optional), the project description section 7 (customer portal, agent portal), `BRIEF.md:31` (a review portal and an evaluation dashboard are Advanced-level items), `EVALUATOR_GUIDE.md:15` (no API key, customer data or secret in the repository; the prototype starts on the project's synthetic data, or the team clearly explains its prerequisite), `DATASETS.md:72-75` (no claim of a real decision).

**Principle.** The API is a thin shell around `run_claim`. One pipeline serves the command line and the API. Our rule: the baseline path needs no keys, no accounts and no model downloads; every pretrained model or external service is opt-in and listed in the README with what it downloads.

**Stack.** Option J (default): FastAPI with Jinja templates, one toolchain. Option N: Next.js, TypeScript and Tailwind as a separate `frontend/` app, which adds Node 20 or newer, CORS limited to localhost and about 3.5 hours for the core owner. Chosen at step 0. New dependencies (`fastapi`, `uvicorn`, `jinja2`, `python-multipart`, `pypdf`) need both developers.

| Method | Path | Who | What |
| --- | --- | --- | --- |
| GET | `/health` | anyone | status and version |
| GET | `/api/policies` | claimant | policy ids for the form (the four synthetic policies) |
| POST | `/api/claims` | claimant | multipart: `policy_id`, `incident_date`, `incident_type`, `incident_description`, `declared_amount_eur`, up to 5 files. Returns 202 with `claim_id` and status `received` |
| GET | `/api/claims/{id}` | claimant, agent | status, and the result once decided. The claimant view hides fraud details |
| GET | `/api/claims/{id}/evidence-store` | agent | the validated EvidenceStore |
| GET | `/api/claims/{id}/files/{name}` | agent, claimant | a stored file; an SVG is served as a server-rendered PNG, never as SVG |
| GET | `/api/reviews` | agent | claims awaiting review, filter by route |
| POST | `/api/reviews/{id}/decision` | agent | `reviewer`, `outcome` (`approve_system`, `override_covered`, `override_not_covered`, `request_info`), `comment`. Creates a reviewer record; status becomes `reviewed` |
| GET | `/api/metrics` | anyone | `results/metrics.json` |

- **Statuses:** `received`, `processing`, `decided` (route `automatic`), `awaiting_review` (route `human_review` or `fraud_review`), `reviewed`, `error` (the run failed beyond what error records cover; it should not happen).
- **One error shape:** `{"error": {"code", "message", "claim_id"}}` with codes `invalid_upload` (400), `too_large` (413), `invalid_input` (422), `not_found` (404), `conflict` (409), `internal` (500).
- **Web claims:** the API writes `runs/<claim_id>/claim.json` in the `claims.json` shape, with attachments under `runs/<claim_id>/uploads`, and calls `run_claim` on it, so the pipeline sees the same input as the command line.
- **Uploads:** at most 5 files, 5 MB each, 15 MB in all. Type read from the bytes (svg, png, jpg, txt, pdf), never from the name or the declared type. Server-generated stored names; resolved paths stay inside the claim folder. An uploaded SVG is never shown as SVG (it can carry script); the portals show the server-rendered PNG. A raster photo gives an error record (`low_quality`, "raster photo: no detector") and rule R4 sends the claim to human review until the gated experiment X1 adds a detector.
- **Form validation:** ISO date not in the future, positive amount, required fields, checked in the browser and again on the server.
- **Storage:** `runs/vericlaim.sqlite3` (ignored by Git), standard-library `sqlite3`, WAL mode, one short connection per call, behind `repository.py` so a Supabase adapter (gated, X6) can replace it. Tables: `claims`, `reviews`. Every run also writes `runs/<claim_id>/trace.jsonl`, one timed line per step; Langfuse is an optional hook (gated, X7), off when its keys are empty.
- **Reviewer decision:** a separate record, never an overwrite of the system decision. The metrics keep measuring the system decision.
- **Visibility:** the claimant sees the status, the decision, the eligible amount and the cited clause text, and for a routed claim only that a person will review it. The agent also sees the evidence, the fraud signals, what is missing and the review packet.
- **Wording:** every page says "fictional data, prototype, not a real insurance decision". Routed claims read "routed to fraud review", never an accusation.
- **No real authentication.** A shared token from an environment variable is optional. State the limit in the report.

