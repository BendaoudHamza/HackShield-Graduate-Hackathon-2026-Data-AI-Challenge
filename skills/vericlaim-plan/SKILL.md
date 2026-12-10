---
name: vericlaim-plan
description: Turns a VeriClaim spec.md into a technical plan.md (modules, models, data flow, tests) that respects the architecture and contracts. Use after vericlaim-specify and before writing tasks or code.
---

# Plan a VeriClaim feature

Phase 2 of 5. Input: `specs/NNN-*/spec.md`. Output: `specs/NNN-*/plan.md`.

## Steps

1. Read the spec and `docs/IMPLEMENTATION_PLAN.md` (Architecture overview, sections 3, 4, 5, 7, 8).
2. Place the work in the module layout of section 7. A new module needs a reason in the plan.
3. Choose models only from the component table (local, Hugging Face links). A new model needs: link, license, size, why, and how its confidence is measured.
4. Write the plan with the sections below.
5. Run the gate. If any line fails, revise the plan or go back to the spec.

## plan.md sections

- **Summary**: one paragraph.
- **Modules touched**: file paths from section 7.
- **Data contract**: Pydantic models used or added; evidence ids written; DecisionRecord fields affected.
- **Models and tools**: name, link, version, where it runs (Mac / GPU), expected latency.
- **Flow**: numbered steps from input to EvidenceStore or DecisionRecord.
- **Failure handling**: which error state for each failure; the graph never stops.
- **Tests**: unit tests, the four-case test, at least one perturbation from section 9.
- **Risks**.

## Gate (all must be yes)

- Orchestrator stays code; no LLM chooses a step or a route.
- Agents read only their own files and write only `ev-<their source>-*`.
- The arbiter input type stays `EvidenceStore`.
- Every decision path ends with a non-empty, validated `citations` list.
- No secret, key, real personal data or model weight is committed.
- Works with local models through LiteLLM; a provider change is only `LLM_MODEL` in `.env`.
