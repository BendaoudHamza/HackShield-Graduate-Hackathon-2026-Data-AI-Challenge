# vericlaim.agents

> Status:
> - **implemented and tested**: `intake`, `classifier`, `form`, `document`, `contract` (`tests/test_agents_input.py`); `consistency`, `fraud` (`tests/test_agents_analysis.py`); `arbiter`, citation validator, guardrails, `writer` (`tests/test_agents_decision.py`);
> - **implemented and tested**: `image` (`tests/test_image_agent.py`). Without YOLO weights it reports `extraction_failed` and continues.

## Purpose

The agents of the pipeline. Each one has a narrow job and a typed contract. Specialists state facts and never decide: only the arbiter decides. The rules every agent follows are in [docs/integration-guide.md](../../../docs/integration-guide.md).

| Agent | File | Role | Output | LLM |
|---|---|---|---|---|
| intake | `intake.py` | parses the raw claim (sample or synthetic format), checks files and policy | `IntakeResult` (claim + errors) | no |
| classifier | `classifier.py` | role of each attachment; inventory and **absence** evidences | `ClassificationResult` | no |
| form | `form.py` | declared facts and policy terms | `ev-form-*`, `ev-policy-*` | no |
| document | `document.py` | amount, date, zones, reference of estimates and reports | `ev-pdf-*` | yes, grounded, regex fallback |
| contract | `contract.py` | runs RAG queries, stores the retrieved clauses | `ev-contract-c-XX` | no |
| image | `image.py` | YOLOv8-seg damage detection + image quality | `ev-image-*` | no |
| consistency | `consistency.py` | cross-source contradictions (reads evidences only) | `consistency` block + `Contradiction`s | no |
| fraud | `fraud.py` | weighted, explainable signals → noisy-OR score and risk level | `fraud` block + `FraudSignal`s | no |
| arbiter | `arbiter.py` | **blind** decision from the EvidenceStore only | `ArbiterResult` (`Decision`) | yes, rule-based reference and fallback |
| citation validator | `citations.py` | rejects invented ids, unknown or uncited clauses, wrong amounts | `CitationReport` | no |
| guardrails | `guardrails.py` | deterministic route overrides after the arbiter | `GuardrailResult` | no |
| writer | `writer.py` | French letter to the policyholder | `Letter` | optional, checked; template fallback |

## Inputs/Outputs

- `run_intake(raw, fmt, source_dir, policies)`, `load_sample_claim(dir)`, `load_synthetic_case(id, dir)` → `IntakeResult`
- `classify_attachments(claim)` → `ClassificationResult(files, output)`
- `await run_form_agent(claim)` → `AgentOutput`
- `await run_document_agent(files, llm=None)` → `AgentOutput`
- `await run_image_agent(files)` → `AgentOutput`. Weights default to `models/vehide-yolov8-seg.pt` at 640 px.
- `await run_contract_agent(queries, retriever=None)` → `AgentOutput`. Queries come from `claim_queries(claim)` + `finding_queries(evidences)` + `analysis_queries(status, risk)`.
- `await run_consistency_agent(evidences)` → `ConsistencyResult(assessment, contradictions, estimate_related)`
- `await run_fraud_agent(evidences, consistency)` → `FraudResult(assessment, risk, signals)`
- `rule_based_decision(store)` → `Decision` (deterministic reference)
- `await arbitrate(store, llm=None)` → `ArbiterResult(decision, rule_decision, method, attempts, citation_problems, output)`
- `validate_citations(decision, store)` → `CitationReport(valid, problems, unknown_evidence_ids, unknown_clause_ids)`
- `apply_guardrails(decision, store, reference=None, errors=())` → `GuardrailResult(decision, applied)`
- `template_letter(decision)` → `Letter`; `await write_letter(decision, llm=None)` → `(Letter, "template" | "llm")`

Results on the reference cases (input agents → consistency → fraud):

| Case | Consistency | Fraud score / risk | Signals |
|---|---|---|---|
| CLM-SYN-001 | consistent | 0.00 / low | none |
| CLM-SYN-002 | consistent | 0.00 / **unknown** (no estimate to cross-check) | none |
| CLM-SYN-003 | **inconsistent** | **0.73 / high** | declared 9800 EUR = 5.3× estimate 1850 EUR (0.45); estimate dated 7 days before the incident (0.45); vague wording (0.10) |
| CLM-SYN-004 | ambiguous | 0.15 / low | bodywork estimate unrelated to an engine failure (0.15) |

Decisions on the reference cases (rule-based arbiter + guardrails, identical to `expected-results.json`):

| Case | Coverage | Route | Fraud risk | Clauses | Eligible amount |
|---|---|---|---|---|---|
| CLM-SYN-001 | covered | automatic | low | C-01, C-05 | 1550 EUR (1850 − 300) |
| CLM-SYN-002 | undetermined | human_review | unknown | C-03 | — |
| CLM-SYN-003 | undetermined | fraud_review | high | C-01, C-04 | — |
| CLM-SYN-004 | not_covered | automatic | low | C-02 | — |

Evidences produced for case CLM-SYN-001:

```text
ev-form-attachment-inventory  ev-form-incident-date  ev-form-incident-description
ev-form-incident-type  ev-form-declared-amount  ev-policy-coverage  ev-policy-deductible
ev-policy-period  ev-pdf-estimate-amount  ev-pdf-estimate-date  ev-pdf-estimate-zone
ev-contract-c-01  ev-contract-c-02  ev-contract-c-05
```

## How it works

- **intake**:
  - Parses the raw claim with the schema adapters. A parse error gives `invalid_input`, and the claim is rejected.
  - Each listed file missing on disk gives `invalid_input`, but processing continues.
  - An unknown policy or no attachment gives `needs_human_review`.
- **classifier**:
  - The extension gives the technical type, and keyword sniffing (FR/EN) gives the document kind (`repair_estimate`, `police_report`…).
  - It emits `ev-form-attachment-inventory`, plus `ev-form-missing-repair-estimate` / `ev-form-missing-damage-photo` when they apply.
- **form**:
  - Deterministic: the form is already structured.
  - Coverage labels are normalized (`dommages collision` → `collision_damage`).
  - It checks whether the incident date falls within the policy period.
- **document**:
  - The regex extractor handles the "Label: value" layout and French and English numbers (`1 850,50`).
  - When the LLM is configured, it extracts the same `DocumentFacts` model. Then every amount and date is **grounded**: a value absent from the text is replaced by the regex value and reported as `extraction_failed`. When the document has a labelled total ("Montant total TTC: …"), an LLM amount that differs from it is rejected the same way, so an amount injected elsewhere in the text cannot replace the total (D60).
- **image** (YOLOv8s-seg fine-tuned on VehiDE, see `notebooks/` and `results/yolo-vehide-summary.json`):
  - Vector drawings are `low_quality`; raster photos pass OpenCV checks (resolution, blur, brightness) first.
  - The model is loaded once per process (cached by weights path and modification time). Quality checks, loading and detection run in a worker thread (`asyncio.to_thread`), so they never block the API or the orchestrator's timeouts.
  - Each detection at confidence ≥ 0.25 becomes `ev-image-<photo>-<class>-<n>`. VehiDE's Vietnamese class codes are translated to English (`mop_lom` → `dent`, `tray_son` → `scratch`, `vo_kinh` → `broken-glass`, `be_den` → `broken-lamp`, `mat_bo_phan` → `missing-part`, `rach` → `tear`, `thung` → `puncture`); the original code stays in `attributes.source_class`.
  - A readable photo with no detection gives `ev-image-<photo>-no-damage`, which the consistency agent uses.
  - Check on local photos: `python -m vericlaim.agents.check_image photo.jpg`.
- **contract**:
  - `claim_queries` builds the incident + coverage query, plus the deductible query (C-05) whenever the policy is known, even for a 0 EUR deductible (fix found by the hidden evaluation, D49).
  - `finding_queries` maps evidences to queries. For example, a missing estimate leads to C-03. Fraud and consistency triggers come in M7.
  - Each clause evidence records which queries retrieved it.
  - `analysis_queries` triggers the fraud-review clause (C-04) when the claim is `inconsistent` or its risk is medium or high.
- **consistency**: reads evidences only, with an `EvidenceIndex` lookup. The checks run in this order:
  1. *Relevance*: a bodywork estimate (aile, portière, door, bumper…) cannot document a mechanical failure. It gives `estimate_unrelated` (minor) and is **excluded** from the next checks.
  2. *Amount*: the ratio of declared amount to estimate total.
     - From 0.8 to 1.25: consistent.
     - Beyond 3× (or below 1/3): `major`, otherwise `minor`.
     - Declaring *less* than the estimate gives `amount_under_declared`.
  3. *Dates*: estimate dated before the incident is major; claim declared before the incident is major; declared more than 30 days after the incident is minor.
  4. *Images* (M6): every photo shows no damage while a collision is declared → `no_visible_damage` (minor).

  Any `major` contradiction makes the claim `inconsistent`. Only `minor` ones make it `ambiguous`.
- **fraud**:
  - Each contradiction maps to a weighted signal (`CONTRADICTION_WEIGHTS`). The agent adds its own signals: vague wording (0.10) and an incident less than 15 days after the policy start (0.20).
  - Score = noisy-OR `1 − Π(1 − w)`. Risk: `high` from 0.6, `medium` from 0.3, else `low`.
  - Risk is `unknown` when no repair estimate exists to cross-check the claim (and no signal reaches 0.3).
  - Every signal starts with "Signal:" and cites its evidences: it is never worded as an accusation.
- **arbiter** (blind: it receives the `EvidenceStore` only, never file paths, raw text or `policies.json`):
  - `rule_based_decision` applies the rules in this order, first match wins:
    1. policy not found → `undetermined`, `human_review`;
    2. mechanical failure → `not_covered`, `automatic`, C-02;
    3. incident outside the policy period → `not_covered`, C-01;
    4. required coverage missing (collision, theft, glass) → `not_covered`;
    5. unknown incident kind → `human_review`;
    6. fraud risk high or claim inconsistent → `fraud_review`, C-01 + C-04;
    7. missing repair estimate → `human_review`, C-03;
    8. otherwise `covered`, amount = estimate − deductible, C-01 + C-05 (`human_review` if the claim is ambiguous).
  - With an LLM, `arbitrate` asks for a `Decision` (structured output) from a JSON view of the store that lists the allowed evidence and clause ids. Each answer goes through the citation validator. An invalid answer is sent back with the problems, at most `MAX_REGENERATIONS = 2` times.
  - The rule-based decision is always computed: it is the fallback (no LLM, LLM error) and the reference for the disagreement guardrail.
- **citation validator** rejects a decision that:
  - cites an evidence id absent from the store;
  - lists a clause with no `ev-contract-c-XX` evidence, or whose evidence is never cited in a statement;
  - is `covered` without any clause;
  - has an eligible amount that differs from estimate − deductible by more than 0.5 EUR.
- **guardrails** run after the arbiter and can only make the route more cautious:
  - contradictions or high fraud risk → `fraud_review` (unless the claim is `not_covered` by a clear exclusion);
  - policy missing → `human_review`;
  - an `automatic` `covered` decision with missing evidence, ambiguity, no clause, confidence below 0.6 or a pipeline error (`invalid_input` / `extraction_failed` passed in `errors` by the orchestrator) → `human_review`;
  - LLM coverage different from the rule-based coverage → `human_review`.

  A rerouted decision becomes `undetermined`, loses its amount and gets a cited "Guardrail: …" statement. `fraud_risk` is always recomputed from the store.
- **writer**: `template_letter` writes a French letter per route and coverage (amount formatted `1 550 EUR`). The fraud-review letter speaks of additional checks and good faith, never of fraud. With an LLM, `write_letter` asks for a friendlier rewrite and keeps it only if it cites no new evidence and keeps every amount; otherwise the template is used.

## Design choices

- **Agents return, the orchestrator merges**: a single writer, and no shared mutable state between parallel agents.
- **Absence evidences**: "no repair estimate" must be citable for C-03 ("missing evidence requires human review"). Otherwise the arbiter would have nothing to cite.
- **Policy facts are evidences** (`ev-policy-*`): the blind arbiter needs the deductible and the coverage but never sees `policies.json`.
- **Grounding of LLM values**: a figure the model invents can never reach the decision.
- **No conclusion in the contract agent**: retrieval only. Deciding coverage belongs to the arbiter.
- **Deterministic first**: form, classifier and contract need no LLM. The document agent works fully with regex.
- **Rules, not ML, for fraud**: the kit has no labelled fraud data. Weighted rules are explainable, auditable and cannot overfit 4 cases.
- **Noisy-OR**: independent weak signals add up, one weak signal stays low, and the score stays in [0, 1].
- **Relevance before comparison**: a document that does not describe the incident cannot contradict it. Without this check, the kit's reused bodywork estimate would make the engine-failure case 004 look fraudulent (estimate dated before the incident).
- **Consistency then fraud** (sequential): fraud signals are built from the contradictions, so each fact is detected once and cited the same way in both blocks.
- **Rules as reference, LLM as arbiter**: the rules reproduce the 4 expected results exactly; the LLM adds wording and nuance. When both disagree on coverage, a human decides.
- **Exclusion before fraud**: a claim clearly excluded by the contract (case 004) is declined automatically, even with weak signals; investigating a claim that is not covered anyway wastes the reviewer's time.
- **Validator recomputes the amount**: the LLM never computes money unchecked.
- **Guardrails only tighten**: they can move a decision to a review route, never to `automatic`.
- **Template letter first**: the letter always exists, even without an LLM; the rewrite is checked like a decision.

## Error handling

| Agent | Condition | State |
|---|---|---|
| intake | unparsable claim | `invalid_input` (rejected) |
| intake | listed file missing | `invalid_input` (continues) |
| intake, form | policy not found | `needs_human_review` |
| classifier | unsupported file type | `low_quality` |
| document | corrupted or unsupported file | `extraction_failed` |
| document | empty text | `low_quality` |
| document | estimate without total amount, or ungrounded LLM value | `extraction_failed` |
| contract | no clause retrieved | `needs_human_review` |
| image | vector drawing, blur, exposure or resolution | `low_quality` |
| image | weights missing, model crash, unreadable photo | `extraction_failed` |
| consistency, fraud | missing evidences | no error: the corresponding check is skipped (absence is handled by the classifier) |
| arbiter | LLM error or invalid structured output | `extraction_failed`; rule-based decision used |
| arbiter | citations still invalid after 2 regenerations | `citation_invalid`; decision `undetermined`, `human_review` |
| writer | LLM rewrite rejected or failed | no error: template letter used |

## How to run/test

```powershell
cd backend
pytest tests/test_agents_input.py -v
pytest tests/test_agents_analysis.py -v
pytest tests/test_agents_decision.py -v
pytest tests/test_image_agent.py -v
```

## Limitations

- The regex extractor targets the kit's "Label: value" documents. Free-form layouts need the LLM.
- No OCR: scanned PDFs give empty text (`low_quality`).
- The kit's damage pictures are SVG drawings (`raster=False`). The image agent cannot analyze them as photos.
- Damage model: mask mAP50 0.42 on VehiDE validation; dents (recall 0.20) and paint scratches (0.25) are often missed, broken glass is the most reliable (0.72). An image evidence supports a decision, it never decides alone.
- Document kind detection is keyword-based.
- Fraud weights and thresholds are expert choices, not calibrated on real fraud data. They were fixed before the hidden evaluation split.
- The relevance check (bodywork vs mechanical) is keyword-based and covers only that distinction.
- The rule-based arbiter knows the 5 clauses of the kit's contract. A new contract needs new rules (the LLM arbiter adapts, but its disagreement with the rules then routes to human review).
- The amount rule is estimate − deductible; ceilings, VAT or depreciation are not modelled.
