---
name: vericlaim-implement
description: Implements the tasks in a VeriClaim tasks.md one at a time, test first, without breaking the contracts or the four synthetic cases. Use when coding any task from specs/NNN-*/tasks.md.
---

# Implement VeriClaim tasks

Phase 4 of 5. Input: `specs/NNN-*/tasks.md`.

## Loop, for each unchecked task in order

1. Read the task, its spec acceptance criterion and the plan section it cites.
2. Write or run the failing test first.
3. Write the smallest code that makes it pass.
4. Run the task's test, then `pytest tests/test_four_cases.py`.
5. Tick the task in tasks.md. Move to the next one.

## Contract rules while coding

Follow skills `vericlaim-rules` (decisions, routing, fraud, citations) and `vericlaim-evidence` (agents and evidence items). In short:

- Use only the fixed values of `DecisionRecord` (plan section 3.2); never add a new route or decision value.
- Keep the routing order of plan section 4 in `arbiter.py`; first match wins.
- Fraud wording is "requires review", never "fraud"; signals list their evidence ids.
- Never let a missing file raise an exception that stops the graph; write the error state.
- Never pass raw files or paths to the arbiter.
- Never edit `data/synthetic-dataset/expected-results.json` to make a test pass.
- Keep keys in `.env`, weights in `models/` (ignored), real photos in `data/vehide/` (ignored).

## Stop and ask the team when

- a task needs a contract change;
- the four-case test fails and the fix is not obvious after one attempt;
- a model needs a license or a download not listed in the plan.
