# vericlaim.schemas

> Status: implemented and tested (`tests/test_schemas.py`).

## Purpose

Single source of truth for every data structure exchanged between modules: the claim input, the EvidenceStore, the arbiter decision, the letter, the trace and the final result. Agents, the orchestrator, the API and `eval/` all import their types from here.

## Inputs/Outputs

- **Inputs**: raw JSON from the data files, LLM structured outputs and API bodies.
- **Outputs**: validated Pydantic v2 objects. EvidenceStore exports conform to `contracts/evidence-store.schema.json`.

| File | Models |
|---|---|
| `common.py` | `RawModel`, `StrictModel`; closed vocabularies `SourceType`, `AttachmentType`, `ConsistencyStatus`, `CoverageDecision`, `Route`, `FraudRisk`, `ErrorState`; identifier types `EvidenceId` (`^ev-[a-z0-9-]+$`), `ClauseId` (`^C-\d{2}$`) |
| `claim.py` | raw formats `RawSampleClaim`, `RawSyntheticClaim`; canonical `Claim`, `Incident`, `Attachment`, `Policy` |
| `evidence.py` | `Evidence`, `FraudAssessment`, `ConsistencyAssessment`, `EvidenceStore` |
| `contract.py` | `contract_errors()`, `assert_conforms()`, `ContractViolationError` (JSON Schema check) |
| `decision.py` | `Statement`, `Decision`, `Letter`, `ExpectedResult` |
| `trace.py` | `LLMUsage`, `TraceStep`, `ClaimTrace` |
| `result.py` | `ErrorRecord`, `ClaimResult` |
| `agent.py` | `AgentOutput` (what every agent returns), `ClassifiedFile`, `FileKind` |
| `analysis.py` | `Contradiction` (code, severity, message, evidence ids), `FraudSignal` (code, weight, message, evidence ids); `as_text()` renders the EvidenceStore strings |

## How it works

**Two input formats, one canonical claim**

```python
Claim.from_sample(json.load(f), source_dir=Path("data/sample-claim"))                # claim.json
Claim.from_synthetic(record, policies, source_dir=Path("data/synthetic-dataset"))     # claims.json + policies.json
```

The raw file is parsed by a permissive `Raw*` model, then mapped to `Claim`. `claim.attachment_paths()` resolves attachments against `source_dir`. If the policy id is unknown, `claim.policy` is `None` and the intake agent flags it.

**EvidenceStore**

Its fields mirror the official schema. Extra checks:
- evidence ids are unique;
- a non-`consistent` status lists at least one issue.

Helpers: `ids`, `get()`, `by_source()`, and `to_contract_dict()` (a JSON export with `None` omitted).

**Double validation**

`assert_conforms(store.to_contract_dict())` re-checks the export against the official JSON Schema with `jsonschema`. A test also checks that our `SourceType` and `ConsistencyStatus` vocabularies equal the schema's enums (drift guard).

**Decision**

- Each `Statement` cites at least one evidence id.
- `decision.unknown_evidence_ids(store)` is the core of the citation validator.
- Business rules: an `undetermined` decision cannot be routed `automatic`; `eligible_amount_eur` is only allowed when coverage is `covered`.

**Trace**

Steps carry status, latency, attempts, fallback flag, LLM usage and error state. The trace computes `duration_ms`, `total_cost_usd`, `total_tokens`, `used_fallback` and `error_states`.

## Design choices

- **`RawModel` vs `StrictModel`**:
  - Input files are parsed leniently: unknown fields are ignored, so extra metadata never blocks a claim.
  - Everything VeriClaim produces is strict (`extra="forbid"`), so a hallucinated LLM field fails validation and triggers a retry.
- **Closed vocabularies** (`Literal`) make a typo a validation error, and they become enums in the JSON schema sent to the LLM.
- **Pydantic + jsonschema**: Pydantic gives typing and fast checks; jsonschema guarantees conformance to the organizers' contract.
- **Business rules inside `Decision`**: an incoherent decision cannot even be instantiated, so the arbiter has to regenerate it.
- **Coverage codes kept as written** (`"dommages collision"` in the sample, `"collision_damage"` in the policies). Mapping them is the intake and contract agents' job, not a schema concern.
- Summary values are plain `@property` (not serialized), so a dump/validate round trip stays lossless under `extra="forbid"`.

## Error handling

- Invalid data raises `pydantic.ValidationError` with the field path and the reason.
- A JSON Schema violation raises `ContractViolationError`. Its `.errors` field holds readable messages such as `evidences/0/confidence: 1.5 is greater than the maximum of 1`.
- The orchestrator maps these to `invalid_input` (input) or to a retry, then `extraction_failed` / `citation_invalid` (LLM output).

## How to run/test

```powershell
cd backend
pytest tests/test_schemas.py -v
python -c "import json; from vericlaim.schemas import EvidenceStore, assert_conforms; s = EvidenceStore.model_validate(json.load(open('../data/sample-claim/expected-evidence-store.json', encoding='utf-8'))); assert_conforms(s.to_contract_dict()); print('OK', len(s.evidences))"
```

## Limitations

- `domain` is fixed to `"auto"` by the official schema.
- Coverage codes are not normalized here (see design choices).
- `ExpectedResult.eligible_amount_eur` is absent from the kit's `expected-results.json` (the 1550 EUR of case 001 comes from the brief). It stays optional.
