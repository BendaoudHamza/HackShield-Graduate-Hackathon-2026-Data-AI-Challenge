# Team plan (Leetdata / VeriClaim)

Snapshot of 2026-12-09. Planning deadline: **Dec 11 at 00:00** (the earliest of the two times in the organizer emails). Keep this file short; the detail lives in `DECISIONS.md`, `CONTRACTS.md`, `STATUS.md` and `PIPELINE_DISCUSSION.md`.

## 1. What we need

**From both of us, before code starts**
- Answer the open questions in `DECISIONS.md` ("Deferred" table). The ones that block work: the split, the web stack (FastAPI templates or Next.js), extraction approach, image approach, rule order, file layout. Most are already answered in `DECISIONS.md` and `CONTRACTS.md` v1.1; the second developer confirms or changes each row.
- Each developer sets the private commit email once (section 4, "First-time setup"), so commits don't show a personal address.
- Never commit secrets, personal data or downloaded datasets (`.env`, API keys, Kaggle token, VehiDE images, trained weights).

**Core owner (Aymane)** needs: the schema and `CONTRACTS.md` frozen; the four official cases and `expected-results.json`; the clause text in `data/synthetic-dataset/contracts/auto-policy-synthetic.md` and the coverage data in `data/synthetic-dataset/policies.json`.

**Extraction owner (Achraf)** needs: the extraction output shape agreed with the core owner (`CONTRACTS.md`); the sample files in `data/sample-claim` and the case files under `data/synthetic-dataset`; a decision on whether any model or API is used (and where its key lives, outside Git); a Kaggle token kept locally, only if VehiDE is used.

**Access:** the second developer needs write access to the fork, or works from their own fork and sends pull requests. Not done yet.

## 2. Current status

Done and verified:
- Fork created; team branch `BRANCH_Leetdata` pushed. Pull request #6 into the organizer's `main` is open and follows the branch.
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
- `BRANCH_Leetdata` is the branch the organizers read. It must always run and always hold the latest agreed work. Never push to `main`, never push to the organizer repository, never force-push this branch.
- Pull request #6 (our branch into the organizer's `main`) is how the organizers see our work. It updates itself on every push. Keep it open until the end; do not merge or close it. Do not open other pull requests against the organizer repository.
- Each of us works on a short-lived branch cut from the team branch (`feat/<area>-<topic>`, `fix/<topic>`, `docs/<topic>`), merges it back by pull request inside our own fork, then deletes it. Feature branches do not affect PR #6 until they are merged into `BRANCH_Leetdata`.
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

**Branching workflow: commands**

Replace `FORK` below with `shank187/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`. Always pass `-R FORK` to `gh pr` commands: without it, `gh` may target the organizer repository.

*Once, second developer:* get write access to the fork (or use your own fork, see the last block), then
`git clone https://github.com/FORK.git` and `git switch BRANCH_Leetdata`, then do the first-time setup above.

*Start a task:*
```
git switch BRANCH_Leetdata
git pull --rebase
git switch -c feat/core-evidence-store
```

*Work and commit (stage named files, not `git add .`):*
```
git status --short
git add src/path/file.py tests/path/test_file.py
git commit -m "feat(store): validate evidence ids against the schema"
```

*Stay current with the team branch (only on your own feature branch):*
```
git fetch origin
git rebase origin/BRANCH_Leetdata
```
On a conflict: fix the files, `git add <file>`, `git rebase --continue`. To abort: `git rebase --abort`.

*Push and open the pull request in our fork:*
```
git push -u origin feat/core-evidence-store
gh pr create -R FORK --base BRANCH_Leetdata --head feat/core-evidence-store \
  --title "feat(store): validate evidence ids" \
  --body "What changed. Test: <command> -> <result>. Contract affected: none"
```

*Review and merge (the other developer):*
```
gh pr checkout <number> -R FORK
<run the tests, read the output>
gh pr merge <number> -R FORK --squash --delete-branch
```

*After the merge (everyone):*
```
git switch BRANCH_Leetdata
git pull --rebase
git branch -d feat/core-evidence-store
```

*Tiny doc edit straight to the team branch:*
```
git switch BRANCH_Leetdata && git pull --rebase
git add docs/STATUS.md
git commit -m "docs: update status"
git push
```

*Check where things stand:*
```
git status --short --branch
git log --oneline -5
gh pr list -R FORK
gh pr view 6 -R BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge --json state,commits
```

*If the second developer uses their own fork instead:* push the feature branch to their fork, then
`gh pr create -R FORK --base BRANCH_Leetdata --head <their-username>:feat/perception-topic --title "..." --body "..."`.

*Never:* `git push --force` on `BRANCH_Leetdata`; `git push upstream`; `git add .` or `git add -A`; `gh pr create` without `-R FORK`; commit on `main`; merge or close PR #6.

**Commit format**
- One line: `type(scope): short summary`, lowercase, imperative, at most 72 characters. Example: `feat(store): validate evidence ids against the schema`.
- Types: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`. Scopes: `intake`, `extract`, `store`, `policy`, `fraud`, `decision`, `eval`, `docs`.
- One logical change per commit; the test goes in the same commit as the code it covers.
- Never stage `.env`, keys, datasets, trained weights or generated `runs/` output. Check `git status` before each commit.
- No attribution footers or co-author lines.

**Pull requests (recommended; keep them small)**
- Use them for anything touching shared contracts, scoring, routing or the decision step. Branch names: `feat/<area>-<topic>`, `fix/<topic>`, `docs/<topic>`.
- Base = `BRANCH_Leetdata`, in our fork (never the organizer repository). Title in the commit format. Body: what changed, the test command run and its result, and which contract (if any) it affects.
- The other developer reviews and merges, ideally within hours. Default merge style: squash, so the team branch keeps one clean commit per change.
- Documentation fixes and tiny edits may go straight to the team branch.

**Rules**
- Every commit is made by a human under their own identity; nobody rewrites history.
- A contract change needs both developers to agree, and its test updated in the same pull request.
- One owner per task. Review each other's pull requests before merging, especially anything touching shared contracts, scoring or routing.
- Definition of done: tests pass (output read, not assumed), acceptance criteria met, `STATUS.md` updated, no secrets or datasets staged.
