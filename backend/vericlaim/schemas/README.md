# vericlaim.schemas

> Status: skeleton (to be implemented).

## Purpose

Single source of truth for every data structure exchanged between modules: claim input, file descriptors, `Evidence`, `EvidenceStore`, fraud and consistency blocks, arbiter decision, letter, trace records, API payloads.

## Inputs/Outputs

- **Inputs**: raw dicts or JSON (claim files, LLM structured output, API bodies).
- **Outputs**: validated Pydantic v2 models, plus JSON exports that conform to `contracts/evidence-store.schema.json`.

## How it works

Pydantic models mirror the official JSON Schema: `evidence_id` must match `^ev-[a-z0-9-]+$`, `source_type` must be one of `form|image|pdf|audio|contract`, confidences must lie in [0, 1]. An exported EvidenceStore is also validated against the JSON Schema itself with `jsonschema`, so the two definitions cannot drift apart.

## Design choices

- Pydantic for typing and runtime validation. `jsonschema` for conformance to the contract shared with the organizers.
- Closed enums (`Literal`) for decisions, routes and error states, so a typo fails validation.
- The models also serve as the `response_format` of structured LLM calls.

## Error handling

Validation failures raise `pydantic.ValidationError`. The orchestrator maps them to `invalid_input` (input data) or to a retry, then `citation_invalid` / `extraction_failed` (LLM output).

## How to run/test

`pytest tests/test_schemas.py` (added with this module).

## Limitations

The schema is fixed by the starter kit. Extra team fields go under `attributes`.
