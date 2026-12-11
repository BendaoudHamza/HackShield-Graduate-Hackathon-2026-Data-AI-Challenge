# VeriClaim Hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

## En bref — équipe OUTMAN OUSSAMA

| | |
| --- | --- |
| **Ce que fait VeriClaim** | Chaque pièce du dossier (déclaration, devis texte ou scanné, photos, contrat) devient une preuve numérotée. Un arbitre décide à partir de ce registre seul, cite ses preuves et ses clauses, et confie le dossier à un humain dès qu'il y a un doute ou un risque de fraude. |
| **Cas officiels** | 4 / 4 décisions conformes ; 9 / 9 dossiers perturbés ; 100 % des citations vérifiées dans le registre |
| **Tests** | 56 tests automatiques, dont 13 qui pilotent l'interface Streamlit |
| **Fraude** | 4 règles explicables ; sur 240 dossiers générés : précision 0,70, rappel 0,68 ; un score élevé mène à une revue, jamais à un refus |
| **Photos réelles (VehiDE)** | Sur 40 photos tenues à part : détecteur classique 0 zone juste ; YOLOv8n affiné 31 justes sur 47 (précision 0,66, rappel 0,27). Il ne décide de rien |
| **Exécution** | 100 % local, aucun appel externe, environ 1 ms par dossier sans OCR |
| **Limites** | Détaillées et chiffrées dans [`LIMITES.md`](LIMITES.md) et le rapport |

- Rapport PDF : [`rapport/Rapport_VeriClaim_BRANCH_OUTMAN_OUSSAMA.pdf`](rapport/Rapport_VeriClaim_BRANCH_OUTMAN_OUSSAMA.pdf)
- Interface : `streamlit run streamlit_app.py`, puis http://localhost:8501
- Démonstration autonome : `python -m tools.demo --output demo-results`, puis ouvrir `demo-results/demo.html`

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Prototype local

Avec Python 3.11 ou ultérieur, depuis la racine du dépôt :

```bash
python -m pip install -r requirements.txt
python tools/setup_ocr.py
python -m vericlaim CLM-SYN-001
python -m unittest discover -s tests -v
```

La commande retourne l'EvidenceStore et la décision en JSON. Elle traite les
formulaires de `data/synthetic-dataset/claims.json`, les polices du même pack et
les devis texte ou PDF référencés. Pour un PDF contenant du texte, les preuves
indiquent les pages qui portent la date et le montant TTC. Le moteur OCR local
MuPDF/Tesseract lit les pages scannées en français et en anglais à 250 dpi.
Les numéros de pages traitées figurent dans `ocr_pages`. Si les champs restent
absents ou contradictoires, le dossier collision passe en revue. Le score de fraude repose sur des règles
déterministes pour les collisions et les contradictions documentaires restent
visibles dans l'EvidenceStore. Le pack de référence couvre quatre scénarios
synthétiques. Le format autonome de `data/sample-claim/claim.json` reste hors
du parcours CLI. Les photos sont évaluées pour leur qualité technique et les
SVG de démonstration pour leurs annotations. Ces observations figurent dans
l'EvidenceStore. Sur les photos exploitables, le détecteur VehiDE propose des
rectangles candidats en coordonnées pixel. Le score sert à classer les régions.
Un gestionnaire vérifie ces propositions avant de les utiliser comme constat.

### Reproduire l'entraînement et la validation VehiDE

Télécharger l'archive indiquée dans `data/vehide/README.md`. Les scripts
conservent les photos dans le dossier local ignoré par Git. Les polygones
des sept catégories sont convertis en rectangles et regroupés en une classe
dommage. La graine 2026 fixe l'échantillonnage dans les partitions officielles.

```bash
python -m tools.prepare_vehide vehide.zip data/raw/vehide-subset
python -m vericlaim.damage data/raw/vehide-subset/train.json vericlaim/vehide-model.json
python -m tools.evaluate_vehide data/raw/vehide-subset/val.json vericlaim/vehide-model.json
```

Le détecteur YOLOv8n affiné demande PyTorch et ultralytics, dans un environnement
séparé (ils ne sont pas nécessaires à VeriClaim). Les 40 photos de test sont
exclues de l'entraînement ; le résultat est dans `results/vehide-yolo-validation.json`.

```bash
python tools/train_vehide_yolo.py prepare vehide.zip data/raw/vehide-subset/val.json data/raw/vehide-yolo
python tools/train_vehide_yolo.py train data/raw/vehide-yolo --hours 1.7
python tools/train_vehide_yolo.py evaluate data/raw/vehide-subset/val.json runs/detect/train/weights/best.pt
```

### Interface de test

```bash
streamlit run streamlit_app.py
```

Ouvrir http://localhost:8501. L'interface analyse un des quatre dossiers officiels, ou un nouveau dossier saisi dans un formulaire : date, type, description, montant, police, devis et photos déposés ou pièces d'exemple du dépôt. Elle affiche la décision, la route, le risque de fraude, le montant pris en charge, l'explication, les preuves citées, les règles de fraude, la cohérence des images, le projet de lettre et le JSON complet. Le traitement reste local.

Pour tester sans document personnel, le dossier [fichiers-de-test/](fichiers-de-test/LISEZ-MOI.md) contient des devis (texte, PDF, PDF scanné, incomplet, antidaté, autre zone, avec centimes) et des photos synthétiques (exploitable, trop sombre, trop petite, sans détail, cassée), avec 20 scénarios et leur résultat attendu. Ils sont régénérés par `python -m tools.make_test_files`.

### Évaluation, fraude, lettres et démonstration

```bash
python -m tools.evaluate_claims
python -m tools.fraud_benchmark
python -m vericlaim.letter CLM-SYN-001
python -m tools.demo --output demo-results
python -m tools.build_report
```

| Commande | Ce qu'elle produit |
| --- | --- |
| `tools.evaluate_claims` | Les 4 cas officiels et 9 perturbations (pièce retirée, date modifiée, image illisible, police inconnue…), le taux de citations valides et la latence. Écrit `results/claims-evaluation.json`, `results/example-decision.json` et une lettre par cas dans `results/letters/`. |
| `tools.fraud_benchmark` | 360 dossiers synthétiques étiquetés par scénario. Seuil choisi sur 120 dossiers de réglage, mesuré sur 240 dossiers de test. Écrit `results/fraud-benchmark.json`. |
| `vericlaim.letter` | Le projet de lettre d'un dossier, rédigé depuis la décision et ses preuves, à valider par un gestionnaire. |
| `tools.demo` | La page `demo-results/demo.html` présentée au jury. |
| `tools.build_report` | Le rapport PDF `rapport/Rapport_VeriClaim_BRANCH_OUTMAN_OUSSAMA.pdf`, construit à partir des résultats mesurés. |

Le score de fraude ([vericlaim/fraud.py](vericlaim/fraud.py)) additionne quatre règles explicables : devis antérieur au sinistre, écart de montant, zone du devis incompatible avec la description, police récente. Chaque règle déclenchée cite ses preuves. À partir de 0,5, le dossier part en revue fraude, jamais en refus. La cohérence des images ([vericlaim/image_consistency.py](vericlaim/image_consistency.py)) compare les annotations des SVG à la déclaration et au devis. Une contradiction ou une photo requise inexploitable mène à une revue humaine, sans changer le score de fraude.

Les limites, le coût, la latence et les risques sont décrits dans [LIMITES.md](LIMITES.md). Le conducteur oral de la soutenance est dans [DEMO.md](DEMO.md).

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

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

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
vericlaim/               Prototype : pipeline, décision, fraude, images, lettre, OCR
tests/                   Tests automatiques (python -m unittest discover -s tests)
tools/                   Démonstration, évaluation, banc de fraude, VehiDE
results/                 Mesures et exemples de sortie
DEMO.md                  Conducteur oral de la soutenance (6 minutes)
LIMITES.md               Limites, coût, latence et risques
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.
