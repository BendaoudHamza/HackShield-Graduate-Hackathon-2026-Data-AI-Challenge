# vericlaim.agents

> Status:
> - **implemented and tested**: `intake`, `classifier`, `form`, `document`, `contract` (`tests/test_agents_input.py`), plus `consistency` and `fraud` (`tests/test_agents_analysis.py`);
> - **to do**: `image` (M6), `arbiter` and `writer` (M8).

## Purpose

The agents of the pipeline. Each one has a narrow job and a typed contract. Specialists state facts and never decide: only the arbiter decides. The rules every agent follows are in [docs/integration-guide.md](../../../docs/integration-guide.md).

| Agent | File | Role | Output | LLM |
|---|---|---|---|---|
| intake | `intake.py` | parses the raw claim (sample or synthetic format), checks files and policy | `IntakeResult` (claim + errors) | no |
| classifier | `classifier.py` | role of each attachment; inventory and **absence** evidences | `ClassificationResult` | no |
| form | `form.py` | declared facts and policy terms | `ev-form-*`, `ev-policy-*` | no |
| document | `document.py` | amount, date, zones, reference of estimates and reports | `ev-pdf-*` | yes, grounded, regex fallback |
| contract | `contract.py` | runs RAG queries, stores the retrieved clauses | `ev-contract-c-XX` | no |
| image | `image.py` *(M6)* | YOLOv8-seg damage detection + image quality | `ev-image-*` | no |
| consistency | `consistency.py` | cross-source contradictions (reads evidences only) | `consistency` block + `Contradiction`s | no |
| fraud | `fraud.py` | weighted, explainable signals → noisy-OR score and risk level | `fraud` block + `FraudSignal`s | no |
| arbiter | *(M8)* | **blind** decision from the EvidenceStore only | `Decision` | yes, rule-based fallback |
| writer | *(M8)* | customer letter | `Letter` | yes, template fallback |

## Inputs/Outputs

- `run_intake(raw, fmt, source_dir, policies)`, `load_sample_claim(dir)`, `load_synthetic_case(id, dir)` → `IntakeResult`
- `classify_attachments(claim)` → `ClassificationResult(files, output)`
- `await run_form_agent(claim)` → `AgentOutput`
- `await run_document_agent(files, llm=None)` → `AgentOutput`
- `await run_contract_agent(queries, retriever=None)` → `AgentOutput`. Queries come from `claim_queries(claim)` + `finding_queries(evidences)` + `analysis_queries(status, risk)`.
- `await run_consistency_agent(evidences)` → `ConsistencyResult(assessment, contradictions, estimate_related)`
- `await run_fraud_agent(evidences, consistency)` → `FraudResult(assessment, risk, signals)`

Results on the reference cases (input agents → consistency → fraud):

| Case | Consistency | Fraud score / risk | Signals |
|---|---|---|---|
| CLM-SYN-001 | consistent | 0.00 / low | none |
| CLM-SYN-002 | consistent | 0.00 / **unknown** (no estimate to cross-check) | none |
| CLM-SYN-003 | **inconsistent** | **0.73 / high** | declared 9800 EUR = 5.3× estimate 1850 EUR (0.45); estimate dated 7 days before the incident (0.45); vague wording (0.10) |
| CLM-SYN-004 | ambiguous | 0.15 / low | bodywork estimate unrelated to an engine failure (0.15) |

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
  - When the LLM is configured, it extracts the same `DocumentFacts` model. Then every amount and date is **grounded**: a value absent from the text is replaced by the regex value and reported as `extraction_failed`.
- **contract**:
  - `claim_queries` builds the incident + coverage query, plus the deductible query if the deductible is above 0.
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
| consistency, fraud | missing evidences | no error: the corresponding check is skipped (absence is handled by the classifier) |

## How to run/test

```powershell
cd backend
pytest tests/test_agents_input.py -v
pytest tests/test_agents_analysis.py -v
```

## Limitations

- The regex extractor targets the kit's "Label: value" documents. Free-form layouts need the LLM.
- No OCR: scanned PDFs give empty text (`low_quality`).
- The kit's damage pictures are SVG drawings (`raster=False`). The image agent cannot analyze them as photos.
- Document kind detection is keyword-based.
- Fraud weights and thresholds are expert choices, not calibrated on real fraud data. They were fixed before the hidden evaluation split.
- The relevance check (bodywork vs mechanical) is keyword-based and covers only that distinction.
