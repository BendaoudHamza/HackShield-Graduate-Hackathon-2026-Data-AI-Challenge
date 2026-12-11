# VeriClaim — Team Impact Makers: where we are, what's next, why this tech

Team: Zineb BAQLOUL (BAQLOULZINEB) · Mohamed BENHEDDANE (BENHEDDANEMed) · Branch `team-impact-makers` on the fork.
Deadline: ≤ 24 h from 2026-12-09, target 16 h. Updated: 2026-12-09.

## 1. Phase map

| # | Phase | Status | Exit criterion |
|---|---|---|---|
| 0 | Comprehension (brief, data, grading, risks) | ✅ done | architecture diagram + options compared |
| 1 | **Setup: environment + team** | 🟡 **we are here** | fork shared, branch pushed, Mohamed can push, Kaggle T4 notebook running, contracts frozen |
| 2 | Core build (deterministic pipeline) | ⬜ | the 4 synthetic cases give the expected decisions |
| 3 | AI layer (Kaggle models + LLM letter) | ⬜ (Kaggle part can start in phase 1) | image + fraud models measured on held-out data |
| 4 | Measurement (hidden split, perturbations, metrics) | ⬜ | `results/metrics.json`, 0 invalid citations |
| 5 | Report + demo + final PR | ⬜ | README reproducible, 5–8 min demo, ethics section |

## 2. Phase 1 checklist (what's left right now)

| Item | Who | Status |
|---|---|---|
| Fork `BAQLOULZINEB/HackShield-…` | Zineb | ✅ exists |
| Local clone, `origin` = fork, `upstream` = organizers (push disabled) | Claude | ✅ |
| Branch `team-impact-makers` created locally | Claude | ✅ (not pushed) |
| Team kit + docs staged (AGENTS, CONTRACTS, PLAN, HANDOFF, hooks, docs/) | Claude | ✅ staged, **not committed** (waiting for Zineb) |
| AI co-author blocker (hook, tested) | Claude | ✅ |
| Python 3.11 via uv | Claude | ✅ installed |
| Push the branch to the fork | Zineb's OK | ⬜ |
| Invite `BENHEDDANEMed` as collaborator | Zineb (GitHub UI) | ⬜ |
| Mohamed accepts, clones, sets hooks | Mohamed | ⬜ |
| Mohamed's independent ratings (`RATING_TEMPLATE_blank.csv`) | Mohamed | ⬜ |
| Kaggle notebook on GPU T4 x2 with VehiDE + FraudFound_P attached (task M0) | Mohamed (or Zineb to start) | ⬜ |
| Freeze `CONTRACTS.md` together | both | ⬜ |
| GitHub Models / Azure token in local `.env` (never committed) | Zineb | ⬜ |

## 3. Tech choices, AI-engineer view (what we defend orally)

| Layer | Choice | Why (criterion it serves) | Rejected alternative and why | How we prove it | Main risk → mitigation |
|---|---|---|---|---|---|
| Orchestration | **Plain Python coordinator, fixed DAG** | required by ARCHITECTURE.md; reproducible, testable (Tech) | LangGraph / LLM planner: an LLM must not choose which checks run | unit tests per step, error states | none significant |
| Contracts | **Pydantic v2 + JSON Schema** (`evidence-store.schema.json`) | one typed contract = parallel work + automatic validation (Tech, Traceability) | free-form dicts: silent errors | schema-error counter in metrics | schema drift → frozen CONTRACTS.md |
| Blind arbiter | **Rule decision table** on EvidenceStore + clause text only | deterministic, explainable, satisfies "blind" by construction (Ethics, Traceability) | LLM arbiter as default: nondeterministic, citation hallucination | test: arbiter runs with attachments deleted | rules too rigid → `human_review` fallback |
| Citations | **Validator: `ev-*` ∈ store, `C-0X` ∈ contract**, regenerate ≤ N then human | 0 invented citations is a hard requirement | trusting the model's output | invalid-citation rate = 0, regeneration count | — |
| Document | **regex + pypdf** | the estimate is a small structured text; ML is overkill | OCR / DocVQA model: slow, no gain here | field exact match | real PDFs vary → `extraction_failed` state |
| Image | **Hybrid**: SVG path for the synthetic cases + **CLIP zero-shot** on VehiDE (Kaggle T4), **YOLOv8** fine-tune if time | real vision measured on real photos, while the demo stays deterministic (Tech 30, Creativity) | SVG-only: not vision; YOLO-only: risky in 24 h | accuracy / mAP on our held-out VehiDE split | GPU quota → stop at CLIP; plates/faces → never shown unblurred |
| Clause retrieval | **BM25** over the 5 clauses | 5 short clauses; transparent scores | embeddings / vector DB: no measurable gain on 5 items | correct clause retrieved for the 4 cases | — |
| Fraud | **Named weighted rules drive decisions** + **GBM on Kaggle FraudFound_P** as a separately measured model | explainable signals in the decision; real P/R/F1 for rigor (Fraud, Ethics) | LLM "suspicion": opaque, a red flag | P/R/F1, confusion matrix, SHAP, per-group FPR | protected attributes → dropped + audit |
| LLM | **Letter + explanation only**, OpenAI-compatible API (GitHub Models free tier or Azure for Students), behind the validator | adds language quality without touching the decision (Ethics, Report) | local LLM: weak laptops; LLM arbiter: risk | regeneration count, cost per claim | quota/outage → template letter fallback |
| UI | **Streamlit review portal** (+ CLI underneath) | shows evidence → decision → signals → human approve/override (Report, Ethics) | Next.js: second language, time | live demo of 001, 003 and a degraded case | — |
| Compute | **Laptops CPU** for pipeline/UI · **Kaggle GPU T4 x2** for models · Azure only for the LLM API | free, and the datasets already live on Kaggle | Azure GPU VMs: quota + credit burn | notebook run logs + metric JSONs | Kaggle weekly quota → plan GPU hours |
| Env / quality | **uv + Python 3.11**, pytest, ruff, local hooks | reproducible install, one command (Tech, Collab) | pip without lock; Python 3.14: missing ML wheels | fresh clone installs and passes tests | — |

**Deterministic vs probabilistic**: everything that *decides* is deterministic (coordinator, rules, arbiter, validator). Models only *produce evidence* (image), *measure* (fraud GBM) or *write text* (letter), and each of those is validated before use.

## 4. Kaggle start (phase 1, can run now)

1. kaggle.com → New Notebook → Settings: **Accelerator = GPU T4 x2**, **Internet = On**.
2. Add Input → search "vehide-dataset-automatic-vehicle-damage-detection" → Add. Add Input → "Vehicle Insurance Claim Fraud Detection" (shivamb) → Add.
3. First cell: list `/kaggle/input/*`, load `0Train_via_annos.json`, print the damage classes and counts, build a held-out split with a fixed seed (task M0).
4. Never download the images to a laptop and never commit them. Export only metrics JSON + the notebook.

## 5. Next 3 actions
1. Zineb: OK to commit + push `team-impact-makers` → invite Mohamed.
2. Mohamed: accept, clone, ratings, start the Kaggle notebook (M0).
3. Both, hour 1: freeze CONTRACTS.md → phase 2 starts.
