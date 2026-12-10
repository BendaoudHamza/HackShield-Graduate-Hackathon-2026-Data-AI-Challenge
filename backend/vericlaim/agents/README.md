# vericlaim.agents

> Status:
> - **implemented and tested** (`tests/test_agents_input.py`): `intake`, `classifier`, `form`, `document`, `contract`;
> - **to do**: `image` (M6), `fraud` and `consistency` (M7), `arbiter` and `writer` (M8).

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
| fraud | *(M7)* | explainable fraud signals and score | `fraud` block | no |
| consistency | *(M7)* | cross-source contradictions | `consistency` block | no |
| arbiter | *(M8)* | **blind** decision from the EvidenceStore only | `Decision` | yes, rule-based fallback |
| writer | *(M8)* | customer letter | `Letter` | yes, template fallback |

## Inputs/Outputs

- `run_intake(raw, fmt, source_dir, policies)`, `load_sample_claim(dir)`, `load_synthetic_case(id, dir)` → `IntakeResult`
- `classify_attachments(claim)` → `ClassificationResult(files, output)`
- `await run_form_agent(claim)` → `AgentOutput`
- `await run_document_agent(files, llm=None)` → `AgentOutput`
- `await run_contract_agent(queries, retriever=None)` → `AgentOutput`. Queries come from `claim_queries(claim)` + `finding_queries(evidences)`.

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

## Design choices

- **Agents return, the orchestrator merges**: a single writer, and no shared mutable state between parallel agents.
- **Absence evidences**: "no repair estimate" must be citable for C-03 ("missing evidence requires human review"). Otherwise the arbiter would have nothing to cite.
- **Policy facts are evidences** (`ev-policy-*`): the blind arbiter needs the deductible and the coverage but never sees `policies.json`.
- **Grounding of LLM values**: a figure the model invents can never reach the decision.
- **No conclusion in the contract agent**: retrieval only. Deciding coverage belongs to the arbiter.
- **Deterministic first**: form, classifier and contract need no LLM. The document agent works fully with regex.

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

## How to run/test

```powershell
cd backend
pytest tests/test_agents_input.py -v
```

## Limitations

- The regex extractor targets the kit's "Label: value" documents. Free-form layouts need the LLM.
- No OCR: scanned PDFs give empty text (`low_quality`).
- The kit's damage pictures are SVG drawings (`raster=False`). The image agent cannot analyze them as photos.
- Document kind detection is keyword-based.
