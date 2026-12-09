# vericlaim.agents

> Status: skeleton (to be implemented).

## Purpose

The ten agents of the pipeline. Each one has a narrow job and a typed contract.

| Agent | Role | Writes |
|---|---|---|
| `intake` | validates the claim file set (required fields, file presence, formats) | `invalid_input` or a normalized claim |
| `classifier` | identifies each file type (form, estimate, photo, report…) | routing to specialists |
| `form` | extracts structured facts from the declaration | `form` evidences |
| `document` | reads PDFs/text (estimate, police report) | `pdf` evidences |
| `image` | YOLOv8-seg damage detection (VehiDE), CPU inference | `image` evidences |
| `contract` | retrieves applicable clauses (RAG) | `contract` evidences (clause ids) |
| `fraud` | computes explainable fraud signals and score | `fraud` block |
| `consistency` | detects cross-source contradictions | `consistency` block |
| `arbiter` | **blind**: decides from the EvidenceStore only | decision + cited `evidence_id`s |
| `writer` | drafts the customer letter from the decision | letter |

## Inputs/Outputs

Every agent takes a typed input model and returns a typed output model (`schemas/`) plus metadata (latency, tokens, cost, `used_fallback`).

## How it works

All agents share one interface: `async run(input) -> AgentResult`. LLM-based agents call `llm/` with a Pydantic response model. Each one also has a **deterministic fallback** (rules, regex, thresholds) used when the LLM is disabled, unavailable or returns invalid output.

## Design choices

- The arbiter never sees raw files. This keeps decisions auditable and blocks prompt injection hidden in documents.
- Specialists never decide. They only state facts and their confidence.
- Fraud signals are human-readable strings, so the score can be explained.

## Error handling

Agents raise typed exceptions (input, extraction, quality). The orchestrator converts them into error states. An agent failure never crashes the pipeline.

## How to run/test

`pytest tests/agents` (added with this module).

## Limitations

The image agent needs the VehiDE weights (`models/`). Without them it reports `low_quality` / no image evidence. Document parsing targets text-based PDFs and has no OCR.
