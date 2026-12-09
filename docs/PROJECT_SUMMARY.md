# VeriClaim Hackathon: Project Summary

Internal working notes for the team. Sources: every file in this repository as of commit `0209b9e` ("Update hackathon documentation"). The original docs are in French. French terms are quoted exactly where they matter. Anything the repo does not define is marked **not specified**.

---

## 1. Challenge goal

Build **VeriClaim**, a prototype that sorts and arbitrates automobile insurance claims. It takes in an auto claim file (`dossier de sinistre`) and produces a **traceable decision file**, made of:

- a **coverage decision** backed by citations of contract clauses (`covered` / `not_covered` / undetermined);
- a **route**: automatic decision, or referral to a human (`human_review`, `fraud_review`);
- an **explainable fraud risk score** with named signals;
- **evidence IDs** for every claim in the decision, all stored in a typed **EvidenceStore**;
- a **draft settlement letter** (`projet de lettre`), "si possible" (if possible), so optional but expected in the reference architecture.

Non-negotiable principles (`README.md` → "Principes non negociables"):

- Demo data is synthetic. Never commit real personal data.
- The arbiter reads **only the EvidenceStore**, never the raw files ("L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes").
- Every decision statement must cite an **existing `evidence_id`**.
- An invalid output must be **explicitly rejected and stay observable**.
- Secrets live only in a local `.env` and are never committed.

The organizers recommend "une chaine complete et mesuree", meaning a complete, measured pipeline rather than shallow coverage of every modality. Auto claims are the only domain in scope.

## 2. Required features (checklist)

Minimum features from `README.md` ("Le prototype doit au minimum"):

- [ ] Receive **and validate** a claim file.
- [ ] Analyse **at least two modalities**, e.g. form + image or form + document.
- [ ] Write structured conclusions into the **EvidenceStore** (`contracts/evidence-store.schema.json`).
- [ ] Retrieve the relevant **contract clauses** and cite the evidence used.
- [ ] Compute a **fraud risk score with explainable signals**.
- [ ] Make a decision **or** route the file to human review.
- [ ] Handle **at least one** of: a missing file, contradictory information, or an invalid output.
- [ ] Provide a **demo, tests and measurements**.
- [ ] Document technical choices, limits, **latency and estimated cost**.

From `BRIEF.md` (mission steps 1–7):

- [ ] Validate the incoming file.
- [ ] Analyse one or two modalities.
- [ ] Write conclusions to a structured EvidenceStore.
- [ ] Retrieve relevant contract clauses (RAG).
- [ ] Compute explainable fraud risk.
- [ ] Produce a decision and, if possible, a **draft letter**.
- [ ] Route ambiguous or risky cases to a human.
- [ ] Demo must show **one normal case and one ambiguous or suspicious case**, displaying the evidence used, the decision, the fraud score and known limits.

From `ARCHITECTURE.md`:

- [ ] The **coordinator is code**, not an LLM. It sets the steps, retries and error states. An LLM must not dynamically decide which control steps run.
- [ ] **Blind arbiter**: it receives only validated EvidenceStore content. The minimal test is to run the arbiter with the raw files unavailable.
- [ ] Minimal error states: `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`.
- [ ] Pipeline stages: Validation → Classification → deterministic orchestrator → Image / PDF / Form-audio agents → EvidenceStore → Contract reasoner + Fraud aggregator → Consistency auditor → Blind arbiter → Decision or human review → Output letter.

From `RESULTS_EXPECTATIONS.md`, `EVALUATOR_GUIDE.md` and `SUBMISSION.md`:

- [ ] A **citation validator** that rejects any cited ID missing from the EvidenceStore. The rate of decisions without a valid citation must be **0**.
- [ ] Cited clauses must **exist in the provided contract** (`C-01`…`C-05`).
- [ ] Policy clause matching:
  - effective dates (C-01);
  - exclusion for mechanical failure (C-02);
  - evidence requirement (C-03);
  - fraud review on contradictions (C-04);
  - deductible subtraction (C-05).
- [ ] Covered / not covered / human review / fraud review routing for the 4 synthetic cases (see §6).
- [ ] **Never present fraud as a certainty.** C-04: "A fraud signal is not, by itself, proof of fraud". C-03: "Missing evidence does not prove fraud".
- [ ] Handle a **perturbed case**: a removed attachment, a modified date, or an unreadable file. The system must explain its failure and keep a usable state.
- [ ] Rejected or regenerated outputs are counted ("nombre d'erreurs de schema et de sorties regenerees").
- [ ] Automated tests covering **the 4 cases plus at least one perturbation**.
- [ ] `results/example-decision.json`, or equivalent output shown in the demo.
- [ ] Report latency (mean and p95), per-agent failure rate, cost per claim, and behaviour when an image, document or model is unavailable.

Optional / advanced level (`BRIEF.md`, fiche projet):

- parallel orchestration;
- a human review portal;
- an evaluation dashboard;
- zero-shot domain classification;
- audio analysis (Whisper);
- an LLM-as-judge;
- a perturbation generator;
- Supabase persistence and Langfuse tracing.

## 3. Starter project: what exists and what is missing

### What exists (documentation and data only)

| Path | Content |
| --- | --- |
| `README.md` | Overview, minimum requirements, non-negotiable principles, repo structure |
| `BRIEF.md` | Problem, mission, three ambition levels (Base / Intermediaire recommande / Avance) |
| `ARCHITECTURE.md` | Reference pipeline diagram, architecture rule, EvidenceStore boundary, 5 error states, suggested tech |
| `COLLABORATION.md` | Branch workflow (`team-01`…), push access to `BendaoudHamza/Hackathon_src` |
| `DATASETS.md` | Allowed public datasets, licences, prohibitions |
| `EVALUATION.md` | Scoring grid only (100 pts) |
| `EVALUATOR_GUIDE.md` | Common test sequence, traceability check, scoring anchors, red flags |
| `RESULTS_EXPECTATIONS.md` | Output format, minimal tests, metrics to report, code to show |
| `SUBMISSION.md` | Delivery checklist, demo format, defence questions |
| `Sinistres_Fraude_VeriClaim_Fiche_Projet_Hackathon 1 1.docx` | Project fiche: full vision, agent table, tech stack, pretrained model IDs, deliverables, grid |
| `contracts/evidence-store.schema.json` | **The only contract**: JSON Schema (draft 2020-12) for the EvidenceStore |
| `data/sample-claim/` | 1 demo claim (form + 3 SVG images + 1 text estimate) and its expected EvidenceStore |
| `data/synthetic-dataset/` | 4 claims, 4 policies, 1 contract (5 clauses), expected results |
| `data/vehide/README.md` | VehiDE download instructions (no images in the repo) |
| `.env.example` | `LLM_API_KEY`, `LLM_MODEL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` |
| `.gitignore` | Ignores `.env`, `.env.*` (except `.env.example`), `__pycache__/`, `.pytest_cache/`, `.next/`, `node_modules/`, `data/raw/`, `*.log`, plus organizer participant files |

### What is missing (all of it is ours to build)

- **No source code at all.** There is no Python or TypeScript, no `requirements.txt` or `pyproject.toml`, no tests, no CLI, no API, no UI.
- **No schema for the decision output.** There is only the JSON example in `RESULTS_EXPECTATIONS.md`, and field names are allowed to differ if documented.
- **No schema for the claim input.** There are two different, undocumented formats (see §5).
- No `results/` directory. `results/example-decision.json` must be created.
- No real PDF. `repair-estimate.txt` stands in for one ("les equipes peuvent le remplacer par un vrai PDF").
- No audio file, no claim history data (C-04 mentions "available history"), and no real photos. The images are SVG illustrations.
- No hidden test split. We must build our own: "Teams should keep a separate hidden evaluation split".
- No perturbation generator, metrics harness, citation validator, letter template or team README.
- No `data/vehide/` ignore rule (see §9).

## 4. Data

### 4.1 Sample claim: `data/sample-claim/` (synthetic, in repo)

| File | Format | Content |
| --- | --- | --- |
| `claim.json` | JSON, 684 B | `claim_id` `CLM-DEMO-001`, `domain` `auto`, `declared_at`, `incident{date, location, description, estimated_amount_eur}`, `policy{policy_id, coverage, deductible_eur}`, `attachments[{type, path}]` |
| `damage-left-side.svg` | SVG 1200×700, 1.6 KB | Side view with a red zone on the front-left door. `<title>` "Illustration synthetique d'un dommage lateral". Visible text "Zone a analyser : portiere avant gauche" |
| `damage-front-bumper.svg` | SVG 1200×700, 1.1 KB | Front view, intact. Text "Pare-chocs avant : aucun dommage notable" |
| `damage-rear-view.svg` | SVG 1200×700, 1.2 KB | Rear view, intact. Text "Carrosserie arriere : aucun dommage notable" |
| `repair-estimate.txt` | Plain text, 6 lines | `Reference: DEV-001`, `Vehicule: modele fictif VC-01`, `Zone: aile avant gauche et portiere avant gauche`, `Montant total TTC: 1850 EUR`, `Date du devis: 2026-11-18` |
| `expected-evidence-store.json` | JSON | Reference EvidenceStore with 6 evidences, fraud `{score: 0.12}`, consistency `consistent` |

The 6 reference evidence IDs:

| `evidence_id` | `source_type` |
| --- | --- |
| `ev-form-incident-date` | form |
| `ev-pdf-estimate-amount` | pdf |
| `ev-image-left-side-damage` | image |
| `ev-image-front-bumper-clear` | image |
| `ev-image-rear-view-clear` | image |
| `ev-policy-collision-coverage` | contract |

The `source_ref` convention is `<file>#<pointer>`, for example `claim.json#/incident/date`, `repair-estimate.txt#Montant total TTC` and `damage-left-side.svg#left-door`. The `attributes` hold typed values such as `incident_date`, `amount_eur`, `zone`, `severity` (`moderate` / `none`) and `coverage`.

### 4.2 Synthetic dataset: `data/synthetic-dataset/` (synthetic, in repo)

| File | Content | Size |
| --- | --- | --- |
| `claims.json` | Array of claims: `claim_id`, `policy_id`, `incident{date, type, description}`, `estimated_amount_eur`, `attachments` (list of **relative path strings** pointing to `../sample-claim/`), `reported_by` | 4 claims |
| `policies.json` | Array: `policy_id`, `product`, `effective_from`, `effective_to`, `coverage` (list of keys), `deductible_eur` | 4 policies |
| `contracts/auto-policy-synthetic.md` | Markdown, one `## Clause C-0X - <title>` section per clause | 5 clauses |
| `expected-results.json` | Array: `claim_id`, `coverage_decision`, `route`, `fraud_risk`, `required_citations` | 4 labels |
| `README.md` | Description and expected routes | none |

Case details. All attachments are reused from `data/sample-claim/`.

| Claim | Policy (coverage, deductible) | Incident (date, type) | Declared amount | Attachments | Expected |
| --- | --- | --- | --- | --- | --- |
| `CLM-SYN-001` | `POL-SYN-AUTO-001` (collision_damage, theft, glass; 300 €; 2026-01-01→2026-12-31) | 2026-11-17, collision, "Lateral impact while parking." | 1850 | left-side.svg, repair-estimate.txt | `covered`, `automatic`, `low`, `[C-01, C-05]` |
| `CLM-SYN-002` | `POL-SYN-AUTO-002` (same coverage; 500 €) | 2026-11-20, collision, "Front impact at low speed." | 4200 | front-bumper.svg only | `undetermined`, `human_review`, `unknown`, `[C-03]` |
| `CLM-SYN-003` | `POL-SYN-AUTO-003` (collision_damage only; 750 €; 2026-06-01→2026-12-31) | 2026-11-25, collision, "Major damage reported after an alleged overnight incident." | 9800 | left-side.svg, repair-estimate.txt | `undetermined`, `fraud_review`, `high`, `[C-01, C-04]` |
| `CLM-SYN-004` | `POL-SYN-AUTO-004` (third_party_liability only; 0 €) | 2026-11-28, mechanical_failure, "Engine failure without a collision." | 3100 | repair-estimate.txt | `not_covered`, `automatic`, `low`, `[C-02]` |

The contradictions in `CLM-SYN-003` come from comparing the claim with the shared `repair-estimate.txt`:

- the estimate is dated 2026-11-18, which is **before** the incident date of 2026-11-25;
- the estimate total is 1850 € against 9800 € declared;
- the claim says "Major damage", but the image shows a single door zone.

There is no history data in the repo.

Contract clauses (verbatim titles):

| Clause | Title |
| --- | --- |
| `C-01` | Collision damage |
| `C-02` | Mechanical failure |
| `C-03` | Evidence requirement |
| `C-04` | Fraud review |
| `C-05` | Deductible |

### 4.3 VehiDE: main recommended image dataset (external, **not** in repo)

- Source: https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection
- Size: about **2.35 GB**, **13,945** high-resolution photos, **32,000+** annotated instances, with JSON region annotations.
- Licence stated on the page: **Apache 2.0**. We must verify it and cite the source in the presentation.
- Expected layout (`data/vehide/README.md`): `data/vehide/image/`, `data/vehide/0Train_via_annos.json`, `data/vehide/0Val_via_annos.json`. Exact names "peuvent evoluer" (may change), so adapt paths in code instead of renaming files.
- Damage class names and annotation schema: **not specified** in the repo. The file names suggest VGG Image Annotator (VIA) format; check after download.
- Test split: **not specified**. Only Train and Val files are listed, so carve our own held-out test set.
- **Download:**
  - Option A: Kaggle UI → `Download` → extract into `data/vehide/`.
  - Option B: Kaggle CLI, with the Kaggle token configured locally and never committed:

    ```powershell
    kaggle datasets download -d hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection -p data/vehide --unzip
    ```

- Rule: never commit the images. `data/sample-claim/` must keep working without VehiDE.

### 4.4 Other optional public datasets (`DATASETS.md`, links only)

| Dataset | Use | Licence and access |
| --- | --- | --- |
| **CarDD** | ~4,000 images, 9,000+ instances, 6 damage categories | Labelled "recommande pour ce hackathon" in `DATASETS.md`. Requires a licence form: https://cardd-ustc.github.io/docs/CarDD_license.pdf |
| COCO Car Damage | 80 images | CC0 |
| CarDD-YOLO | 8,001 files | CC BY-NC 4.0, plus the CarDD licence |
| Car damage parts | 63 LabelMe annotations | MIT |
| **Vehicle Insurance Claim Fraud Detection** (Kaggle `shivamb`) | Tabular data with label `FraudFound_P`. Useful for training or measuring the fraud aggregator | CC0 |
| Fraudulent Claim on Cars Physical Damage | Tabular | Licence "Other", verify before use |
| US Accidents, Car Accident Dataset | Context only | none stated |
| DocVQA, FUNSD | Documents | none stated |
| Common Voice | Audio | none stated |

Using only the synthetic repo files is explicitly allowed: "Une equipe peut rester entierement sur les fichiers synthetiques du depot."

## 5. Expected input and output formats

### 5.1 Input claim: two formats coexist (no formal schema)

**Format A**, `data/sample-claim/claim.json` (nested, self-contained):

```json
{
  "claim_id": "CLM-DEMO-001", "domain": "auto", "declared_at": "2026-11-18T09:30:00Z",
  "incident": { "date": "2026-11-17", "location": "...", "description": "...", "estimated_amount_eur": 1850 },
  "policy": { "policy_id": "POL-SYN-001", "coverage": "dommages collision", "deductible_eur": 300 },
  "attachments": [ { "type": "image", "path": "damage-left-side.svg" }, { "type": "pdf", "path": "repair-estimate.txt" } ]
}
```

**Format B**, an entry of `data/synthetic-dataset/claims.json` (flat; the policy is looked up in `policies.json`):

```json
{
  "claim_id": "CLM-SYN-001", "policy_id": "POL-SYN-AUTO-001",
  "incident": { "date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking." },
  "estimated_amount_eur": 1850,
  "attachments": ["../sample-claim/damage-left-side.svg", "../sample-claim/repair-estimate.txt"],
  "reported_by": "policyholder"
}
```

How the two formats differ:

- `estimated_amount_eur` is inside `incident` in A and at the top level in B.
- Attachments are typed objects in A and untyped path strings in B.
- `incident.type`, `reported_by` and `policy_id` appear only in B.
- `domain`, `declared_at` and `incident.location` appear only in A.

Allowed attachment `type` values: `image` and `pdf` are used. The full list is **not specified**. The schema's `source_type` enum suggests `form`, `image`, `pdf`, `audio` and `contract`.

### 5.2 EvidenceStore: `contracts/evidence-store.schema.json` (the only formal contract)

- Root **required** fields: `claim_id` (string), `domain` (enum `["auto"]`), `evidences` (array), `fraud` (object), `consistency` (object).
- `evidences[]` **required** fields:
  - `evidence_id`: string, pattern `^ev-[a-z0-9-]+$`;
  - `source_type`: enum `form | image | pdf | audio | contract`;
  - `claim`: string, the natural-language finding;
  - `confidence`: number in [0, 1].
- `evidences[]` optional fields: `source_ref` (string) and `attributes` (free object).
- `fraud`: `score` (number in [0, 1]) and `signals` (array of strings), both required.
- `consistency`: `status` (enum `consistent | ambiguous | inconsistent`) and `issues` (array of strings), both required.
- `additionalProperties` is not set, so extra fields are allowed by the schema (for example a pipeline status or error states).

### 5.3 Decision output: `results/example-decision.json` (from `RESULTS_EXPECTATIONS.md`)

```json
{
  "claim_id": "CLM-SYN-001",
  "decision": "covered",
  "route": "automatic",
  "fraud_score": 0.12,
  "fraud_signals": [],
  "eligible_amount_eur": 1550,
  "citations": ["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"],
  "confidence": 0.91,
  "needs_human_review": false,
  "explanation": "Collision couverte. Le montant eligible est le devis de 1850 EUR moins la franchise de 300 EUR."
}
```

- **Mandatory fields** (names may differ if documented): claim ID, decision, route, fraud risk, cited evidence, confidence.
- Values seen across the repo:
  - `decision` / `coverage_decision`: `covered`, `not_covered`, `undetermined`;
  - `route`: `automatic`, `human_review`, `fraud_review`;
  - `fraud_risk`: `low`, `high`, `unknown`.
- `citations` mix EvidenceStore IDs (`ev-…`) and contract clause IDs (`C-0X`).
- Draft letter format: **not specified**.
- Error state output format: **not specified**. Only the five state names in `ARCHITECTURE.md` are given.

## 6. Evaluation

### 6.1 Scoring grid (`EVALUATION.md`, 100 pts; identical in the fiche projet)

| Criterion | Pts | Top anchor (`EVALUATOR_GUIDE.md`) |
| --- | ---: | --- |
| Fonctionnement et completude du prototype | 25 | 18–25: complete chain, handled errors, structured outputs, reproducible demo |
| Qualite de l'approche multimodale | 20 | 15–20: several modalities, **conflicts detected**, documented behaviour (7–14 = two modalities in a common schema) |
| Pertinence de la fraude et de la decision | 15 | 11–15: measured score, cited signals, **false positives discussed**, human in the loop |
| Rigueur des mesures et de l'evaluation | 15 | 11–15: **separate test split**, perturbations, **per-stage errors**, limits reported |
| Tracabilite et explicabilite | 10 | 8–10: evidence **validated automatically**, **blind arbiter**, output **rejected if a citation is invalid** |
| Qualite du code et de la documentation | 10 | 8–10: tests, schemas, errors and technical choices documented |
| Presentation et demonstration | 5 | 4–5: short demo, quantified results, limits under control |

### 6.2 What the evaluator runs

1. **Common test sequence** on the 4 synthetic cases:

   | Case | `EVALUATOR_GUIDE.md` | `RESULTS_EXPECTATIONS.md` |
   | --- | --- | --- |
   | `CLM-SYN-001` | Auto-accept, cite `C-01` and `C-05`, low risk | `covered`, automatic, low risk, deductible applied (1850 − 300 = **1550 €**) |
   | `CLM-SYN-002` | Do not invent a conclusion, human review, cite `C-03` | Human review because an important piece is missing |
   | `CLM-SYN-003` | Flag contradictions, fraud review, cite `C-04` | Fraud review, contradictions flagged, no automatic accusation |
   | `CLM-SYN-004` | Refuse coverage, cite `C-02`, low risk | `not_covered`, exclusion clause cited |

2. **Perturbation test**: remove an attachment, modify a date, or provide an unreadable file. The evaluator notes whether the system explains its failure and keeps a usable state.

3. **Traceability check** on a random decision:
   1. list every cited `evidence_id`;
   2. check each one exists in the EvidenceStore;
   3. check the evidence text actually supports the conclusion;
   4. check the arbiter never received raw files;
   5. check the cited clauses exist in the contract.

   One non-existent citation, or a decision that depends on a forbidden piece, **costs the traceability points even if the decision is correct.**

4. **Code shown during the defence**:
   - the EvidenceStore Pydantic or JSON schema;
   - the validator that rejects a non-existent citation;
   - the orchestrator that handles errors and human review;
   - the fraud score computation and its signals;
   - automated tests of the 4 cases plus at least one perturbation.

5. **Before the defence**, the evaluator asks for:
   - the repo link and install instructions;
   - the launch command or URL;
   - the models and external services used;
   - the test set and the figures obtained;
   - known limits and estimated costs.

### 6.3 Metrics to report (`RESULTS_EXPECTATIONS.md`)

- **Decision and routing:**
  - decision accuracy on the test set;
  - precision of automatic vs human-review routing;
  - abstention / human-review rate;
  - rate of decisions without a valid citation (**must be 0**).
- **Fraud:**
  - precision, recall and F1 if labels exist;
  - confusion matrix;
  - score distribution and review threshold;
  - examples of false positives and false negatives.
- **Extraction and evidence:**
  - exact match or precision/recall of extracted fields;
  - rate of citations that exist in the EvidenceStore;
  - rate of citations that actually support the conclusion;
  - number of schema errors and regenerated outputs.
- **Operations:**
  - mean and **p95 latency** per claim;
  - failure rate per agent;
  - **estimated cost per claim**;
  - behaviour when an image, document or model is unavailable.

Indicative thresholds:

- 100% of citations point to existing evidence.
- 100% of ambiguous cases can be sent to human review.
- No fraud decision is presented as certain.
- Results are measured on cases **not used to tune prompts**.
- "Slower but traceable" can beat "fast and opaque".

### 6.4 Red flags (`EVALUATOR_GUIDE.md` → "Signaux d'alerte")

- Claiming that a high score proves fraud.
- Accepting a decision without evidence, or citing invented IDs.
- Using identical demo and test data without discussing it.
- An LLM receiving raw files while the team claims a blind arbiter.
- Keys or personal data in the repo.

## 7. Submission rules

- **Branch:** clone `https://github.com/BendaoudHamza/Hackathon_src.git`, create a branch from `main` named `team-01`, `team-02`, etc., and push with `git push -u origin team-XX`. **Never push to `main`.** Push requires the GitHub **Write** collaborator role; one representative per team is recommended. Our team number is **not specified**.
- **Required deliverables** (`SUBMISSION.md` → "A remettre"):
  - a readable repo with install instructions (the team README must document how to launch);
  - a prototype that runs on at least one complete claim;
  - the EvidenceStore schema or contract;
  - at least one decision with verifiable citations;
  - a fraud score with an explanation of its signals;
  - an error or human-review case;
  - an evaluation with protocol and figures;
  - limits, cost, latency and risks;
  - a **5 to 8 minute presentation**;
  - no personal data or secrets.
- **Results:** `results/example-decision.json`, or an equivalent shown in the demo, plus the metrics in §6.3.
- **Demo format:**
  1. show the incoming claim;
  2. show the specialist outputs;
  3. show the EvidenceStore and its IDs;
  4. show the decision, citations and fraud score;
  5. run a degraded case and explain the expected behaviour.
- **Report content:**
  - technical choices;
  - deterministic vs probabilistic parts;
  - how raw files are kept from the arbiter;
  - invented-citation detection;
  - mandatory human-review cases;
  - what was measured and what remains unmeasured;
  - external dataset licences and citations;
  - models and services used.
- **Deadline:** **not specified**. The fiche is dated "Novembre 2026", and `DATASETS.md` says "Pour commencer demain".
- **Forbidden** (`DATASETS.md` → "Interdictions", `COLLABORATION.md`, `README.md`):
  - real customer data, licence plates, addresses or signatures;
  - API keys or tokens in Git (use a local `.env` only);
  - downloaded data whose licence forbids redistribution, including committing VehiDE or CarDD images;
  - claims of a real insurance decision;
  - training or evaluating on undocumented personal data;
  - pushing to `main`.

## 8. Suggested architecture

This follows `ARCHITECTURE.md` and the recommended stack (Python, Pydantic, FastAPI, pytest). It is local-first; the LLM is optional and plugged in through LiteLLM.

```text
claim (format A or B)
  └─ 1. Intake & validation (Pydantic)      → normalize both formats into one ClaimInput; resolve policy from policies.json;
  │                                            check files exist / readable / supported  → invalid_input | low_quality
  └─ 2. Deterministic orchestrator (code)   → fixed DAG, retries, per-step status, never stops halfway
       ├─ Form agent     → ev-form-*   (date, type, declared amount, description keywords)
       ├─ Document agent → ev-pdf-*    (regex/pypdf on .txt/.pdf: reference, zone, amount, estimate date) → extraction_failed
       ├─ Image agent    → ev-image-*  (baseline: rasterize SVG and classify damage zone/severity;
       │                                upgrade: YOLO/segmentation fine-tuned on VehiDE, measured on a held-out split)
       └─ Policy/contract agent → ev-contract-* (policy dates and coverage from policies.json;
                                    clause retrieval: split auto-policy-synthetic.md per "## Clause", BM25 (+ optional bge embeddings))
  └─ 3. EvidenceStore (validated against contracts/evidence-store.schema.json + Pydantic mirror)
  └─ 4. Consistency auditor (rules)  → date order (estimate vs incident vs declared_at), amount gap, damage zone vs description,
  │                                    missing required evidence → consistency.status / issues
  └─ 5. Fraud aggregator (weighted, explainable rules → fraud.score + signals; optional GBM on the Kaggle FraudFound_P data)
  └─ 6. Blind arbiter → receives ONLY the EvidenceStore JSON plus clause texts. Rule-based decision table first;
  │                     optional LLM with structured output. Then a citation validator: every ev-* must exist, every C-xx must
  │                     exist in the contract → else citation_invalid, regenerate (max N), then needs_human_review
  └─ 7. Output: results/<claim_id>.decision.json + evidence-store.json + draft letter (template) + run trace/metrics
```

Proposed decision precedence. It reproduces all 4 expected outcomes, but needs confirmation (§9):

1. `invalid_input` or unrecoverable extraction → `needs_human_review`.
2. The incident type is not covered by the policy, or hits exclusion C-02 → `not_covered`, `automatic` (case 004).
3. Required evidence is missing (C-03) → `undetermined`, `human_review`, fraud `unknown`. Do not infer fraud from absent pieces (case 002).
4. Material contradictions (C-04) → `undetermined`, `fraud_review`, fraud `high`, with signals listed and no accusation (case 003).
5. Otherwise, within policy dates and consistent (C-01) → `covered`, `automatic`, with `eligible_amount_eur = estimate − deductible` (C-05) (case 001).

Evaluation harness:

- run the 4 dev cases, our own hidden synthetic split and the perturbation generator (drop attachment, shift date, corrupt file, change amount);
- report the metrics in §6.3 to `results/metrics.json`;
- measure latency per step;
- compute cost from token counts, or 0 € for a local model.

A UI (Streamlit or Next.js review portal) is optional. A CLI plus a JSON and Markdown report is enough for the base and intermediate levels.

## 9. Risks and open questions

1. **Two incompatible claim formats** (§5.1) and no input schema. Which one will the evaluator's hidden or perturbed cases use? *Not specified.* Mitigation: support both.
2. **Policy ID mismatch.** `data/sample-claim/claim.json` references `POL-SYN-001`, which does not exist in `policies.json` (whose IDs are `POL-SYN-AUTO-00X`). `expected-evidence-store.json` also cites `policy-synthetic-001#dommages-collision`, which matches no file. The sample claim must therefore rely on its embedded `policy` object.
3. **CLM-SYN-004 contains the same contradictions as CLM-SYN-003, but the expected fraud risk is `low`:**
   - its only attachment is the body-damage estimate (`aile avant gauche et portiere avant gauche`, 1850 €, dated 2026-11-18);
   - the claim is an engine failure on 2026-11-28 for 3100 €.

   A naive contradiction rule would send 004 to fraud review. We need an explicit precedence rule (exclusion first) and must document it. *Clarify with organizers.*
4. **CLM-SYN-002 also has a hidden conflict.** "Front impact" is declared, but the only image (`damage-front-bumper.svg`) shows "aucun dommage notable". The expected outcome is still `human_review` with fraud `unknown`, not fraud review. So missing evidence must take precedence over image-vs-description contradictions.
5. **The same estimate `DEV-001` is reused in claims 001, 003 and 004.** A "duplicate document across claims" fraud signal would fire everywhere. This is a dataset artifact, not a real signal.
6. **Citation ID formats conflict.** `README.md` says every decision statement must cite an existing `evidence_id` (pattern `^ev-…`). But the expected citations are clause IDs `C-01`…`C-05`, which do not match that pattern. Proposal: cite both, and validate `ev-*` against the EvidenceStore and `C-*` against the contract. Alternatively, also store clauses as `contract` evidences (for example `ev-contract-c-01`).
7. **Citation sets differ between files.** For CLM-SYN-003, `EVALUATOR_GUIDE.md` requires `C-04`, while `expected-results.json` requires `C-01` and `C-04`. Citing both satisfies both.
8. **Mapping a numeric `fraud_score` to the labels `low` / `high` / `unknown`:** thresholds *not specified*. We must choose and justify a review threshold.
9. **Field names differ.** `decision` in `RESULTS_EXPECTATIONS.md` vs `coverage_decision` in `expected-results.json`. Allowed if documented.
10. **Primary image dataset is inconsistent.** `README.md` and `data/vehide/README.md` say **VehiDE** is the main dataset. `DATASETS.md` says "**CarDD** - recommande pour ce hackathon" and "Le dataset CarDD est la meilleure source". Either is allowed; CarDD needs a licence form.
11. **The `.gitignore` does not exclude `data/vehide/`.** It only ignores `data/raw/`, yet the VehiDE instructions extract 2.35 GB into `data/vehide/`. Add `data/vehide/*` with `!data/vehide/README.md` before downloading, or we risk committing forbidden data.
12. **The sample images are SVG files whose `<title>`, `<desc>` and visible text state the answer.** Reading that text is parsing, not vision. Be transparent about it in the report, and measure real vision quality on VehiDE.
13. **The "PDF" is a `.txt`.** Attachment `type: "pdf"` points to `repair-estimate.txt`. Support both `.txt` and real PDFs (pypdf).
14. **No claim history data** exists, although C-04 mentions "available history". The fraud aggregator relies only on intra-claim signals, unless we use the Kaggle tabular fraud data as a separate, measured model.
15. **Only 4 labelled cases.** Fraud precision, recall and F1 need more labels. We must generate our own synthetic hidden split and keep it separate from tuning. The fiche mentions a protected reference set of **200 claims**; whether organizers will run one on our system is *not specified*.
16. **Repo remote mismatch.** This local clone's `origin` is `github.com/Totito3GG/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`, but `COLLABORATION.md` says push to `BendaoudHamza/Hackathon_src`. Confirm the target repo, our team number and Write access.
17. **LLM provider.** The fiche says "Un fournisseur de modele de langage : model local", while `README.md` says an LLM is optional. `.env.example` has no `LLM_BASE_URL` for a local endpoint. We may add one and must document it.
18. **Fiche projet anomalies.** Section numbering jumps from 7 to 10 (sections 8–9 are missing). It also contains a drafting remnant ("Le fichier d'exemple d'environnement que je vais fournir par la suite"). The domain classifier covers auto / habitation / responsabilite / sante, but the schema `domain` enum is only `auto`.
19. **Not specified anywhere:**
    - deadline;
    - demo environment (local laptop or hosted);
    - draft letter format and language (French vs English: the contract is in English, the sample claim in French);
    - error state output format;
    - how `eligible_amount_eur` is chosen when the declared amount and the estimate differ.

## 10. Priority plan

**Phase 0: setup (first hour)**

- Create branch `team-XX`, add `data/vehide/*` to `.gitignore`, and create `.env` from `.env.example`.
- Set up `pyproject.toml` / `requirements.txt` with pydantic, jsonschema, pytest and pypdf.

**Phase 1: end-to-end deterministic baseline.** Target: the 4 cases pass and the 9–17 band of "Fonctionnement" is secured.

1. Pydantic models: `ClaimInput` (normalizes format A and B), `Evidence`, `EvidenceStore` (mirrors the JSON Schema and is validated against it), `Decision`.
2. Intake validator with `invalid_input` and per-file checks.
3. Form agent, document agent (txt/pdf regex extraction) and a basic image agent (SVG metadata or raster heuristics, documented as a placeholder).
4. Policy lookup plus clause loader (split the contract by `## Clause`), with simple keyword/BM25 retrieval.
5. Rule-based consistency auditor, fraud aggregator (weighted signals → score) and blind arbiter, using the precedence table in §8.
6. Citation validator that rejects unknown `ev-*` / `C-*` IDs and records `citation_invalid`.
7. CLI: `python -m vericlaim run <claim>` writes `results/<id>.decision.json` and `results/<id>.evidence-store.json`. Also commit `results/example-decision.json`.
8. pytest: the 4 expected outcomes, one perturbation (missing file), the citation validator rejecting a fake ID, and the arbiter running with raw files removed.

**Phase 2: measurement.** Target: the "Evaluation" (15) and "Tracabilite" (10) criteria.

9. Perturbation generator (drop attachment, shift date, corrupt file, inflate amount) and a synthetic hidden split, generated with a fixed seed and kept apart from development.
10. Metrics script producing:
    - decision accuracy, routing precision and human-review rate;
    - invalid-citation rate (= 0);
    - extraction exact match;
    - fraud confusion matrix, precision, recall and F1;
    - per-agent failure rate;
    - latency mean and p95;
    - cost per claim.

    Output goes to `results/metrics.json` plus a Markdown report.

**Phase 3: real multimodality.** Target: the "Multimodal" criterion (20).

11. Image agent on real photos: download VehiDE, fine-tune or zero-shot (YOLO / YOLO-World / a vision-language model) for damage type and zone, and report mAP or accuracy on a held-out split. Plug it into the same `ev-image-*` interface.
12. Cross-modal conflict detection (image zone vs description vs estimate zone), with documented behaviour.

**Phase 4: polish and stretch goals**

13. Optional LLM arbiter or explanation writer (LiteLLM, local model) behind the citation validator with a regenerate loop. Count regenerations.
14. Draft settlement letter (template, optionally rewritten by the LLM, quoting only validated evidence).
15. Simple review UI (Streamlit or FastAPI + page) showing the claim, EvidenceStore, decision, citations and fraud signals.
16. Optional: Langfuse tracing, a tabular fraud model on the Kaggle `FraudFound_P` data, and audio via Whisper.
17. Team README covering install, run, architecture, deterministic vs probabilistic parts, limits, cost, latency and dataset licences. Prepare the 5–8 minute demo with one normal case (001), one suspicious case (003) and one degraded case.
