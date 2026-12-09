# Pipeline: what is fixed, what we decide together

Read in 5 minutes, then decide the 10 questions at the bottom. Record answers in `DECISIONS.md`.

## Pipeline (one claim in, one decision out)

```
claim files (form, estimate, images)
  1. INTAKE        validate the claim; reject bad/unsupported input (invalid_input)
  2. EXTRACT       one extractor per modality -> evidence records (or an error record)
  3. STORE         build the EvidenceStore; validate it against the schema
  4. CONSISTENCY   cross-check evidence (dates, amounts, damage vs description)
  5. POLICY        find the applicable clauses (C-01..C-05) from the contract
  6. FRAUD         explainable signals -> score 0..1 (a risk indicator, not proof)
  7. ADJUDICATE    coverage_decision + route, using ONLY the store and the clauses
  8. VALIDATE      every cited ev-* id and clause id must exist, else reject
  9. OUTPUT        result JSON with citations, confidence, explanation
```

Step 1 to 9 is orchestrated by plain code. Failures at any step become recorded states, never silent drops.

## Fixed by the starter (not up for debate)

- EvidenceStore shape (`contracts/evidence-store.schema.json`).
- The decision step reads only the store, never the raw files.
- Citations must exist; invalid output is rejected.
- Coverage values `covered` / `not_covered` / `undetermined`; routes `automatic` / `human_review` / `fraud_review`.
- The 4 synthetic cases and their expected results.
- At least two real modalities; missing, contradictory and unreadable inputs must be handled.

## Our proposal (open until you both agree)

- Command line first (milestone M1), then a full web app: customer portal, API with SQLite, agent portal. Python, Pydantic, pytest, FastAPI.
- Core owner (Aymane): intake, store, adjudication, validator, web layer. Extraction owner (Achraf): extraction, checks, retrieval, fraud, evaluation, failure tests. Details: `DECISIONS.md` and `CONTRACTS.md` v1.1.

## Questions to settle (default if you skip)

1. **Split:** the core owner takes the pipeline core and the web layer; the extraction owner takes extraction, checks, retrieval, fraud, evaluation and failure tests (decided in `DECISIONS.md`; the second developer confirms)
2. **Extraction method:** deterministic/local only, or a model provider? If a provider: which, where the key lives (`.env`, never committed), cost budget. (default: deterministic/local)
3. **Image modality:** rasterize the synthetic SVGs and detect damage regions, and train a small detector on VehiDE later? Or SVGs only? (default: SVGs first, VehiDE only if time allows)
4. **API and database:** a FastAPI shell and SQLite storage (decided; the starter lists FastAPI and Supabase as optional, Supabase stays a gated adapter)
5. **Result field names:** keep both families (`decision`/`fraud_score` and `coverage_decision`/`fraud_risk`)? (default: both)
6. **Fraud signals format:** strings in the store with a stable code and evidence ids? (default: yes)
7. **Git routine:** `feat/<name>-<area>` branches, pull requests into `BRANCH_Leetdata`, daily pushes, each person commits under their own identity? (default: yes)

8. **Project level:** Intermediate (two modalities, EvidenceStore, cited clause retrieval, basic fraud score, a human-review case) plus the blind arbiter, with stronger evaluation (held-out set, perturbations)? Not planned: parallel orchestration, review portal, dashboard. The level is a recommendation, not a cap (`BRIEF.md:18-30`, `README.md:34`). (default: yes)

9. **Order of the rules:** SYN-002 and SYN-004 contain apparent contradictions but expect non-fraud routes, so contradictions cannot be checked first. Proposed order: invalid input, C-02 exclusion, C-03 missing required evidence (human review, fraud risk unknown), C-04 contradictions (fraud review), then covered with C-01 and C-05. It reproduces all four expected rows. (default: this order)
10. **Test data:** accept both claim formats (`claims.json` entries and `sample-claim/claim.json`)? Add a check against `expected-evidence-store.json` to M1? Who writes the hidden evaluation set, and where does it live? (default: accept both; the check is a proposal; the set must exist before tuning)

## Plain-words glossary

- **Claim:** a customer's request to be paid after an accident. **Clause (C-01..C-05):** one numbered rule of the insurance contract.
- **Evidence / EvidenceStore:** one fact with a name tag (`ev-...`), and the full fact sheet for a claim. The decision step reads only this sheet.
- **Schema / validation:** the exact required form of the fact sheet (given by the organizers) and the automatic check that data follows it.
- **Modality:** a kind of information (form text, document text, image). We need at least two.
- **Citation:** "this conclusion rests on evidence X and rule C-0n". A citation to something that does not exist makes the answer invalid.
- **Decision vs route:** the decision is covered / not_covered / undetermined; the route is where the file goes (automatic / human_review / fraud_review).
- **Fraud score:** a 0-1 warning light with reasons, never proof.
- **Deterministic:** same input, same output (ordinary rules). **Held-out set:** cases not used while building. **Perturbation test:** break a claim on purpose and check it fails safely.
- **Shared agreement ("contract" between developers):** the exact data format one person's code hands to the other's. Not the insurance contract.

## Things noticed in the starter (unresolved, do not silently pick)

- SYN-003 citations: evaluator guide says C-04; expected-results says C-01 and C-04.
- SYN-004: C-02 excludes mechanical failure without a collision from collision_damage coverage and policy 004 covers only third_party_liability, so `not_covered` is supported; still open whether the exclusion alone is the reason.
- SYN-003: C-01 and C-04 both relate to the case, so citing both is defensible (our choice, not an organizer rule).
- `DATASETS.md` recommends both VehiDE and CarDD; a team may stay on synthetic files only; external datasets need a license check and a mention in the presentation.
- `SUBMISSION.md` requires a 5-8 minute presentation and a demo, and the organizers' minimum check is to run the blind decision step with the raw files unavailable.
- README and the reference architecture also list a draft customer letter as an output (not in the minimum list).
- Observed amount differences in the synthetic claims (declared vs the sample estimate); not an officially documented trap.
- The sample claim names a policy id missing from the policies file; its expected evidence store belongs to that sample claim, not SYN-002.
- `COLLABORATION.md` describes a different submission flow; the organizer email (fork + branch) wins.

## After the answers

Freeze `docs/CONTRACTS.md`, then start M1: process CLM-SYN-001 end to end.
