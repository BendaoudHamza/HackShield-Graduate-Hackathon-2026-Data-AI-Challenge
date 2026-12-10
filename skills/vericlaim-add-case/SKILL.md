---
name: vericlaim-add-case
description: Creates synthetic or perturbed VeriClaim claims with their expected results and tests. Use when adding a test case, a perturbation, or growing the dev and holdout splits.
---

# Add a VeriClaim test case

1. Start from a passing case (usually CLM-SYN-001) and change exactly one fact. Name it `CLM-GEN-<base>-<change>-<n>`, for example `CLM-GEN-001-amount-x3-01`.
2. Write the expected result from the routing table in `docs/IMPLEMENTATION_PLAN.md` section 4, not from what the code currently outputs.
3. Put generated cases in `data/generated/dev/` or `data/generated/holdout/`. Never tune prompts or thresholds on `holdout/`.
4. Keep everything fictional: no real names, plates, addresses or photos of identifiable people. Real damage photos from VehiDE or CarDD stay outside git (`.gitignore` ignores `data/vehide/*` except its README).
5. Add or extend a parametrized test in `tests/test_perturbations.py` that checks decision, route, fraud_risk and required citations.
6. Run `pytest tests/test_perturbations.py` and `python scripts/run_eval.py --split dev`.

Perturbation catalogue: `docs/IMPLEMENTATION_PLAN.md` section 9.
