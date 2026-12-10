# VeriClaim: knowledge handoff for a new AI agent

You are joining team OBORO (amin, plus teammates) on the AXA HackShield 2026 "Data & AI" hackathon. The project is
**VeriClaim**: it turns an auto insurance claim (form, photos, repair quote, constat amiable, contract, registration
card, optional audio) into a **traceable decision file**. Final deadline: **Dec 11, 2026, midnight, Casablanca time**.

This file does not tell you to rebuild anything. It records what the team learned so that you can work *with* amin:
propose a step, explain the trade-off, let him check it, then build it. Read it fully before suggesting anything.

---

## 1. How amin works (read this first)

- **Guide, then confirm.** amin wants to understand and check each decision. For every non-trivial choice, give a
  short recommendation with the reason, then build it. Do not silently swap a component.
- **Windows with a French UI.** Give PowerShell commands (`venv\Scripts\activate`, `copy`, backslashes). Python
  **3.12**, not 3.13 (see §7).
- **Zip deliverables.** Each version ships as `vericlaim-vN.zip` plus a short run guide (`LANCER.md`). The zip has a
  root folder `vericlaim/`. amin got lost once in the nested folder: **always tell him "cd vericlaim" after unzipping.**
- **French for everything a user or the jury reads** (UI, PDF reports, letters, run guides). Code comments are in
  English, like the existing code.
- **Natural prose, no AI style.** For reports, write like a person: short sentences, no buzzwords, no "robust /
  seamless / leverage", no em-dash chains, no fake enthusiasm. He asked for a "humanizer" pass on the jury report.
- **Honesty over hype.** He accepted, and the jury guide rewards, honest numbers: say when our model does *not*
  beat a baseline, when data is synthetic, when something is not measured. Never claim fraud is proven.
- **UI preferences he decided** (do not revert):
  - the verification report shows **only the overall score and status** ("Rapport de vérification 98.5/100,
    VÉRIFIÉ"), with **no per-category score bars**;
  - **no "Évaluation" tab** (the evaluation summary card lives in the Demo tab);
  - **no model badges** in the UI.
- **He likes Orange Data Mining** for model comparison, with real screenshots from his own run (his Orange Python had
  no TabPFN, so those widgets fell back to HistGB and say so in their names).
- **No feature creep.** Only build extra features when he asks. When he asks "what could we add?", give a short ranked
  list and let him choose.
- **Commits and authorship.** He asked once to alternate commit authors between teammates ("Marouane-elfadli" and
  "raid-dr"). We refused: commits must carry the identity of whoever actually runs them. `scripts/make_commits.ps1`
  creates 17 logical commits with the runner's own git identity; each teammate can run only their steps
  (`-First 6 -Last 8`). Keep that stance.
- **Never push anywhere without asking.** The team pushes to `BendaoudHamza/Hackathon_src` on its own branch
  (`BRANCH_OBORO`), never `main`. No repo was connected in our sessions.

---

## 2. The challenge: what is graded

### Mission (BRIEF.md)

1. validate the incoming claim;
2. analyse at least one or two modalities;
3. write conclusions into a structured **EvidenceStore**;
4. retrieve the relevant contract clauses (RAG);
5. compute an **explainable** fraud risk;
6. produce a decision and, if possible, a draft letter;
7. route ambiguous or risky cases to a human.

Levels: Base, Intermediate (recommended), **Advanced** = multimodal chain, parallel orchestration, **arbiter blind to
raw files**, review portal, evaluation dashboard. VeriClaim targets Advanced.

### Grading (EVALUATION.md, /100)

| Criterion | Pts | What gets the top band |
|---|---:|---|
| Working and complete | 25 | full chain, errors handled, structured outputs, reproducible demo |
| Multimodal | 20 | several modalities, **conflicts detected**, behaviour documented |
| Fraud and decision | 15 | measured score, cited signals, **false positives discussed**, human in the loop |
| Evaluation | 15 | **separate test split**, perturbations, errors per stage, limits reported |
| Traceability | 10 | evidence validated automatically, **blind arbiter**, output rejected if a citation is invalid |
| Code and docs | 10 | tests, schemas, errors and choices documented, no secrets |
| Presentation | 5 | short demo, numbers, limits under control |

### Mandatory test cases (data/synthetic-dataset/)

| Case | Must give |
|---|---|
| CLM-SYN-001 | `covered`, automatic, low risk, deductible applied, cite **C-01, C-05** (1850 − 300 = 1550 EUR) |
| CLM-SYN-002 | human review because a key piece is missing, **do not invent**, cite **C-03** |
| CLM-SYN-003 | fraud review, contradictions listed, **no accusation**, cite **C-04** |
| CLM-SYN-004 | `not_covered`, cite the exclusion **C-02**, low risk |

Plus one perturbed test (remove a piece, change a date, unreadable file): the system must explain its failure and keep
a usable state.

### Red flags the jury is told to look for (EVALUATOR_GUIDE.md)

- claiming a high score **proves** fraud;
- a decision without evidence, or invented evidence ids;
- demo data identical to test data without discussion;
- a model receiving raw files while the team claims a blind arbiter;
- keys or personal data in the repo.

### Defence questions to prepare

Deterministic vs probabilistic parts; how the arbiter is kept away from raw files; how an invented citation is
detected; which cases must go to a human; what was measured and what was not.

### Required output fields

`claim_id, decision, route, fraud_score, fraud_signals, eligible_amount_eur, citations, confidence,
needs_human_review, explanation` (see `results/example-decision.json`, validated by `contracts/decision.schema.json`).

---

## 3. Architecture and why each choice was made

```
ingest (validate)
  -> 5 specialists IN PARALLEL: form (+ zero-shot domain routing) | policy | documents (classifier + OCR)
                                 | photos (damage + parts) | audio (transcript)
  -> EvidenceStore (JSON schema)        <- raw files are only read BEFORE this line
  -> cross-document verification (constat, quote, contract, registration, photos) -> score /100
  -> reused-photo check across dossiers (sha256 + dHash)
  -> consistency findings (missing / quality / policy / contradiction)
  -> fraud: noisy-OR of cited signals (+ capped TabPFN second opinion)
  -> contract RAG (BM25 + char TF-IDF, RRF) writes retrieved clauses INTO the store
  -> blind arbiter (JSON copy of the store only, ordered rules R0-R6)
  -> citation check (regenerate once, else human)  -> decision + letter + PDF + SQLite
```

Key decisions, and the reasoning to defend them:

1. **Deterministic orchestrator, no LLM deciding steps.** Code decides the order; models only write evidence with a
   confidence. This answers "what is deterministic?" cleanly and makes runs reproducible.
2. **EvidenceStore is the only channel.** Specialists read raw files and write evidences with stable, readable ids
   (`ev-pdf-estimate-amount`, `ev-image-front-damage-1`). Everything downstream reads only the store.
3. **Blind arbiter.** `arbiter.py` imports nothing that does I/O and receives a JSON round-tripped copy of the store.
   `tests/test_arbiter_blind.py` runs it with `open()` patched to raise and the raw files deleted. This is the proof
   the jury asks for.
4. **Ordered rules, first match wins** (R0 policy not found, R1 exclusion, R2 out of period, R3 missing/unreadable,
   R4 fraud review, R5 ambiguity, R6 covered). The order encodes the contract: **a missing document always wins over a
   fraud score** (ask for the piece, never accuse; clause C-03).
5. **Citation validation, not just existence.** Each cited id must exist; each clause must exist in the contract
   **and** have been retrieved into the store; each "support" must carry the attribute it backs (an incident-date
   evidence cannot support an amount). Invalid output is rejected, regenerated once by dropping bad citations (only if
   the conclusion's supports were valid), otherwise routed to a human. The rejected output stays visible.
6. **Fraud score = noisy-OR with hand-set weights** (`fraud.py`). `score = 1 − Π(1 − w)`, monotone, every point traces
   to a cited contradiction. Weights: 0.45 for facts hard to explain honestly (quote dated before the accident, quote
   ≥1.5× the declared amount, photo reused in another claim), 0.40 vehicle mismatch, 0.15–0.20 single-source
   disagreements, 0.05 weak cues. Review threshold 0.50, so one medium contradiction alone never triggers it.
   **Missing evidence and poor image quality are never fraud signals** (C-03).
7. **TabPFN is a capped second opinion.** It can add one signal (weight ≤ 0.30, only if P ≥ 0.5 and at least one rule
   signal exists) and cites the rule signals' evidence. It can never push a clean case over the threshold, never
   remove a signal. Rationale: we have no real fraud labels; rules must stay primary and explainable.
8. **Refusals ignore the fraud score** (R1/R2): nothing is paid, so the inconsistencies are kept as
   `informational_findings`. Assumed trade-off (CLM-SYN-004 expects low risk); it can hide suspicious behaviour on a
   refused claim. Say so if asked.
9. **Zones are compared as sides** (front / rear / left / right), not exact parts, because the customer, the garage
   and the detector use different words. Audio only compares front vs rear (left/right is unreliable orally).
10. **Human-controlled fields** (vehicle model, damaged area, quote date) are entered by a person and never filled by a
    model; models only cross-check them.
11. **Everything local, cost ≈ 0.** No inference API. Latency on CPU: tens to hundreds of ms per synthetic case,
    ~0.5 s per real photo, 4–8 s for a full dossier with OCR.
12. **SQLite case database** (`var/vericlaim.sqlite3`, git-ignored): form, every uploaded file as BLOB + sha256,
    result JSON, PDF report, stage events, human reviews (appended, never overwrite machine output). amin asked
    "everything a person uploads must be stored".
13. **Reused photos** (`duplicates.py`): sha256 for exact copies, 64-bit dHash (≤ 6 bits) for resized or re-saved
    copies, only between **web** dossiers. Same policy + same incident date = re-submission (info only), otherwise a
    high contradiction `photo_reused`.
14. **Web security**: CAPTCHA + rate limit before any file is written, strict CSP (no inline script/style), magic-byte
    check of uploads, server-side file names, reviewer token compared with `hmac.compare_digest`.

---

## 4. Models: what each does, and who trained it

**Only one model was trained by the team: `best.pt`** (YOLOv8s-seg, 7 damage classes, VehiDE-style data, 60 epochs,
mask mAP50 0.475 from the checkpoint; optional, copied by hand to `models/damage/`). We fine-tuned nothing else.

| Role | Model | Status |
|---|---|---|
| Damage detection (main) | `shanexf/car-damage-yolo11m-ft` (YOLO11m fine-tuned on CarDD + clean cars, mAP50 0.924, ~4 % false alarms on clean cars) | fine-tuned by its author |
| Damage detection (2nd) | ReverendBayes YOLO11m CarDD | trained by its author |
| Car parts segmentation | `konst22/yolo11n-carparts-seg` (23 parts) | trained by its author |
| Plausibility + severity rules | ported from AutoScan AI (`Tarpit59/car-damage-and-parts-segmentation`) | rules, no training; RF-DETR checkpoints optional (Google Drive only) |
| Document type | `AyoubChLin/XLM-RoBERTa-CompanyDocs-v2` + automotive lexicon | fine-tuned by its author on generic company docs |
| OCR | RapidOCR (ONNX, ships in the pip wheel) | pretrained |
| Constat reading | `constat_ocr.py`: OCR boxes + form layout + blue-ink detection | **our heuristics, no model** |
| Optional doc AI | NuExtract3 via llama.cpp; Qwen3-VL-8B + constat LoRA (GPU) | third party |
| Domain routing | `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` zero-shot, keyword fallback | pretrained |
| Audio | `Systran/faster-whisper-small`, int8 CPU, or a `.txt` transcript | pretrained |
| Fraud second opinion | TabPFN v2 (in-context learning on a synthetic table, no weight training) | pretrained |
| Contract RAG | BM25 + char 4-gram TF-IDF fused with RRF (dense embeddings optional) | no learning |

How damage works: every available damage model runs; detections overlapping with IoU ≥ 0.30 from two models are
"confirmed"; implausible ones are rejected but kept for audit (glass damage not on glass, flat tyre not on a wheel,
mask mostly outside the car); location = part whose mask holds ≥ 20 % of the damage mask, else a position heuristic;
severity = % of the part covered, per damage type.

Weights download: `python scripts/download_models.py` (TabPFN from
`storage.googleapis.com/tabpfn-v2-model-files/05152025/tabpfn-v2-classifier.ckpt`, no auth). Weights are never
committed.

---

## 5. Cross-document verification (the multimodal points)

`verification.py` checks constat vs quote vs contract vs registration vs photos with rule ids (DAT-*, DEV-*, IDN-*,
VIS-*, CON-*, FIN-*, DOC-*, CTR-*). Weights per category and thresholds are in `config/scoring.json` (editable without
code): documents 10, constat 20, dates 15, identity 10, quote 15, visual 10, contract 10, financial 10; ≥ 80 = VERIFIED,
≤ 40 = HIGH RISK. Critical/major factual failures become contradictions for the fraud score; others are quality issues.
Moroccan CID responsibility grid (`bareme.py`) proposes the liability split from the ticked constat boxes.

### Test kit (test_kit/) and its traps

Dossier 1 "correct" must give **VÉRIFIÉ (98.5/100)**, covered, 3 780 EUR after the 300 EUR deductible. Dossier 2
"faux" must give **RISQUE ÉLEVÉ** and fraud review. Hidden traps in dossier 2:

- quote dated 28/07/2026, **before** the accident of 02/08/2026;
- quote for **rear** bumper, rear lamp and tailgate while the impact is at the **front**;
- quote plate 98765-B-2 and registration 55555-C-9 (Dacia) instead of 12345-A-6 (Toyota);
- line items sum to 4 550 but the written total is 4 950;
- claimed 7 000 > quote 5 940;
- requested 5 940 = deductible forgotten;
- audio transcript says "28 juillet" and "à l'arrière".

Dossiers 1 and 2 **share the same photos on purpose**: hence the reused-photo check only compares web uploads and treats
same policy + same date as a re-submission.

---

## 6. Evaluation and how to talk about the numbers

- Dev (4 official cases): 4/4 decisions and routes, 0 decision without valid citation, 21/21 citations exist.
- **Holdout (12 separate cases): 11/12 at first pass**, then 12/12 after fixing a bug (a scanned PNG quote without a
  declared type was read as a photo). Say it plainly: that case is no longer blind.
- Perturbations: 6/6 routed as expected, explained, and kept in the database.
- 4/4 forged outputs (invented id, clause C-99, support without attribute, zero citation) rejected.
- Document classifier: 0 non-auto document accepted (11/11 rejected); 7/10 real quotes accepted, 3/10 sent to manual
  review, none wrongly rejected. The raw model alone calls an English body-shop quote `work_order`: that is why the
  automotive lexicon weighs so much.
- Real photos (50): blurry copies 50/50 detected. **No damage ground truth**: we never claim detection
  precision/recall.
- Colour check for "same vehicle": fails on grey/white/black cars (measured). Known limit.

### Fraud model comparison (eval/model_comparison/, Python + Orange)

600 synthetic training dossiers, 2 000 unseen test dossiers, rules vs TabPFN vs hybrid vs LR, RF, GB, kNN, NB, SVM,
Tree, MLP. Test AUC (Python): LR 0.872, TabPFN 0.871, GB 0.869, hybrid 0.868, NB 0.865, rules 0.863, kNN 0.851, RF
0.843, SVM 0.834, Tree 0.816, **MLP 0.818 (weakest)**.

**The honest framing (keep it):** at 600 labels all good models are within noise (differences ~0.01, CV fold
variation ~0.03). Our edge is not AUC: the **rules need zero labels** (0.863 with none) and **TabPFN is best with very
few labels** (0.79 at 20 labels vs LR 0.71, GB 0.67), and every point of our score is explainable and cited. The hybrid
raises recall from 0.54 to 0.62 at the same precision. In amin's own Orange run (HistGB instead of TabPFN), the hybrid
had the best CV AUC (0.878) and Naive Bayes the best test AUC (0.878).

**Synthetic labels caveat:** the fraud table comes from a generator the team wrote. Results describe the generator,
not real fraud. `compare_models.py --kaggle fraud_oracle.csv` supports the public Kaggle dataset, which we could not
download in our environment.

---

## 7. Things we believed that turned out wrong (do not repeat)

| We assumed | Reality | What we did |
|---|---|---|
| Tesseract would read the constat | Not installed on amin's Windows → **0 characters** read, constat empty | RapidOCR (pip, no binary) + our layout parser; Tesseract only if found |
| Any recent Python is fine | `rapidocr_onnxruntime` max 1.2.3 has **no Python 3.13 wheel** | Python 3.12 recommended; code falls back to `rapidocr` v3 |
| The zip layout is obvious | amin ran commands from the wrong folder (nested `vericlaim/`) | Always say "cd vericlaim" |
| The doc classifier alone recognises quotes | It labels auto quotes `work_order` / `shipping_order` | Automotive lexicon + manual review on disagreement |
| Our fraud model would beat baselines | It ties them at 600 labels | Reframed on zero/few labels and explainability |
| TabPFN available in Orange | Orange's bundled Python lacked `tabpfn` | Widgets fall back to HistGB and say so in their name |
| A neural net (MLP) might help | Weakest model (0.818 / 0.828); 11 nearly additive count/flag features | Kept only in the comparison |
| Kit dossiers have distinct photos | Dossiers 1 and 2 share photos | Same-accident rule, web-only comparison |
| Inline style attributes in JS-built HTML work | Blocked by our own CSP (bars rendered full width) | Set `.style.width` from `data-w` in JS |
| "Holdout" stayed blind | One holdout case drove a bug fix | Reported 11/12 first pass, openly |
| Kaggle data downloadable from the sandbox | Blocked (Kaggle/LFS) | Script takes a local path |
| Headless screenshots of the app are representative | Stand-in models change labels | Don't show detection labels from stand-ins; use real runs |
| Auto accent replacement on French text is safe | It turned the verb "a" into "à" | Fix French text by hand, phrase by phrase |

---

## 8. Known limitations (state them in the demo)

- Fraud labels are synthetic; real performance is unmeasured.
- No ground truth for damage detection/location on real photos; severity is a heuristic, not calibrated on repair costs.
- Photo-based cost estimate uses a **synthetic price grid** (information only, never decides).
- OCR on poor real scans is not measured; the constat parser is heuristic (confidences are priors).
- Colour-based "same vehicle" check misses achromatic cars.
- One synthetic contract; non-auto claims are routed to a human, not decided.
- Refusals don't apply the fraud score (assumed choice).

---

## 9. Repository map (where things live)

- `vericlaim/`: pipeline, agents, arbiter, citations, consistency, fraud, fraud_ml, contract_rag, vision,
  damage_rules, constat_ocr, verification, storage, duplicates, report_pdf, audio, routing, cost_estimate.
- `web/`: FastAPI app + static UI (tabs: Nouveau sinistre, Demo & tests perturbés, Revue humaine, Dossiers enregistrés).
- `contracts/`: EvidenceStore and decision JSON schemas. `config/scoring.json`: verification weights.
- `tests/`: ~118 tests (113 pass, 5 skip without optional models). Run with `VERICLAIM_DOCAI=off`.
- `eval/`: run_eval (dev + holdout + perturbations), run_test_kit, model_comparison (Python, Orange `.ows`).
- `docs/`: DECISIONS, CONFORMITE (requirement → where met), SECURITY, DOCUMENT_AI, final jury report
  (`docs/rapport/VeriClaim_Rapport_Final_OBORO.pdf`, generator `make_final_report.py`).
- `LANCER.md` (quick start, French), `PUSH.md` (branch + commits), `scripts/make_commits.ps1`.

---

## 10. How to work with amin from here

1. Before any change, restate the goal in one line and name the files you will touch.
2. Give one recommendation (not a survey), with the reason tied to the grading table in §2.
3. After building, run the affected tests, then give him the result with numbers, in French, short.
4. Keep the honest framing in every report and slide: "signal, not proof", synthetic data, what is not measured.
5. Still owed by the team: the 5–8 minute presentation and pushing the branch. Demo order from SUBMISSION.md:
   incoming claim → specialist outputs → EvidenceStore ids → decision, citations, fraud score → one degraded case.
