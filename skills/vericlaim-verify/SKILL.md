---
name: vericlaim-verify
description: Checks a finished VeriClaim feature against its spec, the contracts and the jury expectations, and writes verify.md. Use after implementing a feature and before merging or demoing it.
---

# Verify a VeriClaim feature

Phase 5 of 5. Output: `specs/NNN-*/verify.md`.

## Checks

| # | Check | How |
|---|---|---|
| 1 | Four cases match expected-results.json | `pytest tests/test_four_cases.py` |
| 2 | Perturbations pass | `pytest tests/test_perturbations.py` |
| 3 | No invented citation survives | `pytest tests/test_citations.py` |
| 4 | Arbiter is blind to raw files | `pytest tests/test_arbiter_blind.py` |
| 5 | Every DecisionRecord validates and has non-empty citations | `python scripts/run_eval.py --split dev --check-schema` |
| 6 | Every acceptance criterion in spec.md is met | one line per AC with the test that proves it |
| 7 | Contract checklist in spec.md is all ticked | read spec.md |
| 8 | Metrics did not drop on dev | compare `run_eval.py --split dev` with the previous verify.md |
| 9 | Nothing secret or heavy is staged | `git status`; no `.env`, `*.pt`, `*.safetensors`, `data/vehide/*` |

Never tune on `holdout/`. Run it only for the final numbers in the slides.

## verify.md format

```markdown
# Verify: NNN <feature>
Date, commit, branch.
| Check | Result | Proof |
Open issues and what is not measured.
```

If any check fails, the feature is not done: reopen the failing task in tasks.md.
