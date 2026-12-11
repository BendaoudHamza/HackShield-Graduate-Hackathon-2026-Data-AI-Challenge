# VeriClaim: Phase 1 (environment setup) — options to compare

Status: **comprehension only. No option is decided.** Every "Decision" line stays `OPEN` until Zineb + Mohamed pick.
Companion diagram: `docs/architecture.html` (pipeline + team factory loop).

Labels (scientific-brainstorming convention): **[fact]** from repo docs, **[assumption]** not verified, **[idea]** proposal.

---

## 0. Two grading grids — clarify which one counts

| Repo grid (`EVALUATION.md`, 100 pts) [fact] | Grid you gave me [fact, source: you] |
|---|---|
| Fonctionnement 25 · Multimodal 20 · Fraude/décision 15 · Mesures 15 · Traçabilité 10 · Code/doc 10 · Démo 5 | Technical depth 30 · Ethics 20 · Report clarity 20 · Creativity 15 · Collaboration 15 |

Ethics (20) and Collaboration (15) are **not** in the repo grid → they must be visible in the report and the Git history.
Mapping used below to score options: Tech depth ≈ Fonctionnement + Multimodal + Mesures + Traçabilité.

Scoring of each option below: ▲ helps, ● neutral, ▼ hurts, per criterion **T**ech / **E**thics / **R**eport / **C**reativity / **Co**llab / **Risk** (time to break).

---

## 1. Target repository and branch  ← blocks everything

| Option | How | T | E | R | C | Co | Risk |
|---|---|---|---|---|---|---|---|
| A. `BendaoudHamza/Hackathon_src`, branch `team-XX` (what `COLLABORATION.md` says) | needs **Write** role | ● | ● | ● | ● | ▲ official | low if access granted |
| B. `BendaoudHamza/HackShield-…-Challenge` (the link you gave; same commit `0209b9e`) | public; PRs #1,#2,#10,#11 exist → other teams seem to use **fork + PR** | ● | ● | ● | ● | ▲ | medium: which repo is graded? |
| C. Fork + PR from our fork | no Write needed | ● | ● | ● | ● | ▲ PR history visible | low |

Unknowns: deadline. **Decision (2026-12-09, Zineb): C — fork + PR.** Zineb forks, adds Mohamed as collaborator on the fork (GitHub → fork Settings → Collaborators), PR goes from the fork to the organizers' repo.

## 2. Team workflow (Collaboration 15)

| Option | Description | Co | Risk |
|---|---|---|---|
| A. Trunk on `team-XX`, both push | fast, messy history | ▼ | conflicts |
| B. `feature/<task>` → PR → `team-XX`, the **other** teammate reviews | your usual flow; review trail = proof of collaboration | ▲▲ | slower, needs 2 people online |
| C. B + split by module ownership (e.g. Zineb: intake/evidence/arbiter/eval; Mohamed: image/document/fraud/UI) | clear interfaces = the EvidenceStore schema | ▲▲ | one blocked person blocks merges |

Decision: **OPEN** (B and C are combinable). Split of modules: **OPEN**.

## 3. Python environment

| Option | Pros | Cons |
|---|---|---|
| A. `uv` + `pyproject.toml` + `uv.lock` | fastest, lock file = reproducible (Tech), one command install | Mohamed must install uv |
| B. `venv` + `pip` + `requirements.txt` | zero new tool, everyone knows it | no real lock, slower |
| C. Conda | good for GPU / torch on Windows | heavy, slow, worse reproducibility |

Python version: 3.11 (widest wheel support for torch/ultralytics) vs 3.12. Decision: **OPEN**.

## 3b. Free compute for the heavy parts (image model) — asked by Zineb

| Option | Free quota | GPU | Fit for VeriClaim |
|---|---|---|---|
| Kaggle Notebooks | ~30 GPU h/week (T4/P100) [assumption: check current quota] | yes | ▲▲ **VehiDE is hosted on Kaggle** → attach dataset, no 2.35 GB download, no risk of committing images |
| Google Colab free | variable, sessions cut | T4 when available | ▲ quick experiments, ▼ unstable |
| Azure for Students ($100 credit, no card) — Azure ML Studio / your `devbox` VM | credit-based | GPU VMs burn credit fast | ▲ you already know it, ▼ credit can run out, quota requests for GPU |
| GitHub Codespaces | free core-hours/month (more with Student Pack) | no | ▲ identical dev env for you + Mohamed, ▼ no GPU |
| Lightning AI Studio free tier | monthly free credits | yes | ● another account to manage |

The pipeline itself (rules, EvidenceStore, tests) runs on a laptop CPU; only option 7B/7C needs a GPU. Decision: **OPEN**.

## 4. Quality gates (the "ci/cd checks" box of the slide)

| Gate | Option A: local only (pre-commit) | Option B: + GitHub Actions on the team branch / PR |
|---|---|---|
| pytest (4 cases + perturbation), jsonschema, ruff | ▲ fast | ▲▲ visible to jury, proves "tests run" |
| gitleaks / secret scan, block `data/vehide/*`, block real data | ▲ | ▲▲ |
| AI co-author check | **done locally** (hook below) | can add a CI job too |
| Risk | none | Actions may be disabled on the central repo [assumption] |

**Decision (2026-12-09, Zineb): A — local pre-commit only.**

## 5. Demo interface (Report 20 + Démo)

| Option | Effort | Jury impact | Note |
|---|---|---|---|
| A. CLI + JSON + Markdown report | low | ● | enough for base level [fact] |
| B. Streamlit review portal (claim → evidence → decision → signals, "approve/override") | medium | ▲▲ shows human-in-the-loop (Ethics) | Python only |
| C. FastAPI + small HTML page | medium | ▲ | reusable API |
| D. Next.js portal | high | ▲ | 2nd language, time risk |

Decision: **OPEN**.

## 6. Role of the LLM (Ethics + Tech + cost)

| Option | Where the LLM is | Pros | Cons |
|---|---|---|---|
| A. No LLM (rules everywhere) | — | 100 % reproducible, 0 €, offline | less "AI", weaker creativity |
| B. Local model (Ollama via LiteLLM) for explanation / letter only, behind citation validator | after the arbiter | 0 € per claim, no data leaves machine (privacy ▲) | needs a decent laptop, slower |
| C. Hosted API (Claude etc.) for explanation / letter | same | best text quality | cost per claim, data leaves machine, `.env` key |
| D. LLM as arbiter (structured output) + rules as fallback | inside the decision | most "agentic" | must prove blindness + regenerate loop; risk of hallucinated citations |

The fiche says "modèle local" [fact]; README says LLM optional [fact]. Decision: **OPEN**.

## 7. Image modality (Multimodal 20, biggest technical lever)

| Option | Data | Measured? | Honesty |
|---|---|---|---|
| A. Parse SVG `<title>/<desc>` text | sample SVGs | trivial | must say "parsing, not vision" |
| B. Zero-shot CLIP / VLM on damage zones | VehiDE photos | yes, on held-out split | ▲ no training |
| C. YOLO / segmentation fine-tuned on VehiDE | 2.35 GB, Apache-2.0 [to verify] | mAP on our split | ▲▲ tech depth, ▼ GPU + time |
| D. CarDD | licence form required | yes | ▼ admin delay |

Setup implication: if B/C → add `data/vehide/*` to `.gitignore` **before** downloading. Decision: **OPEN**.

## 8. Clause retrieval (RAG)

A. exact clause lookup by rules · B. BM25 over the 5 clauses · C. embeddings (bge-small) + BM25 hybrid.
With 5 clauses, A/B are sufficient; C is only "creativity" unless measured. Decision: **OPEN**.

## 9. Fraud score (Fraude 15 + Ethics 20)

| Option | Explainable | Measurable | Ethics risk |
|---|---|---|---|
| A. Weighted named rules (date order, amount gap, zone mismatch) | ▲▲ | on synthetic split | low |
| B. A + logistic / GBM trained on Kaggle `FraudFound_P` (CC0), reported separately | ▲ with SHAP | ▲▲ real P/R/F1 | ▼ that dataset contains age, sex, marital status → **fairness audit needed or exclude those features** |
| C. LLM-judged suspicion | ▼ | ▼ | ▼▼ |

Decision: **OPEN**.

## 10. Observability / metrics

A. JSON trace per claim + `results/metrics.json` · B. A + Langfuse (needs keys) · C. A + MLflow (you know it from MLOps). Decision: **OPEN**.

## 11. Agent "factory" mode (how Claude/Codex help, inspired by the slide)

| Option | What it is | Fit |
|---|---|---|
| A. Manual: one task at a time, Claude or Codex, HANDOFF entry at the end | your current protocol | ▲ control, ▼ slower |
| B. `/loop` autopilot: pick next task in PLAN.md → spec → TDD → checks → local review → commit → **stop before push** | self-paced loop | ▲ speed, needs a precise PLAN.md |
| C. `crew` skill: roles architect / builder / verifier / fixer / reviewer with build-check-fix loop | closest thing to the slide's "harness + agentic review + regression testing" | ▲▲ for a hackathon, ▼ token cost |

**Decision (2026-12-09, Zineb): A + B + C combined, with human gates.** Loop per task: crew architect *plans* → **Zineb reviews the plan** → builder executes (TDD) → verifier runs checks → reviewer agent reviews → **Zineb reviews the diff** → commit (no AI trailer) → HANDOFF entry → stop before push. Nothing is executed or committed blindly.

Note: there is **no skill literally named "harness"** in this setup. The harness layer = rules files (AGENTS.md/CLAUDE.md), hooks, settings, permission mode. Closest packaged loops: `crew` (+ `crew-wave`), `loop`, `code-review`, `verification-before-completion`. Decision: **OPEN**.

---

## Ethics checklist (to cover in the write-up, independent of options)

- **Privacy:** synthetic data only; VehiDE photos may show plates/faces → never commit, blur if shown in demo; secrets only in `.env`; no claim data sent to external APIs unless option 6C chosen and disclosed.
- **Bias / fairness:** a fraud score must not use proxies of protected attributes (age, sex, address, nationality); if option 9B, report false-positive rate per group; discuss false positives explicitly.
- **Responsible AI:** fraud = signal, never accusation (C-04); missing evidence ≠ fraud (C-03); a human decides in `fraud_review`/`human_review`; every statement cites evidence; system says "I don't know" (`undetermined`).
- **Transparency:** document deterministic vs probabilistic parts, model/dataset licences, the SVG-parsing limitation, AI tools used to build the project.

## Already prepared (requested explicitly, not a design choice)

- `repo/.claude/settings.local.json`: Claude commit/PR attribution disabled (local, excluded from Git via `.git/info/exclude`).
- `repo/.git/hooks/commit-msg`: rejects `Co-Authored-By: Claude/Anthropic/Codex/OpenAI/Copilot` and "Generated with Claude" lines. Tested: bad message exit 1, normal message exit 0.
- Nothing committed, no branch created, nothing pushed.

## Blocking info still needed

1. Which repo is graded and our team number / Write access.
2. Mohamed's GitHub handle and his machine (GPU? OS?).
3. Deadline and demo format (laptop vs hosted).
4. `git config user.name` is empty on this machine → commits need your name set.
