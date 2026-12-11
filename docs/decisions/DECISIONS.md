# VeriClaim: brainstorm and decision log (scientific-brainstorming method)

Date: 2026-12-09. Decision owners: Zineb BAQLOUL (BAQLOULZINEB) + Mohamed BENHEDDANE (BENHEDDANEMed).
Origin of the ideas: **AI-assisted** (Claude Code). Mohamed has not rated yet → his independent ratings are missing (skill rule: collect them before you converge).
Scores: `*.csv` → `evaluate_matrix.py` → `*.matrix.json` (reproducible, `decision: null`).

## Focal question
Which demo interface, LLM role, image approach, fraud model and work split give the best grade (Tech 30 · Ethics 20 · Report 20 · Creativity 15 · Collab 15) given **12–24 h**, weak laptop GPUs, and free cloud (Kaggle, Azure for Students)?

## Criteria (defined before scoring)
| Criterion | Weight | Direction |
|---|---|---|
| tech_depth | 30 | higher |
| ethics | 20 | higher |
| report_clarity | 20 | higher |
| creativity | 15 | higher |
| time_risk (24 h, weak laptops) | 25 | **lower** (not in the grid, but it decides if we finish) |

Hard gates (outside the score, a high score never overrides them): no raw files to the arbiter, 0 invalid citations, no protected attributes as fraud features, no real data or secrets in Git.

## Results (score 0–100, interval from the low/high ratings, rank stable under ±10 % weight changes)

| Area | Option | Score | Interval | Note from adversarial review |
|---|---|---|---|---|
| UI | **U2 Streamlit review portal** | **77.3** | 71.6–84.1 | clear lead; shows human approve/override = Ethics |
| UI | U3 FastAPI + HTML | 65.9 | 53.4–71.6 | |
| UI | U4 Next.js | 62.5 | 55.7–68.2 | time risk 5/5 |
| UI | U1 CLI only | 43.2 | 43.2–50.0 | keep the CLI anyway, underneath the UI |
| LLM | L4 LLM arbiter + rule fallback | 69.3 | 56.8–75.0 | **intervals overlap with L3/L2 → it's not a clear winner**. Risk: hallucinated citations, a red flag if the citation validator is weak |
| LLM | L3 hosted free LLM, letter + explanation only | 64.8 | 59.1–71.6 | GitHub Models / Azure credit; synthetic data only |
| LLM | L2 local small LLM | 63.6 | 58.0–76.1 | weak laptops → slow |
| LLM | L1 no LLM | 52.3 | 52.3–59.1 | |
| Image | **I4 hybrid: SVG path for synthetic cases + measured model on VehiDE** | **78.4** | 65.9–90.9 | same `ev-image-*` interface, honest about SVG parsing |
| Image | I3 YOLOv8 fine-tuned on VehiDE (Kaggle) | 70.5 | 58.0–76.1 | becomes the "model" inside I4 if time allows |
| Image | I2 zero-shot CLIP on VehiDE | 64.8 | 59.1–71.6 | cheapest "model" inside I4 |
| Image | I1 SVG parse only | 40.9 | | |
| Fraud | F2 rules + GBM on Kaggle FraudFound_P + fairness audit | 76.1 | 63.6–81.8 | **overlaps with F1**. Gate: drop age/sex/marital status or audit them |
| Fraud | F1 weighted named rules | 71.6 | 59.1–71.6 | always needed: these rules drive the 4 cases |
| Fraud | F3 LLM-judged suspicion | 29.5 | | red flag, reject |
| Split | **O1 by layer: core (Zineb) vs specialists + ML + eval (Mohamed)** | **71.6** | 65.9–78.4 | Mohamed's risk: blocked until the contracts are frozen → freeze them in hour 1 |
| Split | O2 by modality | 54.5 | | |
| Split | O3 pair on everything | 45.5 | | |

## Decisions (status: ACCEPTED by Zineb 2026-12-09; Mohamed's independent ratings still to collect)
- P-UI: U2 Streamlit on top of a CLI.
- P-LLM: start with **L3** (letter + explanation behind the citation validator, regenerations counted). Add **L4** only as an optional flag if the core is green by hour 10. The rule arbiter stays the default.
- P-IMG: **I4**: deterministic SVG path for the 4 cases, plus I2 (CLIP zero-shot) measured on a VehiDE held-out split on Kaggle, upgraded to I3 if the GPU quota and the time allow.
- P-FRAUD: **F1 drives decisions**. F2 is a separate, measured model on Kaggle, reported with P/R/F1 + SHAP + a per-group false-positive audit. It never auto-accuses anyone.
- P-SPLIT: O1 (see `team-kit/PLAN.md`).
- P-COMPUTE (Zineb asked Claude to pick): **Kaggle Notebooks** for the GPU work (VehiDE and FraudFound_P are both hosted there, so nothing to download and no images near Git). **Laptops** run the pipeline and the UI (CPU only). **Azure for Students** only for the hosted LLM (L3) if GitHub Models is not enough. No Azure GPU VMs (quota requests plus credit burn).

## Rejected (and why)
F3 (opaque, presents suspicion as fact) · U4 (second language, deadline) · O3 (halves throughput).

## Revisit triggers
Core not passing the 4 cases by hour 6 → drop L4 and I3. Kaggle GPU quota exhausted → stay on I2. Mohamed's ratings differ by ≥ 2 points on any criterion → discuss before building.
