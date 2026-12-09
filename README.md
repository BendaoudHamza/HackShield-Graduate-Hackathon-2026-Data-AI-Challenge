# VeriClaim - solution de l'equipe AIAC24

> Branche `BRANCH_AIAC24`. Prototype de tri et d'arbitrage de sinistres automobiles qui produit une **decision explicable et tracable**, un **score de risque de fraude** et un **projet de lettre**. La documentation d'origine du kit de depart est conservee en bas de page.

**En bref**
- Chaine **100 % locale et deterministe** : aucune cle API, aucun service cloud, cout d'environ 0 EUR par dossier, environ 20-75 ms par dossier.
- **4 modalites** croisees : formulaire, police, images (dont un modele de vision entraine sur VehiDE), devis (TXT et PDF).
- **Arbitre aveugle** : il decide a partir de l'EvidenceStore seul. Chaque affirmation cite ses preuves, et **toute citation inventee est rejetee**.
- **Revue humaine** des qu'une piece manque, qu'un controle n'a pas pu s'executer ou que des contradictions apparaissent. Un signal de fraude declenche une verification, **jamais une accusation**.
- **Evaluation honnete** sur des dossiers jamais vus : protocole anti-fuite, code gele et horodate sur GitHub **avant** le test, resultats publies tels quels.

**Rapport PDF** : [docs/report/VeriClaim_Rapport_AIAC24.pdf](docs/report/VeriClaim_Rapport_AIAC24.pdf). Il est regenere a partir des resultats publies par `pip install -r requirements-report.txt` puis `python scripts/build_report.py`. Les informations d'equipe sont dans `docs/report/team.json`.

## 1. Installation

Prerequis : Python 3.10 ou plus.

```powershell
pip install -r requirements.txt          # chaine + tests
pip install -r requirements-demo.txt     # optionnel : interface web Streamlit
```

Aucun fichier `.env` n'est necessaire. `.env.example` reste disponible pour une extension future (LLM, Langfuse).

## 2. Lancer

```powershell
# demonstration de soutenance (normal, suspect, incomplet, degrade, citation inventee, arbitre aveugle)
python -m vericlaim demo

# interface web (choix du dossier, perturbations en direct, preuves cliquables)
streamlit run app/streamlit_app.py

# les 4 cas synthetiques imposes, compares a expected-results.json
python -m vericlaim dataset

# un dossier quelconque (-v affiche l'EvidenceStore complet)
python -m vericlaim run data/sample-claim/claim.json -v
python -m vericlaim run data/synthetic-dataset/claims.json --claim-id CLM-SYN-003

# tests automatises (105 tests)
python -m pytest -q

# evaluation chiffree
python scripts/generate_eval_set.py              # regenere data/eval/{dev,test,test-v2}
python -m vericlaim evaluate --split test-v2     # -> results/eval/test-v2/report.md
```

## 3. Resultats sur les 4 cas imposes (4/4 conformes)

| Cas | Decision | Route | Fraude | Clauses citees |
| --- | --- | --- | --- | --- |
| CLM-SYN-001 | covered : 1550 EUR = devis 1850 - franchise 300 | automatic | 0.05 low | C-01, C-05 |
| CLM-SYN-002 | undetermined (devis manquant) | human_review | unknown | C-03 |
| CLM-SYN-003 | undetermined (devis anterieur au sinistre, montant x5.3) | fraud_review | 0.77 high | C-01, C-04 |
| CLM-SYN-004 | not_covered (panne mecanique exclue) | automatic | 0.05 low | C-02 |

Fichiers : [results/example-decision.json](results/example-decision.json), `results/synthetic/CLM-SYN-00x.json` (decision, EvidenceStore, clauses, trace), [results/test-report.txt](results/test-report.txt).

## 4. Architecture

```text
claim.json --> Reception et validation (invalid_input)
                 |
                 v
   Orchestrateur deterministe (ordre fixe, retries, etats d'erreur, trace chronometree)
     |-- agent formulaire  : date, type d'incident (declare ou deduit), description, montant
     |-- agent police      : garanties, periode de validite, franchise
     |-- agent image       : qualite (resolution, exposition, flou) + dommage / zone / gravite
     |-- agent document    : montant, date, zone du devis (TXT/PDF), avec la ligne source
                 |
                 v
   EvidenceStore (valide contre contracts/evidence-store.schema.json, ids ev-...)
                 |
     audit de coherence (controles : chronologie, montant, zone ; passed/failed/not_executed)
                 |
     score de fraude explicable (signaux ponderes, chacun lie a ses preuves)
                 |
     recherche des clauses du contrat (TF-IDF local) --> C-01..C-05
                 |
     ARBITRE AVEUGLE (EvidenceStore + clauses uniquement) --> decision + justification citee
                 |
     VALIDATEUR (citations existantes, clause + preuve, pas d'accusation) --> sinon rejet explicite
                 |
     decision : covered / not_covered / undetermined + route automatic / human_review / fraud_review
     + projet de lettre
```

| Module | Role |
| --- | --- |
| [vericlaim/intake.py](vericlaim/intake.py) | Lecture des deux formats de dossier, pieces manquantes ou non supportees, police introuvable |
| [vericlaim/agents/](vericlaim/agents/) | Agents specialises, chacun limite a sa modalite |
| [vericlaim/consistency.py](vericlaim/consistency.py) | Croisement des modalites ; un controle non executable est une incertitude, jamais un succes |
| [vericlaim/fraud.py](vericlaim/fraud.py) | `score = 1 - (1-0.05) * prod(1-poids)` ; seuil de revue 0.5 fixe a la conception |
| [vericlaim/contract.py](vericlaim/contract.py) | Decoupage du contrat en clauses et recherche TF-IDF (les clauses citees sont retrouvees, pas codees en dur) |
| [vericlaim/arbiter.py](vericlaim/arbiter.py) | Regles de decision (exclusion, periode, garantie, fraude, pieces, couverture) ; aucun acces fichier |
| [vericlaim/validator.py](vericlaim/validator.py) | Schema JSON, citations inexistantes, decision sans clause ou sans preuve, formulations accusatoires |
| [vericlaim/orchestrator.py](vericlaim/orchestrator.py) | Coordinateur en code : etapes, retries, etats d'erreur, statut `degraded` observable |
| [vericlaim/evaluation.py](vericlaim/evaluation.py) | Metriques, intervalles de confiance (bootstrap, Wilson), rapport |
| [app/streamlit_app.py](app/streamlit_app.py) | Interface de demonstration (aucune logique de decision) |

**Etats d'erreur** (ARCHITECTURE.md) : `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`, tous testes.

**Partie deterministe / probabiliste** : toute la chaine est deterministe et reproductible (relance identique verifiee). Seul le futur modele de vision (point d'extension [vericlaim/vision.py](vericlaim/vision.py)) serait probabiliste.

## 5. Evaluation (dossiers jamais vus)

Protocole : [docs/EVALUATION_PROTOCOL.md](docs/EVALUATION_PROTOCOL.md). Journal de chaque passage et de chaque correction : [docs/EVALUATION_LOG.md](docs/EVALUATION_LOG.md).

Les regles anti-fuite sont les suivantes : labels fixes par le contrat (le generateur n'appelle jamais le pipeline), splits dev et test separes, **vocabulaire disjoint** entre splits, corrections uniquement sur dev, code gele, **commite et pousse avant le passage**, un seul passage, resultats publies tels quels.

| Mesure officielle | test v1 (code initial) | **test-v2 (code gele `5f7d509`)** | IC 95 % (test-v2) |
| --- | ---: | ---: | ---: |
| Decision et route correctes | 53.1 % | **77.1 %** | [67.7 ; 84.4] |
| Taux de revue humaine (attendu 46.9 %) | 78.1 % | **59.4 %** | [50 ; 69] |
| Precision des decisions automatiques | 90.5 % | **94.9 %** (37/39) | [83.1 ; 98.6] |
| Fraude : precision | 100 % (12/12) | **100 %** (18/18) | [82.4 ; 100] |
| Fraude : rappel | 48 % | **72 %** (18/25) | [52.4 ; 85.7] |
| ROC-AUC du score de fraude | 0.83 | **0.90** | - |
| Extraction montant / date (PDF compris) | 53 % / 85 % | **100 % / 100 %** | - |
| Citations valides | 100 % | **100 %** | - |
| Latence p95 | 30 ms | 74 ms | - |

Deux decisions automatiques erronees ont ete trouvees sur test-v2 (un bug de sous-chaine, "panne" dans "panneau"), puis corrigees **apres** le passage. Sur les splits deja vus, il n'en reste plus aucune, mais ce correctif n'a pas ete mesure sur un split scelle (voir le journal).

## 6. Modele de vision VehiDE (optionnel)

Les photos reelles sont analysees par un modele entraine sur **VehiDE** (dataset recommande, Kaggle, Apache 2.0, non commite) : MobileNetV3-Large pre-entraine et fige, plus deux classifieurs lineaires (zone endommagee / saine ; 7 types de dommages). Une photo est analysee en 14 zones. Le modele tourne sur CPU, sans GPU.

```powershell
pip install -r requirements-vision.txt --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple
# donnees : data/vehide/ (voir data/vehide/README.md)
python scripts/train_vehide.py --images 11621    # entrainement sur le split train (environ 15 min CPU)
python scripts/eval_vehide.py                    # passage unique sur la validation officielle
```

Le modele entraine (`models/vehide_head.npz`, 44 Ko) est fourni et se charge automatiquement si torch est installe. `VERICLAIM_VISION=off` le desactive.

| Validation officielle VehiDE (2 322 photos, passage unique, modele gele) | Valeur |
| --- | ---: |
| Zone endommagee / saine : ROC-AUC | 0.920 |
| Zone : precision / rappel / F1 | 0.863 / 0.830 / 0.846 |
| Type de dommage (7 classes) : exactitude (reference : 0.370) / macro-F1 | 0.671 / 0.673 |
| Photo endommagee : rappel | 0.901 |
| Photo : faux positifs sur zones saines | 0.493 (point faible) |
| Latence CPU par photo | 96 ms |

Rapport complet : [results/vision/vehide_val_report.md](results/vision/vehide_val_report.md). Une photo ne donne pas le cote du vehicule : le controle "zone du devis / zone de la photo" reste non executable et le dossier part en **revue humaine**. Le modele enrichit la preuve (dommage, type, gravite) mais ne declenche jamais seul une acceptation automatique.

## 7. Limites connues

- **Images** : les illustrations SVG du depot sont lues via leurs metadonnees textuelles. Les photos reelles sont analysees par le modele VehiDE, avec un taux eleve de faux positifs au niveau photo (49 % sur zones saines) et sans determination du cote du vehicule.
- **Extraction par regles** : elle generalise bien aux structures connues (montants, dates), moins aux zones decrites par des mots inconnus ("boot lid", "hayon"). Dans ce cas le systeme renvoie en revue humaine, ce qui est sur mais diminue l'automatisation.
- **Fraude subtile** : un dossier parfaitement coherent, avec une police tres recente et un montant eleve, reste sous le seuil (score 0.42). Elle est detectee en revue humaine, pas en revue fraude.
- **Donnees 100 % synthetiques** et **biais d'auteur** : la meme equipe a ecrit le generateur et le systeme. Les taux mesures ne sont pas des taux de production.
- **Contrat** : 5 clauses en anglais. La recherche TF-IDF n'a pas ete evaluee sur un contrat long et reel.

## 8. Choix techniques

| Besoin | Choix | Pourquoi |
| --- | --- | --- |
| Schemas | Pydantic + jsonschema | Contrat EvidenceStore officiel verifie a chaque dossier |
| Recherche de clauses | TF-IDF (scikit-learn) | Local, reproductible, score explicable |
| PDF | pypdf | Leger, sans service externe |
| Images | Pillow + numpy | Controle qualite (resolution, luminosite, variance du laplacien) |
| Vision | torchvision MobileNetV3 + regressions logistiques | Entrainable en 15 min sur CPU, poids legers (.npz, sans pickle) |
| Decision | Regles explicites | Chaque decision est justifiable clause par clause ; pas de LLM qui choisirait les controles (ARCHITECTURE.md) |
| Demo | CLI + Streamlit | La CLI tourne partout, Streamlit sert la soutenance |

## 9. Donnees et confidentialite

- `data/synthetic-dataset/` et `data/sample-claim/` : donnees fournies par les organisateurs (synthetiques).
- `data/eval/` : 240 dossiers synthetiques generes par [scripts/generate_eval_set.py](scripts/generate_eval_set.py) (graines 7, 2026, 4242). Les noms, montants et documents sont fictifs.
- VehiDE (Kaggle, Apache 2.0, https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) : utilise pour entrainer et evaluer le modele de vision ; images et annotations **non commitees** (`data/vehide/` est ignore par Git). Seuls les poids du classifieur (44 Ko) sont fournis.
- Aucun secret, aucune cle API, aucune donnee personnelle n'est commite.

---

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
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.