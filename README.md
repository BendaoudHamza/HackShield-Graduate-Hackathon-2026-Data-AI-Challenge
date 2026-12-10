<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/vericlaim-logo-dark.svg">
  <img src="assets/vericlaim-logo.svg" alt="VeriClaim" height="48">
</picture>

# VeriClaim - team reLU

Explainable, traceable triage of auto-insurance claims: each claim file becomes a decision (`covered` /
`not_covered` / `undetermined`), a route (`automatic` / `human_review` / `fraud_review`), an explainable fraud-risk
score, and a citation (evidence id or contract clause) for every statement. Deterministic, local and free to run by
default. Design: [docs/PLAN.md](docs/PLAN.md). Kit normalisation choices: [docs/DECISIONS.md](docs/DECISIONS.md).

## Quick start

```sh
pip install uv
uv venv --python 3.12 .venv
uv pip install --python .venv -e ".[dev,api]"      # api: FastAPI, needed by tests/test_api.py and test_failure_points.py
uv pip install --python .venv -e ".[vision]"   # optional: damage detector on raster photos (ultralytics, CPU)

# the 4 kit cases -> results/cases/<claim_id>/{decision,evidence_store,trace}.json + letter_fr.md
.venv/Scripts/vericlaim run --claims data/synthetic-dataset/claims.json \
    --policies data/synthetic-dataset/policies.json --out results/cases     # Linux/macOS: .venv/bin/vericlaim

# blind arbiter: decide again from the EvidenceStore JSON alone (no raw files)
.venv/Scripts/vericlaim arbitrate results/cases/CLM-SYN-003/evidence_store.json

# citation validator (exit code 1 if any citation is invalid)
.venv/Scripts/vericlaim validate results/cases/CLM-SYN-001/decision.json results/cases/CLM-SYN-001/evidence_store.json

.venv/Scripts/python -m pytest        # 4 kit cases, blind arbiter, citation validator, perturbations
```

Vision needs the optional extra: `uv pip install --python .venv -e ".[vision]"` (or `pip install -e ".[vision]"`).
Without it, or if `models/vehide_yolo26s.pt` does not match `models/weights.sha256`, raster photos are recorded as
"not analysed": the stage message gives the reason and the photo never counts as support. The kit's images are SVGs,
so the 4 kit cases do not depend on it. Details: [eval/vision/README.md](eval/vision/README.md).

Review UI (reads precomputed files only, so the demo needs no OCR or model at run time):

```sh
uv pip install --python .venv -e ".[ui,ocr,photos,fixtures]"
.venv/Scripts/python ui/precompute.py            # kit cases + 11 demo scenarios -> results/cases, results/demo
.venv/Scripts/python eval/fraud_sensitivity.py   # dashboard data -> results/eval/public4/
.venv/Scripts/streamlit run ui/app.py            # page 1: claim review, page 2: evaluation dashboard
```

| Case | Decision | Route | Fraud risk | Clauses cited | Eligible |
|---|---|---|---|---|---|
| CLM-SYN-001 | covered | automatic | low (0.00) | C-01, C-05 | 1550 EUR (1850 - 300) |
| CLM-SYN-002 | undetermined | human_review | unknown | C-03 | - |
| CLM-SYN-003 | undetermined | fraud_review | high (0.87) | C-01, C-04 | - |
| CLM-SYN-004 | not_covered | automatic | low (0.00) | C-02 | - |

Demo script (the five steps of `SUBMISSION.md`): [docs/DEMO.md](docs/DEMO.md).
Project report (PDF, 15 pages): [docs/report/VeriClaim-report-reLU.pdf](docs/report/VeriClaim-report-reLU.pdf); rebuild it
from the committed results with `python docs/report/build.py` (needs Edge or Chrome, no Node).

## Evaluation

Protocol, labels and every number: [eval/PROTOCOL.md](eval/PROTOCOL.md). The labels are written by hand from the
policy, never by running the pipeline; the hidden split was generated after the `rules-freeze` tag and run once.

```sh
uv pip install --python .venv -e ".[dev,ocr,fixtures]"   # OCR and PDF fixtures for the document perturbations

# kit (regression) and dev (the only split used for tuning)
.venv/Scripts/python -m eval.run_eval --claims data/synthetic-dataset \
    --labels data/synthetic-dataset/expected-results.json --out results/eval/public4
.venv/Scripts/python -m eval.run_eval --claims eval/splits/dev --out results/eval/dev

# hidden: case files are not committed, regenerate them (labels are identical to eval/splits/hidden/labels.json;
# only created_at in MANIFEST.json changes: `git checkout eval/splits` restores it, same for docpert below)
.venv/Scripts/python -m eval.generator.generate --split hidden --seed 20261210 --base-draws 12 --pert-draws 6 \
    --variant-draws 8 --out eval/splits/hidden
.venv/Scripts/python -m eval.run_eval --claims eval/splits/hidden --out results/eval/hidden

# document perturbations: text PDF, 200 / 45 DPI scans, truncated PDF (case files regenerated too)
.venv/Scripts/python -m eval.doc_perturbations --seed 20261211 --draws 6 --out eval/splits/docpert
.venv/Scripts/python -m eval.run_eval --claims eval/splits/docpert --out results/eval/docpert

# field extraction exact match, ablations, figures
.venv/Scripts/python -m eval.field_extraction --labels eval/splits/dev/labels.json --outputs results/eval/dev
.venv/Scripts/python -m eval.ablations
.venv/Scripts/python -m eval.figures results/eval/dev
```

| Split | Cases | Decision | Route | Ambiguous to review | Citation validity | Required citations | Fraud P / R |
|---|---:|---:|---:|---:|---:|---:|---|
| public4 (kit) | 4 | 100% | 100% | 100% | 100% | 100% | 100% / 100% |
| dev | 54 | 100% | 100% | 100% | 100% | 100% | 100% / 100% |
| hidden | 184 | 100% | 100% | 100% | 100% | 95% (labels v1), 100% (labels v2, D-26) | 100% / 100% |
| docpert | 24 | 100% | 100% | 100% | 100% | 100% | no fraud case |

These numbers show that the pipeline follows the policy it was built from, on synthetic claims; they do not show that
it generalises to real claims (PROTOCOL section 3). Field extraction is exact on `.txt` quotes, but a 45 DPI scan reads
1 amount in 6 (all six go to human review). Citation support (manual audit, 43 statements): 72% fully supported, 28% partly (one fact's evidence cited in another reason), none unsupported; one reviewer, no inter-rater agreement measured. Cost per claim is 0 EUR (no LLM stage). Vision: fine-tuned YOLO26s mAP50
0.503 on the VehiDE test split vs 0.008 zero-shot (VehiDE images: non-commercial research and education only).

Where to look during a review:

| What | Where |
|---|---|
| EvidenceStore schema | `vericlaim/models/evidence.py` (dump validates against `contracts/evidence-store.schema.json`) |
| Citation validator | `vericlaim/citations/validator.py` |
| Orchestrator and error states | `vericlaim/orchestrator.py` |
| Fraud score and signals | `vericlaim/fraud/aggregator.py` |
| Blind arbiter and decision rules | `vericlaim/arbiter/arbiter.py` |
| Tests (4 cases + perturbations) | `tests/` |

---

# Starter kit (original README)


VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. Licence : Kaggle page tags it Apache 2.0; the images are Flickr/Shutterstock copyright, non-commercial research/education only (see models/MODEL_CARD.md). Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.