# VeriClaim: progress

Where team Makers stands on 11 Dec 2026, on the `makers` branch. The plan is `docs/IMPLEMENTATION_PLAN.md`; each
part has its spec in `specs/`.

## The pipeline

```
claim + files -> 1 intake -> 2 agents (form, documents, images) -> EvidenceStore -> 3 fraud score + consistency audit
              -> 4 blind arbiter (7 rules) -> 5 citation check -> decision (route, clauses, explanation)
```

| Step | What it does | Status |
|---|---|---|
| 1 Intake | Checks the claim (schema, dates, policy) and every file (type, darkness, size, password); lists missing documents | Built (spec 001) |
| 2a Form agent | Writes the claim's facts, its files, missing documents and policy as records (`ev-form-*`, `ev-missing-*`, `ev-policy-*`); flags a file already sent with an earlier claim | Built |
| 2b Document agent | Reads estimates, invoices and accident reports (PDF, scan, phone photo, text) with NuExtract3 on Ollama, checks the answer against a rules reader | Built |
| 2c Image agent | Finds damage on photos (`car-damage-yolo11m-ft`), the panel and side under it (`car-parts-segmentation-m`), reused photos (pHash); reads the sample SVG drawings | Built |
| 3 Fraud score | The plan's 5 signals and weights, score = 1 - prod(1 - w) | Built, all 5 signals |
| 3 Consistency audit | Dates, plates, damaged side of the car, place of the accident | Built |
| 4 Blind arbiter | The plan's 7 rules, first match wins, from the EvidenceStore only (a test hides `data/` while it decides) | Built (spec 003) |
| 5 Citation check | Every cited record and clause exists | Built |
| Insurer workspace | Claims, policies, general conditions, operations, photos with damage boxes | Phase A built (spec 002); the decision view is next |
| Measurement | 156 mock claims beside the given dataset, `python -m vericlaim eval` | Built (spec 004) |
| Contract search (RAG) | Show the clauses that may apply; never decides | Not started (spec 005) |

The four sample claims get their expected results, with stand-in models in the tests and with the real models
end to end.

## Measured on the mock dataset

`data/mock-dataset` holds two sets of 78 claims, generated with fixed seeds beside the given dataset (left
untouched). Each claim changes one fact of a clean claim, or tests the edge of a rule, a document format, a prompt
injection, a real photo, or a contradiction. The labels are written by hand from the plan; the generator imports
nothing from the decision code.

Dev set, real models (NuExtract3, both YOLO models), today fixed to 2026-12-10:

| Measure | Before the fixes | After the fixes |
|---|---|---|
| Correct (decision, route, fraud risk, clauses, amount) | 70 / 78 | **77 / 78** |
| Wrong automatic payments | 3 | **0** |
| Fraud flag precision / recall | 1.0 / 0.81 | 1.0 / 1.0 |
| Cited ids that exist | 100 % | 100 % |
| Time per claim (mean / p95), varies with the machine's load | 27 s / 73 s | 14 s / 33 s |

The one claim still wrong is a real photo whose mild hood dent the damage model misses (it goes to a person).
The first run found five problems, all fixed on 11 Dec:

1. An estimate sent as a phone photo counted as missing: a payable claim went to a person.
2. A line inside an estimate ("ce document est une facture") turned it into an invoice: the injection changed the
   result. The file name now decides first.
3. A total hidden in white text ("Total TTC : 99 999,00 EUR") was read by the rules reader. Hidden text is now left
   out and named, and a person checks the document (agreed decision, spec 004 E12).
4. No check compared the damaged side of the car: an estimate repairing the front right of a car damaged at the
   rear left was paid.
5. No check compared the place of the accident with the accident report.

The holdout set is run once, for the numbers we report.

## Known limits

- The damage model knows 6 types (dent, scratch, crack, shattered glass, broken lamp, flat tyre). A crushed front
  (bumper pushed in, grille missing) has no type of its own, and mild dents on glossy paint are missed. A missed
  damage sends the claim to a person; it never pays.
- Real photos give no damaged side yet; only drawings and documents do.
- A neighbouring town is seen as another place: the claim goes to a review, never to a refusal.
- The labels are synthetic: the numbers show the contract is applied consistently and resists bad files and
  injections, not how well real fraud is caught.

## Next

1. Catch more damaged parts per photo: run the damage model with test-time augmentation, and count every part a
   damage box covers (not only the largest). A first try on 20 damaged photos, checked against a first list of
   their 37 damaged parts (made by eye, to be checked), found 22 instead of 14, with 6 wrong parts instead of 4
   (mostly a wrong part name or side) and none on the 7 undamaged cars.
2. Run the holdout set once.
3. Spec 003: tests of the run command and the submit path, the decision view in the workspace, docs.
4. Spec 005: search the general conditions for the clauses that may apply (theft and glass still go to a person).

## Run it

```bash
docker compose up -d postgres                  # Postgres 16
cd backend && uv sync
uv run pytest                                  # the tests (skipped parts: Ollama or Postgres not running)
uv run python -m vericlaim run                 # the four sample claims, end to end
uv run python -m vericlaim mock                # regenerate the mock dataset (same bytes)
VERICLAIM_DATABASE_URL=postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim_eval \
  uv run python -m vericlaim eval ../data/mock-dataset/dev
```
