# VeriClaim - Equipe Netro (branche `BRANCH_Netro`)

Prototype qui transforme un dossier de sinistre automobile (formulaire + photos + devis) en
**decision tracable** : chaque conclusion cite des preuves (`evidence_id`) et des clauses du
contrat, le score de fraude est explique signal par signal, et tout cas ambigu ou suspect part
en **revue humaine**. Niveau vise : **avance** (chaine multimodale, orchestration parallele,
arbitre aveugle prouve par un test, portail de revue, tableau de bord d'evaluation).

> Donnees 100 % synthetiques ou publiques. Aucune donnee personnelle, aucun secret, aucune
> API payante. Le texte d'origine du kit de l'organisateur est conserve dans
> [docs/KIT_ORGANISATEUR.md](docs/KIT_ORGANISATEUR.md).

## Sommaire

1. [Resultats en bref](#resultats-en-bref)
2. [Installation](#installation-windows-git-bash--identique-sous-linuxmacos)
3. [Lancer](#lancer)
4. [Structure du depot](#structure-du-depot)
5. [Architecture](#architecture)
6. [Questions de soutenance](#questions-de-soutenance)
7. [Evaluation (protocole)](#evaluation-protocole)
8. [Limites connues](#limites-connues)
9. [Donnees, modeles et licences](#donnees-modeles-et-licences)
10. [Equipe](#equipe)

## Resultats en bref

| Dossier | Decision | Route | Risque fraude (score) | Montant | Clauses citees | Attendu |
|---|---|---|---|---|---|---|
| CLM-SYN-001 | covered | automatic | low (0.00) | 1 550 EUR | C-01, C-05 | conforme |
| CLM-SYN-002 | undetermined | human_review | unknown (0.13) | - | C-03 | conforme |
| CLM-SYN-003 | undetermined | fraud_review | high (0.69) | - | C-01, C-04 | conforme |
| CLM-SYN-004 | not_covered | automatic | low (0.00) | - | C-02 | conforme |

| Mesure | Resultat |
|---|---|
| 4 cas de l'organisateur | 4/4 conformes |
| **Jeu de test cache** (12 dossiers, etiquettes figees avant execution) | **11/12** conformes, **0 paiement automatique a tort** |
| **Jeu tenu a l'ecart** (35 dossiers generes, graine 2026, `evaluation/heldout.py`) | 27/35 au premier passage ; apres fusion des regles, **35/35 sur une nouvelle graine (2027) lancee une seule fois**, 0 paiement automatique a tort |
| Perturbations (11 types appliques aux 4 cas) | 39/39 comportements attendus |
| Decisions sans citation valide | 0 % |
| Citations qui **soutiennent** la conclusion (verification par regles, 51 dossiers) | 274/280 (97,9 %), 6 citations de contexte, **0 contraire** |
| Arbitre defaillant simule (citation inventee) | 4/4 rejetees puis regenerees |
| `data/sample-claim` de l'organisateur | 6/7 faits conformes a `expected-evidence-store.json` |
| Vision YOLOv8n-seg (split test VehiDE, 1 162 images) | mAP50 boites 0.44, masques 0.41 |
| Agent images dans la chaine (1 162 photos test) | dommage detecte sur 84 % des photos endommagees, precision 0.84 / rappel 0.58, 6 % rejetees (floues, tronquees), 158 ms par photo |
| **La vision change-t-elle la decision ?** (ablation, 30 vraies photos) | oui : 4/30 acceptations automatiques avec la vision, 0/30 en vision aveugle ou sans photo ; 0 paiement sans dommage detecte |
| Modele de fraude (fraud_oracle, test separe de 3 084 dossiers) | gradient boosting ROC-AUC 0.82, PR-AUC 0.23 (hasard 0.06) |
| Latence / cout | moyenne 120 ms, p95 187 ms par dossier (CPU, recherche dense incluse), 0 EUR |

Detail : [results/metrics.json](results/metrics.json), [results/holdout_report.json](results/holdout_report.json),
[results/fraud/metrics.json](results/fraud/metrics.json), [results/decisions.json](results/decisions.json),
[results/example-decision.json](results/example-decision.json), [results/letters/](results/letters/),
[results/heldout/report.md](results/heldout/report.md). Rapport complet : [report/rapport-vericlaim.pdf](report/rapport-vericlaim.pdf)
(regenere par `python report/make_report.py`) ; presentation : [report/presentation.pdf](report/presentation.pdf)
(`python report/make_slides.py`).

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
python -m pytest -q                  # 78 tests : 4 cas, perturbations, arbitre aveugle, citations, portail, YOLO
python -m vericlaim                  # 4 dossiers de l'organisateur -> results/
python -m evaluation.run_sample      # data/sample-claim (format de demonstration) -> results/sample-claim-result.json
python -m evaluation.run_holdout     # jeu de test cache -> results/holdout_report.json
python -m evaluation.eval_vision     # agent images sur le split test VehiDE (necessite le dataset)
python -m evaluation.citation_support  # les citations soutiennent-elles la decision ? -> results/citation_support.json
python -m evaluation.metrics         # toutes les metriques -> results/metrics.json
python -m vericlaim.portal           # http://127.0.0.1:8000
```

Portail (barre laterale a gauche) : file de revue ; page de chaque dossier dans l'ordre du deroule de
`SUBMISSION.md` (dossier entrant, sorties des agents, EvidenceStore, decision + citations verifiees +
score de fraude, **cas degrade en un clic** : piece supprimee, date modifiee, fichier illisible) ;
`/tester` pour deposer une vraie photo de dommage (gardee en local dans `results/uploads/`, exclu de
Git) ; `/dashboard` dans l'ordre de `RESULTS_EXPECTATIONS.md` ; `/jury` (lancement, modeles, code a
examiner, questions de soutenance).

Demo avec une vraie photo : `python -m evaluation.demo_photo chemin/vers/photo.jpg`
(la photo n'est jamais copiee dans le depot). Analyser une photo seule :
`python -m vericlaim.agents.image_agent chemin/photo.jpg`.

## Structure du depot

```text
vericlaim/            code du prototype
  agents/             agents specialises, controles croises, arbitre, lettre
  validators/         validation du schema, des citations et de leur soutien
  vision/             conversion VehiDE -> format YOLO
  portal/             portail de revue et tableau de bord (FastAPI)
  orchestrator.py     graphe fixe : agents en parallele, etats d'erreur, latence
evaluation/           scripts de mesure (cas officiels, perturbations, jeux de test, vision)
tests/                tests automatises (pytest)
contracts/            contrat JSON de l'EvidenceStore (organisateur)
data/                 cas synthetiques de l'organisateur + jeu de test cache de l'equipe
models/               detecteur YOLOv8n-seg entraine (le modele de fraude est regenerable)
notebooks/            01 fraude (EDA + modele), 02 EDA VehiDE, 03 entrainement YOLO (Kaggle)
results/              sorties generees : decisions, lettres, metriques, rapports d'evaluation
report/               rapport PDF et presentation
docs/                 kit d'origine de l'organisateur et suivi des consignes
```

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
| `vericlaim/adapters.py` | convertit le format de `data/sample-claim` sans rien inventer | oui |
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
fraude eleve ou contradiction materielle date / montant / gravite / document (revue fraude, C-04), risque moyen ou contradiction, confiance < 0.7, citation
invalide persistante, dossier invalide. Une exclusion contractuelle claire (C-02) ou un sinistre
hors periode reste automatique.

**Signaux de fraude (poids fixes, documentes dans `checks.py`)** : devis date avant le sinistre
(0.35), montant declare > 1.5 x devis (0.30), gravite declaree > gravite visible (0.20), dommage
declare non visible (0.15), texte suspect dans un document (0.15), circonstances inverifiables
(0.10), police de moins de 180 jours (0.10). Seuil de revue fraude : 0.5. Une piece manquante n'est
pas un signal de fraude. Un score n'est jamais presente comme une preuve.

## Evaluation (protocole)

- **Decision, cas de developpement** : les 4 cas de `data/synthetic-dataset`, compares champ par champ
  a `expected-results.json` (les regles ont ete ecrites en connaissant ces cas).
- **Decision, jeu de test cache** : `data/holdout-dataset`, 12 dossiers nouveaux (PDF, francais, vol,
  bris de glace, hors periode, scan illisible, injection...). Etiquettes ecrites a partir du seul
  contrat et figees avant la premiere execution (empreinte SHA-256 dans son README). Ecart rapporte
  tel quel : HLD-012 part en revue humaine au lieu d'un paiement automatique (police de moins de
  180 jours jugee « ambigue ») - erreur prudente, jamais l'inverse.
- **Jeu tenu a l'ecart (35 dossiers)** : `python -m evaluation.heldout` genere 35 dossiers nouveaux
  (graine 2026) en 7 familles tirees des clauses (couvert normal, piece manquante, contradictions
  multiples ou uniques, exclusion panne, hors periode, image incoherente). Premier passage : 27/35 ;
  les ecarts venaient de regles deja ecrites sur une autre branche et pas encore fusionnees. Apres
  fusion : 35/35, 0 plantage, 0 paiement automatique a tort, taux de revue humaine 51,4 % pour 51,4 %
  attendus ([results/heldout/report.md](results/heldout/report.md)). Ce 35/35 n'est donc pas un
  premier passage a l'aveugle. Le premier passage est conserve dans `results/heldout/premiere-execution/`.
  Mesure independante apres fusion : `python -m evaluation.heldout --seed 2027`, 35 autres dossiers
  jamais vus, lancee une seule fois sans retoucher les regles : **35/35**, 0 plantage, 0 paiement
  automatique a tort ([results/heldout/seed-2027/report.md](results/heldout/seed-2027/report.md)).
- **Faux positifs et faux negatifs** : faux positif prudent HLD-012 (couvert, mais police recente :
  revue humaine) ; le modele de fraude laisse passer 108 fraudes sur 185 (faux negatifs) et envoie 310
  dossiers honnetes en revue (faux positifs) : il priorise la revue, il ne refuse jamais.
- **Robustesse** : 11 perturbations appliquees aux 4 cas (`evaluation/perturbations.py`) : piece
  supprimee, fichier illisible, format non supporte, hors periode, devis anterieur, montant gonfle,
  injection de texte, champ manquant, photo floue, JPEG tronque, detecteur indisponible. Pannes
  comptees par etape.
- **Citations** : existence de chaque citation, clauses attendues citees, arbitre volontairement
  defaillant pour mesurer le rejet et la regeneration. En plus, `vericlaim/validators/support.py`
  verifie par regles que chaque citation **soutient** la decision (fonction de la clause, attributs de
  la preuve : un dossier couvert ne peut pas s'appuyer sur une photo sans dommage) : 274/280 sur les
  51 dossiers des trois jeux, 0 citation contraire, 6 de contexte (la photo d'un dossier dont le devis
  manque) ([results/citation_support.json](results/citation_support.json)). Ces regles sont ecrites par
  l'equipe : elles reperent une citation contraire ou hors sujet, pas une nuance.
- **Fraude** : `fraud_oracle.csv` (15 419 dossiers, 6 % de fraudes), decoupage stratifie 60/20/20
  (graine 42), seuil choisi sur la validation, test utilise une seule fois ; 3 modeles compares
  (reference naive, regression logistique, gradient boosting). Gradient boosting : ROC-AUC 0.82,
  PR-AUC 0.23 (hasard 0.06), 77 fraudes detectees sur 185 pour 310 dossiers honnetes en revue. Les
  donnees confirment les signaux « police recente » et « circonstances inverifiables »
  ([notebooks/01_fraud_eda_model.ipynb](notebooks/01_fraud_eda_model.ipynb),
  [results/fraud/metrics.json](results/fraud/metrics.json)).
- **Vision** : validation officielle VehiDE coupee 50/50 (seed 42) en val (early stopping) et test.
  `eval_vision.py` mesure en plus l'agent complet au niveau image (rejets qualite, JPEG tronques,
  precision/rappel par classe, latence CPU).
  Resultat sur les 1 162 photos test : 6 % rejetees et expliquees (floues, trop petites, 29 JPEG
  tronques dans le dataset), au moins un dommage detecte sur 84,1 % des photos endommagees,
  precision 0.84 et rappel 0.58 au niveau image (meilleure classe : vitre brisee, F1 0.89 ; plus
  faible : bosse, rappel 0.40), 158 ms par photo en moyenne (p95 247 ms) sur CPU
  ([results/vision/eval_pipeline.json](results/vision/eval_pipeline.json)).
- **Ablation vision** (`python -m evaluation.ablation_vision --limit 30`) : le dossier CLM-SYN-001 est
  rejoue avec 30 vraies photos du test VehiDE, avec la vraie vision (A), un detecteur aveugle (B) et
  sans photo (C), toutes les autres pieces identiques. Avec la vision, 4 dossiers sont acceptes
  automatiquement (1 550 EUR) : ceux ou le dommage est detecte avec une confiance >= 0.7 (moyenne
  0.81). Les 26 autres partent en revue humaine (detection absente ou incertaine, confiance moyenne
  0.46). En B et en C, 30/30 en revue humaine. La vision change donc la route dans 4 dossiers sur 30,
  et aucun paiement automatique n'a lieu sans dommage detecte
  ([results/vision/ablation.json](results/vision/ablation.json)). Ce test a revele un defaut, corrige
  et couvert par un test : une vraie photo sans aucun dommage detecte etait acceptee automatiquement.
- **Exploitation** : latence moyenne et p95 par dossier et par etape, taux d'echec par agent.

## Limites connues

- Peu de dossiers etiquetes (4 + 12), ecrits par l'equipe : chiffres indicatifs. La fiche projet
  prevoit 200 dossiers ecrits par un tiers ; c'est la prochaine etape.
- Poids de fraude fixes a la main. Le modele appris sur `fraud_oracle.csv` (ROC-AUC 0.82, precision
  0.20) n'est pas branche sur la decision : ses variables (garantie, responsabilite, tranches
  d'anciennete) n'existent pas dans les dossiers synthetiques. Il sert a mesurer et a verifier le sens
  des regles : 2 signaux confirmes, l'historique de sinistres ecarte car contredit par les donnees.
- Vision : rappel faible sur les petites rayures et bosses (0.27 et 0.23 au niveau objet) ; le detecteur
  ne localise pas la piece du vehicule. Sur vraies photos, seules 4 sur 30 atteignent la confiance
  requise pour un paiement automatique : le systeme reste prudent, au prix d'un taux de revue eleve. Les JPEG tronques sont rejetes (`low_quality`).
- Recherche contrat : sur ce petit contrat, vol et bris de glace remontent C-01 ; l'arbitre verifie
  donc toujours la garantie dans la police.
- Contrat synthetique de 5 clauses seulement : la recherche de clauses (BM25 + dense) y est peu mise a
  l'epreuve ; elle est concue pour un contrat reel de plusieurs dizaines de pages.
- Extraction du devis par expressions regulieres : un devis a la mise en page inhabituelle donne
  `extraction_failed` et part en revue humaine.
- `data/sample-claim` ne fournit pas les dates de la police : la periode n'est pas verifiable, le dossier
  part en revue humaine (au lieu d'une acceptation).
- Pas de modalite audio, pas de modele de langage : arbitre par regles, choisi pour qu'aucune decision
  ne puisse s'appuyer sur une information inventee.

## Donnees, modeles et licences

| Ressource | Usage | Licence |
|---|---|---|
| [VehiDE](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) (hendrichscullen) | entrainement et test du detecteur | Apache 2.0 (page Kaggle) - non commite |
| [Vehicle Insurance Claim Fraud Detection](https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection) (shivamb) | modele de fraude tabulaire | CC0 (page Kaggle) - non commite |
| `data/synthetic-dataset`, `data/sample-claim` | cas de test | fournis par l'organisateur |
| [Ultralytics YOLOv8](https://github.com/ultralytics/ultralytics) | detection et segmentation | AGPL-3.0 |
| [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | recherche dense | Apache 2.0 |
| rank-bm25, FastAPI, Pydantic, pypdf, scikit-learn | BM25, portail, schemas, PDF, modele de fraude | licences libres (Apache 2.0 / MIT / BSD) |
| `data/holdout-dataset` | jeu de test cache | cree par l'equipe, entierement fictif |

Les datasets externes sont telecharges localement (`data/vehide/`, `data/raw/`) et exclus par `.gitignore`.

## Equipe

- Ayach - vision et images (VehiDE, YOLOv8n-seg, agent images), orchestration, arbitre, portail.
- Fatima Zahrae Ahannuk - modele de fraude tabulaire (notebook, `results/fraud/`) et jeu tenu a
  l'ecart de 35 dossiers (`evaluation/heldout.py`, `results/heldout/`).
