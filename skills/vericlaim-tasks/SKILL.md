---
name: vericlaim-tasks
description: Breaks a VeriClaim plan.md into small, ordered, test-first tasks in tasks.md. Use after vericlaim-plan and before implementing.
---

# Break a VeriClaim plan into tasks

Phase 3 of 5. Input: `specs/NNN-*/plan.md`. Output: `specs/NNN-*/tasks.md`.

## Rules

- Test first: for every behaviour, the task that writes the failing test comes before the task that writes the code.
- Contract first: Pydantic models and schemas before agents, agents before the arbiter.
- One task = one file or one function, about 30 to 90 minutes.
- Each task names its file paths, its acceptance check, and the evidence ids or DecisionRecord fields it touches.
- Mark tasks that can run in parallel with `[P]` (different files, no dependency).
- The last two tasks are always: run `pytest tests/test_four_cases.py`, then run the vericlaim-verify skill.

## Format

```markdown
# Tasks: NNN <feature>

- [ ] T001 Write failing test tests/test_<x>.py::test_<behaviour> (AC2)
- [ ] T002 Implement src/vericlaim/<module>.py::<function> until T001 passes
- [ ] T003 [P] Add perturbation <name> in scripts/make_perturbations.py (plan section 9)
...
- [ ] T0NN Run pytest tests/test_four_cases.py: 4/4 pass
- [ ] T0NN Run vericlaim-verify and paste its report into specs/NNN-*/verify.md
```
