# VeriClaim - Equipe Netro (branche `BRANCH_Netro`)

Prototype qui transforme un dossier de sinistre automobile (formulaire + photos + devis) en
**decision tracable** : chaque conclusion cite des preuves (`evidence_id`) et des clauses du
contrat, le score de fraude est explique signal par signal, et tout cas ambigu ou suspect part
en **revue humaine**. Niveau vise : **avance** (chaine multimodale, orchestration parallele,
arbitre aveugle prouve par un test, portail de revue, tableau de bord d'evaluation).

> Donnees 100 % synthetiques ou publiques. Aucune donnee personnelle, aucun secret, aucune
> API payante. Le texte d'origine du kit de l'organisateur est conserve dans
> [docs/KIT_ORGANISATEUR.md](docs/KIT_ORGANISATEUR.md).

## Resultats en bref

| Dossier | Decision | Route | Risque fraude (score) | Montant | Clauses citees | Attendu |
|---|---|---|---|---|---|---|
| CLM-SYN-001 | covered | automatic | low (0.00) | 1 550 EUR | C-01, C-05 | conforme |
| CLM-SYN-002 | undetermined | human_review | unknown (0.13) | - | C-03 | conforme |
| CLM-SYN-003 | undetermined | fraud_review | high (0.69) | - | C-01, C-04 | conforme |
| CLM-SYN-004 | not_covered | automatic | low (0.00) | - | C-02 | conforme |

- 4/4 cas conformes a `expected-results.json`, 8/8 perturbations gerees, 0 % de decisions sans citation valide.
- Arbitre defaillant simule : 4/4 citations inventees rejetees puis decision regeneree identique.
- Vision (YOLOv8n-seg sur VehiDE, split test de 1 162 images jamais vues) : mAP50 boites 0.44, masques 0.41.
- Fraude tabulaire (`fraud_oracle.csv`, 15 419 dossiers, 6 % de fraudes, test separe de 3 084 dossiers) : gradient boosting ROC-AUC 0.82, PR-AUC 0.23 (hasard 0.06), 77 fraudes detectees sur 185 pour 310 dossiers honnetes en revue. Les donnees confirment les signaux « police recente » et « circonstances inverifiables ». Detail : [notebooks/01_fraud_eda_model.ipynb](notebooks/01_fraud_eda_model.ipynb), [results/fraud/metrics.json](results/fraud/metrics.json).
- Latence : quelques ms par dossier une fois le modele de recherche charge (CPU), cout 0 EUR.

Detail : [results/metrics.json](results/metrics.json), [results/decisions.json](results/decisions.json),
[results/example-decision.json](results/example-decision.json), [results/letters/](results/letters/).

## Installation (Windows, Git Bash ; identique sous Linux/macOS)

```bash
python -m venv .venv
source .venv/Scripts/activate          # Linux/macOS : source .venv/bin/activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

Le modele de vision entraine est fourni : `models/vehide_yolov8n_seg_best.pt`.
Le modele de recherche dense (`all-MiniLM-L6-v2`) se telecharge au premier lancement ; hors ligne,
la recherche passe automatiquement en BM25 seul (`--no-dense`).

## Lancer

```bash
python -m pytest -q                 # 63 tests : 4 cas, perturbations, arbitre aveugle, citations, portail
python -m vericlaim                 # traite les 4 dossiers, ecrit results/
python -m evaluation.metrics        # ecrit results/metrics.json
python -m vericlaim.portal          # http://127.0.0.1:8000 (revue) et /dashboard (evaluation)
```

Analyser une photo seule : `python -m vericlaim.agents.image_agent chemin/photo.jpg`.

## Architecture

```text
dossier -> intake (validation)
             |
             v   en parallele (ThreadPoolExecutor)
   form_agent | image_agent (YOLOv8n-seg / SVG) | document_agent (txt, pdf)
             |
             v
        EvidenceStore (schema Pydantic + contrat JSON de l'organisateur)
             |
             v   en parallele
   contract_agent (RAG hybride BM25 + dense)  |  fraud_agent (signaux ponderes)
             |
             v
   consistency_agent -> arbiter (AVEUGLE : copie JSON du store seulement)
             |
             v
   validateur de citations (rejet + regeneration) -> letter_writer -> portail de revue
```

| Module | Role | Deterministe ? |
|---|---|---|
| `vericlaim/agents/intake.py` | champs, dates, police connue, pieces presentes et supportees | oui |
| `vericlaim/agents/form_agent.py` | formulaire et police -> preuves `ev-form-*`, `ev-policy-*` | oui |
| `vericlaim/agents/image_agent.py` | qualite photo + YOLOv8n-seg (7 classes de dommages) -> `ev-image-*` | modele appris |
| `vericlaim/agents/document_agent.py` | devis : montant, date, zone, reference, texte suspect -> `ev-pdf-*` | oui |
| `vericlaim/agents/contract_agent.py` | decoupe en clauses, BM25 + embeddings, questions fixes -> `ev-contract-c-0x` | dense = probabiliste |
| `vericlaim/agents/checks.py` | controles croises entre modalites, chacun avec ses preuves | oui |
| `vericlaim/agents/fraud_agent.py` | score = 1 - prod(1 - poids x confiance) | oui |
| `vericlaim/agents/consistency_agent.py` | consistent / ambiguous / inconsistent | oui |
| `vericlaim/agents/arbiter.py` | 7 regles ordonnees, ne lit que l'EvidenceStore | oui |
| `vericlaim/validators/citations.py` | rejette toute citation absente du store ou du contrat, regenere | oui |
| `vericlaim/orchestrator.py` | graphe fixe, pannes -> etats d'erreur, latence par etape | oui |
| `vericlaim/portal/app.py` | file de revue, dossier, decision humaine journalisee, tableau de bord | - |

Etats d'erreur : `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`,
`needs_human_review`. Le graphe va toujours jusqu'au bout et produit une decision exploitable.

## Questions de soutenance

**Qu'est-ce qui est deterministe ?** Tout sauf le detecteur d'images et la partie dense de la
recherche contrat. L'orchestrateur, l'arbitre, le score de fraude et le validateur sont du code.

**Comment l'arbitre est-il empeche d'utiliser une piece brute ?** Sa signature est
`decide(store, rejected)` : il ne recoit qu'une copie reconstruite depuis le JSON de l'EvidenceStore
et ne lit aucun fichier. Le test `test_blind_arbiter_works_without_raw_files` construit le store,
**supprime les pieces**, rejoue l'arbitre et obtient la meme decision.

**Comment detecte-t-on une citation inventee ?** Un `ev-*` doit exister dans le store ; une clause
`C-0x` doit exister dans le contrat et avoir ete retrouvee (`ev-contract-c-0x`). Sinon :
`citation_invalid`, journalisation, regeneration ; si l'erreur persiste, citations retirees et
revue humaine (tests `test_invented_citation_is_rejected_then_regenerated` et suivants).

**Quels cas vont obligatoirement a un humain ?** Piece manquante ou illisible (C-03), risque de
fraude eleve (revue fraude, C-04), risque moyen ou contradiction, confiance < 0.7, citation
invalide persistante, dossier invalide. Une exclusion contractuelle claire (C-02) ou un sinistre
hors periode reste automatique.

**Signaux de fraude (poids fixes, documentes dans `checks.py`)** : devis date avant le sinistre
(0.35), montant declare > 1.5 x devis (0.30), gravite declaree > gravite visible (0.20), dommage
declare non visible (0.15), texte suspect dans un document (0.15), circonstances inverifiables
(0.10), police de moins de 180 jours (0.10). Seuil de revue fraude : 0.5. Une piece manquante n'est
pas un signal de fraude. Un score n'est jamais presente comme une preuve.

## Evaluation (protocole)

- **Decision** : les 4 cas de `data/synthetic-dataset`, compares champ par champ a `expected-results.json`.
- **Robustesse** : 8 perturbations generees (`evaluation/perturbations.py`) : piece supprimee,
  fichier illisible, format non supporte, sinistre hors periode, devis anterieur, montant gonfle,
  injection de texte, champ obligatoire manquant.
- **Citations** : existence de chaque citation, clauses attendues citees, arbitre volontairement
  defaillant pour mesurer le rejet et la regeneration.
- **Vision** : validation officielle VehiDE coupee 50/50 (seed 42) en val (early stopping) et test
  (mesure finale, jamais vue). Notebook : `notebooks/03_train_yolo_kaggle.ipynb` (Kaggle, GPU T4).
- **Exploitation** : latence moyenne et p95 par dossier et par etape, taux d'echec par agent.

## Limites connues

- 4 cas synthetiques seulement : les metriques de decision sont indicatives et les regles ont ete
  ecrites en connaissant ces cas. Les perturbations, ecrites ensuite, servent de controle.
- Poids de fraude fixes a la main. Le modele appris sur        `fraud_oracle.csv` (ROC-AUC 0.82) n'est pas
  branche sur la decision : ses variables (garantie, responsabilite, tranches d'anciennete) n'existent
  pas dans les dossiers synthetiques. Il sert a mesurer et a verifier le sens des regles : 2 signaux
  confirmes, l'historique de sinistres ecarte car contredit par les donnees.
- Vision : rappel faible sur les petites rayures et bosses (0.27 et 0.23) ; le detecteur ne localise
  pas la piece du vehicule. Les photos tronquees (JPEG corrompus) ne sont pas encore filtrees.
- Recherche contrat : sur ce petit contrat, vol et bris de glace remontent C-01 ; l'arbitre verifie
  donc toujours la garantie dans la police.
- Extraction du devis par expressions regulieres : un devis a la mise en page inhabituelle donne
  `extraction_failed` et part en revue humaine.
- Pas de modalite audio.

## Donnees, modeles et licences

| Ressource | Usage | Licence |
|---|---|---|
| [VehiDE](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) (hendrichscullen) | entrainement et test du detecteur | Apache 2.0 (page Kaggle) - non commite |
| [Vehicle Insurance Claim Fraud Detection](https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection) (shivamb) | modele de fraude tabulaire | CC0 (page Kaggle) - non commite |
| `data/synthetic-dataset`, `data/sample-claim` | cas de test | fournis par l'organisateur |
| [Ultralytics YOLOv8](https://github.com/ultralytics/ultralytics) | detection et segmentation | AGPL-3.0 |
| [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | recherche dense | Apache 2.0 |
| rank-bm25, FastAPI, Pydantic, pypdf | BM25, portail, schemas, PDF | licences libres (Apache 2.0 / MIT / BSD) |

Les datasets externes sont telecharges localement (`data/vehide/`, `data/raw/`) et exclus par `.gitignore`.

## Equipe

- Vision et images (VehiDE, YOLOv8n-seg, agent images) - membre A.
- Fraude tabulaire et coeur de decision - membre B.
