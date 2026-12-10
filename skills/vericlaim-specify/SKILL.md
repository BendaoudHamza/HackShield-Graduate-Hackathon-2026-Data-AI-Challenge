---
name: vericlaim-specify
description: Writes a feature specification (spec.md) for VeriClaim in specs/NNN-feature/, bound to the contracts in docs/IMPLEMENTATION_PLAN.md. Use when starting any new feature, agent or change, before planning or coding.
---

# Specify a VeriClaim feature

Phase 1 of 5: specify → plan → tasks → implement → verify. The spec says **what** and **why**, never how.

## Steps

1. Pick the next number and create `specs/NNN-short-name/spec.md` (e.g. `specs/003-image-agent/spec.md`).
2. Read `docs/IMPLEMENTATION_PLAN.md` sections 1, 3, 4, 5 and 6. They are the contract; the spec may not contradict them.
3. Fill the template below. Every acceptance criterion must be testable.
4. If the feature would change a contract value (decision, route, fraud label, routing order, required field, clause meaning), stop and ask the team. Do not write it into the spec.

## Template

```markdown
# NNN: <feature name>

## Goal
One paragraph: what changes for the claim pipeline and why.

## In scope / Out of scope

## Inputs
Files or EvidenceStore records it reads (by evidence id prefix).

## Outputs
EvidenceStore records it writes (`ev-<source>-<what>`) or DecisionRecord fields it sets.

## Contract checks
- [ ] Decision values stay covered / not_covered / undetermined
- [ ] Routes stay automatic / human_review / fraud_review
- [ ] Fraud labels stay low / medium / high / unknown, threshold 0.5
- [ ] Routing order (plan section 4) unchanged, or change approved by the team
- [ ] Every output that supports a decision carries a citation id
- [ ] Missing or low-quality evidence is never a fraud signal (C-03)
- [ ] The arbiter still reads only the EvidenceStore
- [ ] Error states used: invalid_input / low_quality / extraction_failed / citation_invalid / needs_human_review

## Acceptance criteria
- AC1: the four cases in data/synthetic-dataset/expected-results.json still pass.
- AC2 ...: feature-specific, each with input, expected output and evidence ids.

## Edge cases
At least: file missing, file unreadable, model unavailable, prompt-injection text.

## Open questions
```
