# Decisions (Leetdata / VeriClaim)

One line per decision. Change a row only with both developers' agreement. Date format: 2026-12-09.

## Confirmed

| Date | Decision | Reason |
| --- | --- | --- |
| 12-09 | Work in our fork, team branch `BRANCH_Leetdata`. Email 2 says `BRANCH_SQUAD Name`; Git cannot hold the space, and the other teams' branches drop the word SQUAD, so we read it as `BRANCH_<team name>` (an inference, not confirmed by the organizers) | Organizer email 2; the other teams' pull requests |
| 12-09 | Submission mechanism: pull request from our branch into the organizer's `main` (PR #6, as the other teams did). Keep it open until the end; never merge or close it. Not stated in the emails; observed | Organizer repository pull request list |
| 12-09 | Plan for the earliest end, **Dec 11 00:00** | The two organizer emails give different times |
| 12-09 | Follow email 2 (fork); the `COLLABORATION.md` central-repo flow is unconfirmed, see "Needs human approval" | Conflict between documents |
| 12-09 | Arbiter reads only the EvidenceStore; citations are validated; invalid output is rejected | `README.md` non-negotiable principles |
| 12-09 | The coordinator is plain code, not an LLM | `ARCHITECTURE.md` |
| 12-09 | Keep `coverage_decision` and `route` as separate fields | `expected-results.json` |
| 12-09 | The prototype must run on `data/sample-claim` without downloading VehiDE; VehiDE is only for training/measuring the image part, with source and license cited in the presentation | `data/vehide/README.md`, `README.md:38-40` |
| 12-09 | Two modalities minimum (BRIEF says "one or two"; README and organizer email require two; the stricter rule wins) | `README.md:25`, email 2 |
| 12-09 | Humans make every commit under their own identity | Team rule |
| 12-09 | Datasets: build and test on the four synthetic cases first; VehiDE is an optional stretch for the image part only (Apache 2.0 per its README, cite it, never commit it); CarDD and the public tabular fraud sets are skipped for now (CarDD needs a signed license form, `DATASETS.md:21-23,66`; the tabular sets' columns were not checked against our signals, `DATASETS.md:46-47`). One developer agreed; the second developer to confirm | `DATASETS.md`, `data/vehide/README.md` |

## Deferred (decide before the work that needs it)

| Decision | Needed by | Default if nobody decides |
| --- | --- | --- |
| API layer (FastAPI) and database | after M2 | none; CLI only (starter lists both as optional: `ARCHITECTURE.md:48`, `README.md:71`) |
| Model provider for extraction, key location, cost budget | before extraction code | deterministic/local extraction only |
| Image approach (rasterize SVG + detector; YOLO on VehiDE) | M3 | detector on the synthetic images only |
| How to represent fraud signals (strings in the store, detail elsewhere) | M1 | strings, as in the starter schema |
| Project level (`BRIEF.md`: Base / Intermediate recommended / Advanced; `README.md:34` says teams may choose) | before M1 | Intermediate + blind arbiter (a README non-negotiable) + stronger evaluation (held-out set, perturbations); no parallel orchestration, review portal or dashboard |
| **Order in which rules are checked** (proposal: invalid input, C-02 exclusion, C-03 missing required evidence, C-04 contradictions, then covered with C-01/C-05). A contradiction rule applied first would misroute SYN-002 and SYN-004 | before M2 | the proposed order |
| Claim input formats: `claims.json` entries vs `sample-claim/claim.json` (embedded policy, typed attachments, `declared_at`) | M1 | accept both, convert to one internal model |
| Add a check that our store for CLM-DEMO-001 matches `expected-evidence-store.json` ids and key attributes to M1 | M1 | proposal only; M1 stays SYN-001 |
| Hidden evaluation set: owner, size, location (may stay outside the repo if description, labels and protocol are published) | before any tuning | must exist before tuning starts |
| Draft customer letter (`BRIEF.md` mission: "if possible"; `README.md:3`; reference architecture "Lettre de sortie"; not in the minimum list `README.md:22-32`) - optional | after M2 | short templated letter |
| Names for the final result fields (`decision` vs `coverage_decision`, `fraud_score` vs `fraud_risk`) | M1 | keep both families, document the mapping |

## Needs human approval

- Any change to `contracts/evidence-store.schema.json` or `docs/CONTRACTS.md`.
- Adding a dependency.
- Anything that sends data outside the machine.
- One short question to the organizers (official hackathon mailbox only; email 2 forbids writing to other AXA staff). Not sent; needs the team's approval. It covers:
  - Repository: email 2 says "Fork the project repository" and "The complete source code in your GitHub fork"; email 1 says "push your team branch regularly so that your progress and final work can be evaluated directly from the repository"; `COLLABORATION.md` says the organizer checks the central repository. Is a branch in our fork what they evaluate?
  - Access: email 1 says "If you did not provide your GitHub account during registration, please reply to this email with your GitHub username so that access can be granted." We do not know whether usernames were given at registration.
  - Deadline: email 1 says Dec 11 at 12:00 PM; email 2 says "closed December 11th at Midnight". We plan for Dec 11 at 00:00.

## Open questions from the starter (do not resolve silently)

- `EVALUATOR_GUIDE.md:25` cites `C-04` for CLM-SYN-003; `expected-results.json` lists `C-01` and `C-04`. Keep both on record.
- CLM-SYN-004: clause `C-02` excludes mechanical failure without a collision from `collision_damage` coverage, and policy POL-SYN-AUTO-004 covers only `third_party_liability`; the expected `not_covered` is supported by the text. The dataset README describes it as an excluded type of damage with a contract citation; the open point is only the rule order.
- CLM-SYN-003: `C-01` (collision covered, damage consistent with the declared event) and `C-04` (material contradictions require fraud review) both relate to the case; citing both is defensible but is our choice, not an organizer instruction.
- Documented by the starter: SYN-003 is "Timing and amount inconsistencies" (`data/synthetic-dataset/README.md`); the estimate in `repair-estimate.txt` is 1850 EUR TTC dated 2026-11-18, before the 2026-11-25 incident. Not documented: the 3100 vs 1850 mismatch in SYN-004 (our observation).
- SYN-002 and SYN-004 contain apparent contradictions but expect non-fraud routes (see rule order above).
- `DATASETS.md` is inconsistent: VehiDE is the main dataset in `README.md` and the table, but one passage recommends CarDD (license form needed). A team may stay on the synthetic files only. Any external dataset: check the license, state it in the presentation, never commit it.
- `SUBMISSION.md` requires a 5-8 minute presentation and a demo, and is a checklist to complete before the defense. Whether to tick it in the repository is undecided (it is a starter file).
- Retrieval wording: `BRIEF.md` (Intermediate: "RAG contractuel avec citations") and the synthetic dataset README ("for the RAG agent") vs the README minimum ("find the relevant clauses and cite"). We plan a small deterministic retrieval step over the clause file (BM25 or keyword ranking, then rules confirm the needed clause) and describe it honestly in the report.
- `ARCHITECTURE.md` is a reference: it has a classification step, parallel specialists, and the consistency auditor after the contract reasoner and fraud aggregator. Our pipeline checks consistency earlier and reads files sequentially; allowed (README does not require the order) but must be stated in the report.
