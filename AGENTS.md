# AGENTS.md — VeriClaim team rules (Claude Code, Codex, humans)

Team: Zineb BAQLOUL (`BAQLOULZINEB`) · Mohamed BENHEDDANE (`BENHEDDANEMed`).
Read at every session start: `AGENTS.md` → `CONTRACTS.md` → `PLAN.md` → last entries of `HANDOFF.md`.

## Non-negotiable rules
1. **Humans are the only authors.** Never add `Co-Authored-By` for Claude, Codex, Copilot or OpenAI, and never add "Generated with …" lines in commits or PRs.
   After cloning, run `git config core.hooksPath .githooks` once; the hook rejects these lines.
2. **Plan → human review → execute → review → human review.** No step runs blindly (details below).
3. Only work on tasks owned by the person running the session (`PLAN.md`, column Owner). Touching another person's module needs their OK.
4. `CONTRACTS.md` is frozen after hour 1. A contract change = a PR that only changes the contract, approved by both people.
5. Never push to `main`, never force-push, and never push without the owner's explicit OK.
6. Synthetic data only. Never commit `.env`, keys, `data/vehide/`, Kaggle downloads, model weights or real personal data.
7. The arbiter reads **only** the EvidenceStore. Every decision cites existing `ev-*` / `C-0X` IDs. A fraud score is a signal, never proof.

## Task loop (crew roles + human gates)
| Step | Role | Output | Gate |
|---|---|---|---|
| 1 | Architect / planner | short plan in the PR draft or chat: files, functions, tests, risks | **Owner approves the plan** |
| 2 | Builder | code + tests, TDD, only the planned files | — |
| 3 | Verifier | runs `pytest -q`, `ruff check .`, the task's done-check from `PLAN.md` | must pass |
| 4 | Reviewer (agent) | `/code-review` on the diff: bugs, contract violations, ethics | fix or justify |
| 5 | Owner | reads the diff | **Owner approves** |
| 6 | Commit | `type(scope): message`, no AI trailer | hook passes |
| 7 | Handoff | dated entry in `HANDOFF.md` | — |
| 8 | PR | `owner/Txx-name` → `team-impact-makers`, the **other** teammate reviews | **teammate approves** |

The autopilot may chain steps 2–4 and 6–7. It always stops at the gates 1, 5 and 8.

## Git
- Fork: `BAQLOULZINEB/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge` (Mohamed is a collaborator).
- Integration branch: `team-impact-makers`. Feature branches: `zineb/Z3-intake`, `mohamed/M1-document`.
- Before a PR, run `git fetch && git rebase origin/team-impact-makers`. Keep PRs small (one task each).
- Commit types: `feat`, `fix`, `test`, `docs`, `chore`, `eval`.

## Checks (local, before every commit)
```powershell
pytest -q
ruff check .
python -m vericlaim run data/synthetic-dataset --all   # once the CLI exists
```

## Ethics checklist (every PR touching decisions, fraud or data)
- No feature that is a proxy for a protected attribute (age, sex, marital status, address, nationality).
- Missing evidence → `human_review`, never fraud (C-03). Contradictions → `fraud_review` wording "signals to verify" (C-04).
- Each new output field is either cited or marked as a limitation.
