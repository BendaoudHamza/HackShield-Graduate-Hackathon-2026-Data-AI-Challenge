# vericlaim (package)

> Status: `config.py`, `api/` (health), `schemas/`, `llm/`, `tracing/`, `rag/` and the input agents (`intake`, `classifier`, `form`, `document`, `contract`) the analysis agents (`consistency`, `fraud`) the decision agents (`arbiter`, citation validator, guardrails, `writer`), `image` (image workstream), `orchestrator/`, `storage/`, the claim endpoints of `api/` and `evaluation/` are implemented. The image agent needs the YOLO weights in `models/` to analyse real photos.

## Purpose

Root Python package of VeriClaim. It turns an auto insurance claim into a traceable decision (`covered` / `not_covered` / `undetermined`), a route (`automatic` / `human_review` / `fraud_review`), an explainable fraud score and a draft letter. Every statement cites an `evidence_id` that exists.

## Inputs/Outputs

- **Inputs**: the claim files and the settings from `config.py`.
- **Outputs**: Pydantic objects defined in `schemas/`. The central one is the **EvidenceStore**, which conforms to `contracts/evidence-store.schema.json`.

## How it works

1. `intake` validates the claim, `classifier` identifies the type of each file.
2. Specialists (`form`, `document`, `image`, `contract`) run **in parallel** and write evidences.
3. `fraud` and `consistency` read those evidences and add risk signals and contradictions.
4. The **blind arbiter** reads only the EvidenceStore and decides. A citation validator checks every `evidence_id`.
5. Deterministic guardrails can override the route. `writer` drafts the letter.
6. `tracing` records every step. `storage` persists the result.

`config.py` provides `Settings` / `get_settings()` and the `REPO_ROOT` constant.

## Design choices

- The orchestration is **plain Python**, not an agent framework: it is reproducible, testable and its control flow is easy to audit.
- The LLM only proposes; deterministic code validates and has the final say on routing.
- See [docs/design-decisions.md](../../docs/design-decisions.md).

## Error handling

Error states (`invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`) are defined in [docs/error-states.md](../../docs/error-states.md). Errors become explicit states stored in the trace. They are never silently swallowed.

## How to run/test

```powershell
cd backend
python -c "from vericlaim.config import get_settings; print(get_settings().contract_path)"
pytest
```

## Limitations

Auto domain only (the EvidenceStore schema fixes `domain = "auto"`). French-language contract and documents.
