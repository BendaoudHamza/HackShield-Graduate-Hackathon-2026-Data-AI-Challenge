# Team plan (Leetdata / VeriClaim)

Snapshot of 2026-12-09. Planning deadline: **Dec 11 at 00:00** (the earliest of the two times in the organizer emails). Keep this file short; the detail lives in `DECISIONS.md`, `CONTRACTS.md`, `STATUS.md` and `PIPELINE_DISCUSSION.md`.

## 1. What we need

**From both of us, before code starts**
- Answer the open questions in `DECISIONS.md` ("Deferred" table). The ones that block work: who does what, extraction approach (deterministic/local or a model provider), image approach, API/database or CLI only, rule order, file layout.
- Each developer sets the private commit email once (section 4, "First-time setup"), so commits don't show a personal address.
- Never commit secrets, personal data or downloaded datasets (`.env`, API keys, Kaggle token, VehiDE images, trained weights).

**Developer A (core)** needs: the schema and `CONTRACTS.md` frozen; the four official cases and `expected-results.json`; the clause text in `data/synthetic-dataset/contracts/auto-policy-synthetic.md` and the coverage data in `data/synthetic-dataset/policies.json`.

**Developer B (perception)** needs: the extraction output shape agreed with A; the sample files in `data/sample-claim` and the case files under `data/synthetic-dataset`; a decision on whether any model or API is used (and where its key lives, outside Git); a Kaggle token kept locally, only if VehiDE is used.

**Access:** the second developer needs write access to the fork, or works from their own fork and sends pull requests. Not done yet.

## 2. Current status

Done and verified:
- Fork created; branch `BRANCH_SQUAD-Leetdata` pushed with only the organizer's starter commit.
- Remotes set: `origin` is our fork, `upstream` is the organizer repository (push disabled).
- Starter documents, schema and synthetic data read; shared documents drafted (`docs/`, not yet committed).

Not done:
- No application code. No tests.
- Open decisions not yet answered by both developers.
- One question to the organizers drafted, not sent (repository to evaluate, GitHub usernames, exact deadline).

## 3. What is left (in order)

1. **Freeze decisions and contracts** (both): answer the open questions, then change shared contracts only with both developers' agreement.
2. **M1 - process CLM-SYN-001 end to end.** Done when: the input loads; evidence is produced and passes the schema; cited clauses exist; the result is `covered`, route `automatic`, low fraud risk, citing C-01 and C-05, matching `expected-results.json`; a regression test keeps it that way.
3. **M2 - the other three official cases** (SYN-002, SYN-003, SYN-004) with the agreed rule order, plus tests for missing, contradictory, malformed and unreadable input, and for invented citations.
4. **M3 - image evidence** with the chosen approach (see `DECISIONS.md`).
5. **Evaluation:** metrics on the official cases and on our own extra cases (kept separate from the ones used while building); latency and cost measured, never guessed.
6. **Deliverables:** README with install/run steps, test results, PDF report (team name and member emails go in the PDF only), 5-8 minute presentation and demo, and the final check against `SUBMISSION.md`.

## 4. Workflow for two people

**First-time setup (each developer, once, before the first commit)**
1. GitHub, Settings, Emails: tick "Keep my email addresses private" and "Block command line pushes that expose my email". Copy your noreply address; it looks like `<ID>+<username>@users.noreply.github.com` (the ID is also printed by `gh api user --jq .id`).
2. In your clone of the repository (no `--global`, so other projects are unaffected):
   `git config user.name "<your-github-username>"`
   `git config user.email "<ID>+<username>@users.noreply.github.com"`
3. Check before the first commit with `git config user.email`, and after it with `git log -1 --format='%an <%ae>'`. If your personal address shows up, amend before pushing.
4. Never commit with a personal email, a real name you don't want public, or an identity that isn't yours.

**Branches**
- `BRANCH_SQUAD-Leetdata` is the branch the organizers read. It must always run and always hold the latest agreed work. Never push to `main` or to the organizer repository.
- Each of us works on a short-lived branch cut from the team branch (for example `feat/core-<topic>`, `feat/perception-<topic>`), merges it back by pull request with the team branch as the base, then deletes it. GitHub defaults the base to `main`: change it every time.
- Small documentation edits can go straight to the team branch.

**Ownership (proposed, to be confirmed by both)**
- A: EvidenceStore, validation, orchestration, policy retrieval, adjudication, fraud scoring, integration.
- B: image and document extraction, model integration if any, extraction output, extraction metrics; B also takes the evaluation harness and report metrics.
- Shared files (`contracts/`, `docs/CONTRACTS.md`): A owns them; B proposes changes, A approves.
- Folder layout is fixed when the project skeleton is created, so no two people edit the same file at the same time.

**Daily routine**
1. `git pull --rebase` on the team branch before starting.
2. Work on your branch, in small commits with short messages (`fix(scope): ...`).
3. Run the tests and read the output before saying something works.
4. Push at least once a day; the organizers evaluate from the repository.
5. Update `STATUS.md` at each checkpoint: done, in progress, blockers, tests, next.

**Commit format**
- One line: `type(scope): short summary`, lowercase, imperative, at most 72 characters. Example: `feat(store): validate evidence ids against the schema`.
- Types: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`. Scopes: `intake`, `extract`, `store`, `policy`, `fraud`, `decision`, `eval`, `docs`.
- One logical change per commit; the test goes in the same commit as the code it covers.
- Never stage `.env`, keys, datasets, trained weights or generated `runs/` output. Check `git status` before each commit.
- No attribution footers or co-author lines.

**Pull requests (recommended; keep them small)**
- Use them for anything touching shared contracts, scoring, routing or the decision step. Branch names: `feat/<area>-<topic>`, `fix/<topic>`, `docs/<topic>`.
- Base = `BRANCH_SQUAD-Leetdata`. Title in the commit format. Body: what changed, the test command run and its result, and which contract (if any) it affects.
- The other developer reviews and merges, ideally within hours. Default merge style: squash, so the team branch keeps one clean commit per change.
- Documentation fixes and tiny edits may go straight to the team branch.

**Rules**
- Every commit is made by a human under their own identity; nobody rewrites history.
- A contract change needs both developers to agree, and its test updated in the same pull request.
- One owner per task. Review each other's pull requests before merging, especially anything touching shared contracts, scoring or routing.
- Definition of done: tests pass (output read, not assumed), acceptance criteria met, `STATUS.md` updated, no secrets or datasets staged.
