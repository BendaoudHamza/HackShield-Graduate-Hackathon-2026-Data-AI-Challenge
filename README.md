# VeriClaim — équipe DATA_GIRLS

VeriClaim traite un dossier de sinistre automobile (formulaire, police, devis, photos) et produit une décision explicable : `covered`, `not_covered` ou `undetermined`, avec une route `automatic`, `human_review` ou `fraud_review`.
Chaque décision s'accompagne d'un score de fraude dont chaque signal est expliqué, de citations qui renvoient toutes à des preuves de l'EvidenceStore, et d'un projet de lettre à valider par un gestionnaire.
La chaîne est pilotée par du code déterministe ; l'arbitre ne lit que l'EvidenceStore, jamais les pièces brutes.

| Équipe | Membres | Branche |
|---|---|---|
| DATA_GIRLS | Nawal El-aaraj, Khaoula Baadi | `BRANCH_DATA_GIRLS` |

Le sujet et les consignes d'origine du hackathon sont dans [README_KIT.md](README_KIT.md).

## Sommaire

1. [Architecture](#architecture)
2. [Structure du dépôt](#structure-du-dépôt)
3. [Démarrage rapide (5 minutes)](#démarrage-rapide-5-minutes)
4. [Utilisation](#utilisation)
5. [Résultats attendus sur les 4 cas fournis](#résultats-attendus-sur-les-4-cas-fournis)
6. [Analyse d'un dossier personnalisé](#analyse-dun-dossier-personnalisé)
7. [Modèle de détection des dommages (optionnel)](#modèle-de-détection-des-dommages-optionnel)
8. [Score de fraude](#score-de-fraude)
9. [Format de sortie](#format-de-sortie)
10. [Tests et évaluation](#tests-et-évaluation)
11. [Données et licences](#données-et-licences)
12. [Limites connues](#limites-connues)
13. [Dépannage](#dépannage)

## Architecture

```text
 dossier JSON + pièces jointes
        │
        ▼
 ┌──────────────┐  dossier invalide : invalid_input ─────────────────┐
 │  validation  │                                                     │
 └──────┬───────┘                                                     │
        ▼                                                             │
 ┌─────────────────────────────────────────────┐  low_quality         │
 │ agents : formulaire │ devis │ images        │  extraction_failed   │
 └──────┬──────────────────────────────────────┘                      │
        ▼                                                             ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │ EvidenceStore (preuves ev-*, statut des agents, erreurs)             │
 └──────┬───────────────────────────────────────────────────────────────┘
        ▼
 ┌─────────────┐   ┌──────────┐   ┌─────────────────────┐
 │  cohérence  │──►│  fraude  │──►│ clauses (BM25)      │
 └─────────────┘   └──────────┘   └──────────┬──────────┘
                                             ▼
                              contrôle du schéma JSON de l'EvidenceStore
                                             ▼
                                 ┌──────────────────────┐
                                 │   arbitre aveugle    │  lit uniquement l'EvidenceStore
                                 └──────────┬───────────┘
                                            ▼
                                 ┌──────────────────────┐
                                 │ contrôle des         │  citation absente : citation_invalid,
                                 │ citations            │  passage en human_review
                                 └──────────┬───────────┘
                                            ▼
                         décision + projet de lettre (CLI, API, démo)
```

L'orchestrateur ([vericlaim/pipeline.py](vericlaim/pipeline.py)) est du code déterministe : l'ordre des étapes est fixe, un agent en panne inattendue est relancé une fois (2 tentatives au plus), puis l'EvidenceStore est vérifié avec [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json) avant d'être transmis à l'arbitre.

### Rôle de chaque dossier et module

| Chemin | Rôle |
|---|---|
| [vericlaim/models.py](vericlaim/models.py) | Modèles pydantic : `Evidence`, `EvidenceStore`, `Fraud`, `FraudSignal`, `Consistency`, `AgentStatus`, `Decision` |
| [vericlaim/validation.py](vericlaim/validation.py) | Valide et normalise le dossier (deux formats acceptés) : identifiant, date, police, montant, pièces jointes |
| [vericlaim/agents/form_agent.py](vericlaim/agents/form_agent.py) | Preuves du formulaire (`ev-form-*`) et de la police (`ev-policy-*`) |
| [vericlaim/agents/document_agent.py](vericlaim/agents/document_agent.py) | Lit le devis `.txt` ou `.pdf` : montant, date, zone (`ev-pdf-estimate-*`) ; `extraction_failed` sans montant |
| [vericlaim/agents/image_agent.py](vericlaim/agents/image_agent.py) | SVG du kit : zone et dommage lus dans les métadonnées ; photo : détection YOLO VehiDE (`ev-img-*`) ; `low_quality` si inexploitable |
| [vericlaim/consistency.py](vericlaim/consistency.py) | Croise les preuves : dates, montants, dommage visible, zones, pièces manquantes |
| [vericlaim/fraud.py](vericlaim/fraud.py) | Score de fraude à partir de signaux pondérés ; règle d'exclusion contractuelle partagée avec l'arbitre |
| [vericlaim/contract_rag.py](vericlaim/contract_rag.py) | Recherche BM25 des clauses du contrat ; chaque clause retenue devient une preuve `ev-contract-c-0X` |
| [vericlaim/arbiter.py](vericlaim/arbiter.py) | Règles de décision sur l'EvidenceStore seul, contrôle des citations, projet de lettre |
| [vericlaim/pipeline.py](vericlaim/pipeline.py) | Orchestrateur : ordre des étapes, reprises, statut des agents, erreurs |
| [vericlaim/\_\_main\_\_.py](vericlaim/__main__.py) | Ligne de commande `python -m vericlaim` |
| [api/main.py](api/main.py) | API FastAPI |
| [scripts/demo.py](scripts/demo.py) | Démonstration commentée dans le terminal |
| [scripts/evaluate.py](scripts/evaluate.py) | Évaluation et métriques |
| [tests/](tests/) | Tests des cas synthétiques, des garde-fous et de l'API |
| [training/](training/) | Conversion de VehiDE au format YOLO, entraînement, résultats du détecteur |
| [contracts/](contracts/) | Schéma JSON de l'EvidenceStore |
| [data/](data/) | Kit synthétique, jeu `team-holdout`, emplacement local de VehiDE |
| [results/](results/) | Décisions, EvidenceStores et métriques produits par `scripts/evaluate.py` |
| [models/](models/) | Emplacement des poids du détecteur (non versionnés) |

### Règles de l'arbitre

L'arbitre ([vericlaim/arbiter.py](vericlaim/arbiter.py)) reçoit uniquement l'EvidenceStore : la signature est `decide(store)` et le module n'ouvre aucun fichier (vérifié par `tests/test_guards.py`). Les règles sont appliquées dans l'ordre ; la première qui s'applique fixe la décision.

| N° | Condition | Résultat | Clause citée |
|---|---|---|---|
| 0 | Dossier invalide (`invalid_input`) | `undetermined`, `human_review`, confiance 0,3 | — |
| 1 | Panne mécanique, garantie absente ou sinistre hors période de la police | `not_covered`, `automatic` (revue humaine si la clause n'a pas été retrouvée) | C-02 ou C-01 |
| 1 bis | Type d'incident non traité automatiquement | `undetermined`, `human_review` | — |
| 2 | Pièce manquante (devis, image ou description) | `undetermined`, `human_review`, confiance plafonnée à 0,6, sans présumer de fraude | C-03 |
| 3 | Score de fraude ≥ 0,5 ou incohérence forte (date ou montant) | `undetermined`, `fraud_review`, jamais de refus automatique | C-04 |
| 4 | Dossier ambigu ou preuve de confiance < 0,5 | `undetermined`, `human_review` | — |
| 5 | Sinon | `covered`, `automatic`, montant = devis − franchise | C-01, C-05 |

Garde-fou final : toute citation (y compris les preuves des signaux de fraude) doit exister dans l'EvidenceStore. Sinon la décision passe en `undetermined` / `human_review` avec l'erreur `citation_invalid`. Une décision automatique sans citation est aussi refusée.

### Partie déterministe et partie probabiliste

| Déterministe (même entrée, même sortie) | Probabiliste |
|---|---|
| Orchestrateur, validation, agents formulaire et devis, analyse des SVG du kit, cohérence, score de fraude, recherche BM25, arbitre, contrôle des citations, lettre (modèle de texte fixe) | Détection des dommages par YOLO sur les photos : détections et confiances dépendent du modèle entraîné |

Aucun modèle de langage n'est appelé. Chaque preuve porte une `confidence` entre 0 et 1, utilisée par l'arbitre (règle 4) et pour la confiance de la décision.

### États d'erreur

Les erreurs restent visibles dans `errors` (EvidenceStore et décision) et dans le statut de chaque agent (`agents`).

| État | Quand | Effet |
|---|---|---|
| `invalid_input` | Identifiant, date, police ou bloc incident absent ou invalide ; montant non numérique ou négatif ; EvidenceStore non conforme au schéma | Arrêt après validation, `undetermined` / `human_review` |
| `low_quality` | Image illisible (SVG mal formé, photo corrompue), photo trop petite (< 224 px), modèle absent pour une photo | Pas de nouvel essai, pièce signalée |
| `extraction_failed` | Devis illisible ou sans montant | Pas de nouvel essai, pièce signalée |
| `citation_invalid` | Citation absente de l'EvidenceStore | Passage forcé en `human_review` |
| `needs_human_review` | Toute route autre que `automatic` | Le dossier attend un gestionnaire |
| `error` | Panne inattendue d'un agent | Un nouvel essai, puis erreur visible |

## Structure du dépôt

```text
.
├── README.md                    ce document
├── README_KIT.md                sujet et consignes d'origine du hackathon
├── BRIEF.md, ARCHITECTURE.md…   documents du kit (sujet, évaluation, rendu)
├── SUBMISSION.md                checklist de rendu
├── requirements.txt             dépendances Python
├── contracts/
│   └── evidence-store.schema.json   schéma JSON de l'EvidenceStore
├── vericlaim/                   logique métier
│   ├── __main__.py              ligne de commande
│   ├── pipeline.py              orchestrateur déterministe
│   ├── validation.py            validation et normalisation du dossier
│   ├── agents/                  agents formulaire, devis, image
│   ├── consistency.py           auditeur de cohérence
│   ├── fraud.py                 score de fraude explicable
│   ├── contract_rag.py          recherche BM25 des clauses
│   ├── arbiter.py               arbitre, contrôle des citations, lettre
│   └── models.py                modèles pydantic
├── api/main.py                  API FastAPI
├── scripts/
│   ├── demo.py                  démonstration commentée
│   └── evaluate.py              évaluation et métriques
├── tests/                       26 tests pytest
├── data/
│   ├── sample-claim/            dossier de démonstration du kit (SVG, devis)
│   ├── synthetic-dataset/       4 dossiers, polices, contrat, attendus
│   ├── team-holdout/            9 dossiers de l'équipe, devis, attendus
│   └── vehide/                  emplacement local de VehiDE (non versionné)
├── results/                     sorties de scripts/evaluate.py
├── training/                    conversion VehiDE, entraînement YOLO, courbes
└── models/                      poids du détecteur (non versionnés)
```

## Démarrage rapide (5 minutes)

**Prérequis :** Python 3.10 ou plus récent, et git. Aucune clé d'API, aucun GPU ni service externe n'est nécessaire.

Toutes les commandes se lancent **depuis la racine du dépôt**.

**1. Récupérer le code**

```bash
git clone -b BRANCH_DATA_GIRLS https://github.com/NAWAL-EL-AARAJ/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
```

Résultat attendu : un dossier contenant `vericlaim/`, `api/`, `data/`, `README.md`.

**2. Créer et activer un environnement virtuel**

Windows PowerShell :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Windows cmd :

```bat
python -m venv .venv
.venv\Scripts\activate.bat
```

Linux / macOS :

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Résultat attendu : l'invite de commande commence par `(.venv)`. Si PowerShell refuse d'exécuter `Activate.ps1`, voir [Dépannage](#dépannage).

**3. Installer les dépendances**

```bash
pip install -r requirements.txt
```

Résultat attendu : installation sans erreur de pydantic, jsonschema, pytest, pypdf, fastapi, uvicorn, python-multipart et httpx.

**4. Lancer les tests**

```bash
python -m pytest -q
```

Résultat attendu : `26 passed` (selon la version de starlette installée, un avertissement `StarletteDeprecationWarning` peut s'afficher, sans effet sur les tests).

**5. Traiter les 4 dossiers fournis**

```bash
python -m vericlaim data/synthetic-dataset/claims.json
```

Résultat attendu : une liste JSON de 4 décisions. `CLM-SYN-001` est `covered` en `automatic` avec `eligible_amount_eur` à `1550.0`, `CLM-SYN-002` part en `human_review`, `CLM-SYN-003` en `fraud_review`, `CLM-SYN-004` est `not_covered` en `automatic` (détail dans [Résultats attendus](#résultats-attendus-sur-les-4-cas-fournis)).

## Utilisation

| Commande | Effet |
|---|---|
| `python -m vericlaim data/sample-claim/claim.json` | Traite un dossier (fichier contenant un seul objet) et affiche la décision en JSON |
| `python -m vericlaim data/synthetic-dataset/claims.json` | Traite tous les dossiers d'un fichier qui en contient une liste |
| `python -m vericlaim data/synthetic-dataset/claims.json --claim-id CLM-SYN-003` | Ne traite que le dossier indiqué |
| `python -m vericlaim data/synthetic-dataset/claims.json --claim-id CLM-SYN-003 --show-store` | Affiche `{"decision": ..., "evidence_store": ...}` : la décision et l'EvidenceStore complet |
| `python -m vericlaim data/team-holdout/claims.json --policies data/synthetic-dataset/policies.json` | Indique le fichier des polices. Sans `--policies`, seul un `policies.json` placé dans le même dossier que le fichier de dossiers est chargé |
| `python scripts/demo.py` | Démonstration commentée des 4 dossiers synthétiques : dossier entrant, agents, EvidenceStore, décision, lettre |
| `python scripts/demo.py --claim-id CLM-SYN-003` | Même démonstration pour un seul dossier |
| `python scripts/demo.py --claim-id CLM-SYN-001 --degrade` | Puis rejoue le dossier dégradé : sans devis, puis avec une date invalide |
| `python scripts/evaluate.py` | Évalue les jeux `official-dev` et `team-holdout`, écrit les résultats dans `results/` et affiche un résumé |
| `python -m pytest -q` | Lance les 26 tests |
| `uvicorn api.main:app --reload` | Lance l'API sur http://127.0.0.1:8000 ; documentation interactive sur http://127.0.0.1:8000/docs |

Routes de l'API :

| Route | Rôle |
|---|---|
| `GET /api/health` | État du service : `{"status": "ok"}` |
| `GET /api/cases` | Liste des dossiers de `data/synthetic-dataset/claims.json` |
| `POST /api/cases/{claim_id}/analyze` | Analyse un dossier synthétique ; 404 si l'identifiant est inconnu |
| `POST /api/analyze` | Analyse un dossier envoyé en multipart : champs `claim_id`, `policy_id`, `incident_date`, `incident_type`, `description`, `estimated_amount_eur` et fichiers `files` (10 Mo maximum par fichier ; extensions `.svg .png .jpg .jpeg .webp .txt .pdf`) |
| `GET /api/metrics` | Contenu de `results/metrics.json` ; 404 avec un message si le fichier est absent |

## Résultats attendus sur les 4 cas fournis

Valeurs produites par le code (`python -m vericlaim data/synthetic-dataset/claims.json`), identiques aux attendus de [data/synthetic-dataset/expected-results.json](data/synthetic-dataset/expected-results.json) pour la décision, la route, le risque de fraude et les citations requises.

| Dossier | Scénario | Décision | Route | Risque de fraude | Montant éligible | Clauses citées |
|---|---|---|---|---|---|---|
| CLM-SYN-001 | Collision couverte, dossier complet | `covered` | `automatic` | `low` | 1 550 EUR (devis 1 850 − franchise 300) | C-01, C-05 |
| CLM-SYN-002 | Devis absent | `undetermined` | `human_review` | `unknown` | — | C-03 |
| CLM-SYN-003 | Devis daté avant le sinistre, montants incohérents | `undetermined` | `fraud_review` | `high` (score 0,684) | — | C-01, C-04 |
| CLM-SYN-004 | Panne mécanique, exclue | `not_covered` | `automatic` | `low` (fraude sans objet) | — | C-02 |

## Analyse d'un dossier personnalisé

Un dossier suit le format de [data/synthetic-dataset/claims.json](data/synthetic-dataset/claims.json). Le fichier peut contenir un objet seul ou une liste d'objets. Les chemins des `attachments` sont **relatifs au dossier qui contient le fichier JSON**.

Exemple minimal : créer un dossier `mes-dossiers/`, y copier une image et un devis :

```bash
mkdir mes-dossiers
cp data/sample-claim/damage-left-side.svg data/sample-claim/repair-estimate.txt mes-dossiers/
```

(sous Windows cmd : `copy data\sample-claim\damage-left-side.svg mes-dossiers\` puis `copy data\sample-claim\repair-estimate.txt mes-dossiers\`)

puis écrire `mes-dossiers/mon-dossier.json` :

```json
{
  "claim_id": "CLM-PERSO-001",
  "policy_id": "POL-SYN-AUTO-001",
  "incident": {
    "date": "2026-11-17",
    "type": "collision",
    "description": "Choc lateral gauche en stationnement."
  },
  "estimated_amount_eur": 1850,
  "attachments": ["damage-left-side.svg", "repair-estimate.txt"]
}
```

et l'analyser en indiquant le fichier des polices :

```bash
python -m vericlaim mes-dossiers/mon-dossier.json --policies data/synthetic-dataset/policies.json
```

Résultat attendu : `"decision": "covered"`, `"route": "automatic"`, `"eligible_amount_eur": 1550.0`.

| Champ | Obligatoire | Contenu |
|---|---|---|
| `claim_id` | oui | Identifiant du dossier |
| `policy_id` | oui | Doit exister dans le fichier des polices (sinon `invalid_input`) |
| `incident.date` | oui | Date au format `AAAA-MM-JJ` (sinon `invalid_input`) |
| `incident.type` | non | `collision`, `mechanical_failure`… ; s'il est absent, `collision` est déduit d'une description contenant « choc », « collision » ou « impact » |
| `incident.description` | non | Texte libre ; son absence envoie le dossier en revue humaine |
| `estimated_amount_eur` | non | Montant déclaré, nombre positif |
| `attachments` | non | Images (`.svg`, `.png`, `.jpg`, `.jpeg`, `.webp`) et devis (`.txt`, `.pdf`) |

Un devis texte est lu par expressions régulières ; il doit contenir des lignes du type `Montant total TTC: 1850 EUR`, `Date du devis: 2026-11-18` et `Zone: portiere avant gauche` (voir [data/sample-claim/repair-estimate.txt](data/sample-claim/repair-estimate.txt)). Le format du kit, avec la police incluse dans le dossier ([data/sample-claim/claim.json](data/sample-claim/claim.json)), est aussi accepté sans `--policies`.

## Modèle de détection des dommages (optionnel)

Le modèle n'est utile que pour analyser de **vraies photos**. Les images du kit sont des SVG, analysés à partir de leurs métadonnées, sans modèle.

1. Installer la bibliothèque (elle installe aussi PyTorch et Pillow, plusieurs centaines de Mo) :

   ```bash
   pip install ultralytics
   ```

2. Télécharger les poids (YOLOv8n entraîné sur VehiDE) : https://drive.google.com/file/d/1mc_ARt8f7dgppIhFQmzzZH1Er25nodOG/view?usp=sharing

3. Placer le fichier sous le nom `models/damage_yolo.pt`. Un autre emplacement peut être indiqué avec la variable d'environnement `VERICLAIM_DAMAGE_MODEL` :

   ```powershell
   $env:VERICLAIM_DAMAGE_MODEL = "C:\chemin\vers\damage_yolo.pt"   # PowerShell
   ```

   ```bash
   export VERICLAIM_DAMAGE_MODEL=/chemin/vers/damage_yolo.pt        # Linux / macOS
   ```

**Sans modèle**, une photo n'est pas analysée : l'agent image renvoie `low_quality` avec le message `modele image absent`, l'erreur `low_quality: image_agent:<fichier> - modele image absent` apparaît dans la décision, et le dossier part en `human_review` s'il n'a pas d'autre image exploitable. Les SVG du kit restent analysés normalement.

**Tester une photo** (image d'au moins 224 × 224 pixels) :

```bash
python -c "from pathlib import Path; from vericlaim.agents import image_agent; print(image_agent.run(Path('ma-photo.jpg')))"
```

Avec le modèle, la preuve renvoyée contient `method: yolo-vehide`, la liste des `detections` (type de dommage traduit, confiance, boîte) et une gravité (`none`, `minor`, `moderate`, `severe`) calculée à partir de la surface des boîtes. Sans modèle, la commande lève `LowQuality: modele image absent`. Pour analyser la photo dans un dossier complet, l'ajouter aux `attachments` (voir section précédente).

Protocole d'entraînement, commandes Colab et résultats détaillés : [training/README.md](training/README.md).

## Score de fraude

Chaque signal détecté apporte un poids `w`. Les signaux se combinent ainsi ([vericlaim/fraud.py](vericlaim/fraud.py)) :

```text
score = 1 - (1 - w1) × (1 - w2) × … × (1 - wn)
```

Le score reste entre 0 et 1 et chaque signal garde son explication et les identifiants des preuves qui le justifient. Un signal n'est pas une preuve de fraude : un score élevé déclenche une revue, jamais un refus (clause C-04).

| Signal | Poids | Déclencheur |
|---|---|---|
| `DATE_ESTIMATE_BEFORE_INCIDENT` | 0,40 | Devis daté avant le sinistre |
| `AMOUNT_MISMATCH` | 0,35 | Montant déclaré éloigné de plus de 30 % du montant du devis |
| `NO_VISIBLE_DAMAGE` | 0,20 | Aucune image ne montre de dommage |
| `ZONE_MISMATCH` | 0,15 | Zone endommagée sur les images différente de la zone du devis |
| `HIGH_AMOUNT` | 0,10 | Montant déclaré supérieur à 5 000 EUR |
| `VAGUE_NARRATIVE` | 0,10 | Description vague (`alleged`, `overnight`, `unknown`, `pendant la nuit`, `inconnu`, `sans temoin`…) |
| `EARLY_CLAIM` | 0,10 | Sinistre moins de 30 jours après le début du contrat |

Niveaux, dans l'ordre d'application :

| Niveau | Condition |
|---|---|
| `low` (`NOT_APPLICABLE`) | Sinistre exclu par le contrat (panne mécanique, garantie absente, hors période) : la fraude est sans objet puisqu'aucun paiement n'est en jeu. Les signaux restent visibles, la mention `NOT_APPLICABLE` est ajoutée à `fraud.signals` et aucune revue fraude n'est déclenchée |
| `high` | Score ≥ 0,5 : route `fraud_review` |
| `unknown` | Devis ou image absent : impossible de conclure |
| `medium` | Score ≥ 0,25 |
| `low` | Sinon |

Exemple : CLM-SYN-003 cumule `DATE_ESTIMATE_BEFORE_INCIDENT`, `AMOUNT_MISMATCH`, `HIGH_AMOUNT` et `VAGUE_NARRATIVE` : 1 − 0,60 × 0,65 × 0,90 × 0,90 = 0,684, niveau `high`.

CLM-SYN-004 présente aussi des signaux (score 0,61), mais la panne mécanique est exclue par le contrat : niveau `low` avec la mention `NOT_APPLICABLE`, et refus automatique sans revue fraude.

## Format de sortie

Décision de `CLM-SYN-001`, extraite de [results/example-decision.json](results/example-decision.json) (lettre raccourcie) :

```json
{
  "claim_id": "CLM-SYN-001",
  "decision": "covered",
  "route": "automatic",
  "fraud_score": 0.0,
  "fraud_risk": "low",
  "fraud_signals": [],
  "eligible_amount_eur": 1550.0,
  "citations": [
    "ev-form-incident-date",
    "ev-pdf-estimate-amount",
    "ev-policy-deductible",
    "ev-img-damage-left-side",
    "C-01",
    "C-05"
  ],
  "confidence": 0.6,
  "needs_human_review": false,
  "explanation": "Collision couverte (clause C-01). Montant eligible : devis de 1850 EUR moins la franchise de 300 EUR, soit 1550 EUR (clause C-05).",
  "letter_draft": "Objet : votre dossier de sinistre CLM-SYN-001\n\nMadame, Monsieur,\n\n... PROJET GENERE AUTOMATIQUEMENT - A VALIDER PAR UN GESTIONNAIRE",
  "errors": [],
  "latency_ms": 47.41
}
```

| Champ | Description |
|---|---|
| `decision` | `covered`, `not_covered` ou `undetermined` |
| `route` | `automatic`, `human_review` ou `fraud_review` |
| `fraud_score` | Score combiné entre 0 et 1 |
| `fraud_risk` | `low`, `medium`, `high` ou `unknown` |
| `fraud_signals` | Signaux détaillés : `code`, `weight`, `explanation`, `evidence_ids` |
| `eligible_amount_eur` | Montant pris en charge (devis − franchise), seulement si `covered` |
| `citations` | Identifiants de preuves (`ev-*`) et de clauses (`C-0X`), tous présents dans l'EvidenceStore |
| `confidence` | Confiance de la décision, dérivée de celle des preuves citées |
| `needs_human_review` | `true` dès que la route n'est pas `automatic` |
| `explanation` | Justification en français |
| `letter_draft` | Projet de lettre à l'assuré, à valider par un gestionnaire |
| `errors` | États d'erreur observables (voir [États d'erreur](#états-derreur)) |
| `latency_ms` | Temps de traitement du dossier |

L'EvidenceStore complet de chaque dossier évalué est dans [results/evidence/](results/evidence/) : `claim_id`, `domain`, `evidences` (chaque preuve a `evidence_id`, `source_type`, `source_ref`, `claim`, `confidence`, `attributes`), `fraud`, `consistency`, `errors` et `agents`. Il respecte [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json). Les clauses `C-0X` citées sont portées par les preuves `ev-contract-c-0X`.

## Tests et évaluation

### Tests

`python -m pytest -q` lance 26 tests :

| Fichier | Ce qui est vérifié |
|---|---|
| [tests/test_synthetic_cases.py](tests/test_synthetic_cases.py) | Les 4 cas officiels : décision, route, citations valides, conformité au schéma, citations requises, montant de 1 550 EUR, signaux de fraude de CLM-SYN-003 reliés à des preuves, absence de revue fraude pour l'exclusion de CLM-SYN-004 |
| [tests/test_guards.py](tests/test_guards.py) | Citation inventée détectée ; arbitre qui invente une citation forcé en `human_review` ; pièce introuvable ; devis sans montant (`extraction_failed`) ; date invalide (`invalid_input`) ; arbitre aveugle (signature, aucune lecture de fichier, même décision après sérialisation du store) ; format `data/sample-claim` ; confiance plafonnée des revues humaines |
| [tests/test_api.py](tests/test_api.py) | Routes de l'API : santé, liste des cas, analyse de CLM-SYN-001, 404, envoi d'un dossier avec image et devis |

### Évaluation

```bash
python scripts/evaluate.py
```

Le script traite les deux jeux avec les polices de `data/synthetic-dataset/policies.json`, compare chaque décision aux attendus et écrit [results/metrics.json](results/metrics.json) et [results/RESULTS.md](results/RESULTS.md) (tableaux attendu / obtenu par dossier). Détail des fichiers : [results/README.md](results/README.md).

| Jeu | Contenu |
|---|---|
| `official-dev` | Les 4 dossiers de `data/synthetic-dataset`, étiquettes fournies par le kit |
| `team-holdout` | 9 dossiers écrits par l'équipe ([data/team-holdout/README.md](data/team-holdout/README.md)) |

Chiffres de la dernière exécution enregistrée (`results/metrics.json`, générée le 2026-12-10) :

| Métrique | official-dev (4) | team-holdout (9) | Global (13) |
|---|---|---|---|
| Exactitude de la décision | 100 % | 100 % | 100 % |
| Exactitude de la route | 100 % | 100 % | 100 % |
| Exactitude du niveau de fraude | 100 % | 77,8 % | 84,6 % |
| Exactitude du montant éligible | sans objet | 100 % | 100 % |
| Taux de revue humaine | 50 % | 66,7 % | 61,5 % |
| Précision / rappel de la mise en revue | 100 % / 100 % | 100 % / 100 % | 100 % / 100 % |
| Citations requises retrouvées | 100 % | 87,5 % | 92,9 % |
| Décisions avec citation invalide | 0 % | 0 % | 0 % |
| Fraude `high` : précision / rappel / F1 | 1 / 1 / 1 | — / 0 / — | 1 / 0,5 / 0,667 |
| Latence moyenne | 57,09 ms | 52,01 ms | 53,57 ms |
| Latence p95 | 69,03 ms | 91,92 ms | 91,92 ms |
| Coût par dossier | 0 EUR | 0 EUR | 0 EUR |

Les latences varient d'une exécution à l'autre. Écarts restants sur `team-holdout` :

- **HO-002** : risque de fraude attendu `medium`, obtenu `low` (seul `NO_VISIBLE_DAMAGE` est détecté, score 0,2), et la clause C-01 attendue n'est pas citée ;
- **HO-008** : route `fraud_review` correcte, mais risque attendu `high`, obtenu `medium` (score 0,473, sous le seuil de 0,5).

### Modèle image

YOLOv8n fine-tuné sur VehiDE (20 epochs, GPU Tesla T4), mesuré sur le split de validation de 2 322 images ([training/README.md](training/README.md)) :

| mAP50 | mAP50-95 | Précision | Rappel |
|---|---|---|---|
| 0,416 | 0,257 | 0,528 | 0,404 |

Le modèle détecte bien les vitres brisées (mAP50 0,764) et les pièces manquantes (0,602), mal les bosses (0,206) et les rayures (0,252).

## Données et licences

| Jeu de données | Origine | Licence | Dans le dépôt |
|---|---|---|---|
| `data/sample-claim`, `data/synthetic-dataset` | Kit synthétique du hackathon, entièrement fictif | Fourni par les organisateurs pour le hackathon | Oui |
| `data/team-holdout` | 9 dossiers fictifs écrits par l'équipe, avec résultats attendus | Créé par l'équipe | Oui |
| VehiDE (photos de dommages annotées) | [Kaggle](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) | Apache 2.0 (indiquée sur la page) | Non : téléchargé en local dans `data/vehide/`, exclu par le `.gitignore` ([data/vehide/README.md](data/vehide/README.md)) |

Aucune donnée personnelle réelle n'est utilisée. Les poids du modèle (`*.pt`, `*.pth`, `*.onnx`), les données VehiDE, leur conversion (`data/vehide_yolo/`) et les sorties d'entraînement (`runs/`) sont exclus de Git.

## Limites connues

- **Images du kit :** ce sont des SVG ; ils sont analysés à partir de leurs métadonnées textuelles, pas de leurs pixels. La vision par ordinateur (YOLO) ne s'applique qu'aux photos.
- **Zone sur photo :** VehiDE annote le type de dommage, pas la pièce du véhicule. Sur une photo, la zone reste `inconnue` et la cohérence de zone n'est pas vérifiable.
- **Modèle image :** fiable sur les dommages nets (vitre brisée, pièce manquante), faible sur les bosses et les rayures (rappel de 0,18 à 0,25). VehiDE n'a pas de jeu de test séparé : les chiffres du modèle sont mesurés sur le split de validation qui a aussi servi à choisir les poids, ils sont donc probablement un peu optimistes.
- **Jeux d'évaluation :** 13 dossiers seulement. Le jeu `team-holdout` a été écrit par l'équipe, qui connaissait les règles : ses résultats sont probablement optimistes et ne remplacent pas un jeu indépendant.
- **Devis :** lus par expressions régulières sur des libellés fixes (`Montant total TTC`, `Date du devis`, `Zone`). Un devis réel avec une autre mise en page donnera `extraction_failed`. Les PDF scannés (images) ne sont pas lus : il n'y a pas d'OCR.
- **Recherche de clauses :** BM25 compare des mots, pas le sens ; le contrat synthétique est en anglais et court (5 clauses).
- **Pas de modèle de langage :** explications et lettres viennent de modèles de texte fixes. Elles sont vérifiables mais peu variées.
- **Seuils fixés à la main :** poids des signaux, seuils de fraude (0,25 et 0,5) et tolérance de montant (30 %) n'ont pas été calibrés sur des données réelles.
- **Risques :** un faux `covered` automatique entraîne un paiement indu ; c'est pourquoi tout doute (pièce manquante, ambiguïté, incohérence, citation invalide) envoie le dossier vers un gestionnaire. Le score de fraude ne doit jamais servir à refuser un dossier sans revue humaine.
- **Coût :** aucun service payant n'est appelé : 0 EUR par dossier (hors coût ponctuel d'entraînement du modèle, environ 1 h 19 de GPU T4 sur Colab).

## Dépannage

| Problème | Solution |
|---|---|
| PowerShell refuse `.venv\Scripts\Activate.ps1` (« l'exécution de scripts est désactivée ») | Autoriser les scripts pour la session en cours seulement : `Set-ExecutionPolicy -Scope Process RemoteSigned`, puis relancer `.venv\Scripts\Activate.ps1`. Autre solution : utiliser cmd et `.venv\Scripts\activate.bat` |
| `No module named vericlaim` | La commande a été lancée depuis un autre dossier. Revenir à la racine du dépôt (le dossier qui contient `vericlaim/`) et relancer |
| `ModuleNotFoundError: No module named 'ultralytics'` ou `'PIL'` | Uniquement pour l'analyse de photos : `pip install ultralytics` dans l'environnement virtuel activé |
| Port 8000 déjà utilisé au lancement de l'API (`[Errno 10048]` sous Windows, `address already in use` ailleurs) | Choisir un autre port : `uvicorn api.main:app --reload --port 8001`, puis ouvrir http://127.0.0.1:8001/docs |
| Les photos sortent en `low_quality: ... modele image absent` | Le modèle n'est pas installé : voir [Modèle de détection des dommages](#modèle-de-détection-des-dommages-optionnel). Sans modèle, c'est le comportement prévu |
| Une photo sort en `low_quality: image trop petite` | L'image fait moins de 224 pixels de côté |
| `invalid_input: police introuvable ou absente` sur `data/team-holdout/claims.json` | Ce dossier ne contient pas de `policies.json` : ajouter `--policies data/synthetic-dataset/policies.json` |
| `python` introuvable sous Linux / macOS | Utiliser `python3` |
