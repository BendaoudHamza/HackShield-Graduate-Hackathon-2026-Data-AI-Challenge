# VeriClaim — équipe DATA_GIRLS

VeriClaim traite un dossier de sinistre automobile (formulaire, devis, photos) et produit une décision **explicable et vérifiable** :

- une décision : `covered`, `not_covered` ou `undetermined` ;
- une route : `automatic`, `human_review` ou `fraud_review` ;
- un score de fraude dont chaque signal est expliqué ;
- des citations qui renvoient toutes à des preuves de l'EvidenceStore ;
- un projet de lettre à valider par un gestionnaire.

Le sujet et les consignes d'origine du kit sont dans [README_KIT.md](README_KIT.md).

## Équipe

| Équipe | Membres | Branche |
|---|---|---|
| DATA_GIRLS | Nawal El-aaraj, Khaoula Baadi | `BRANCH_DATA_GIRLS` |

## Installation

Il faut Python 3.10 ou plus récent.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

**Modèle image (optionnel).** Le détecteur de dommages n'est utile que pour analyser de vraies photos. Pour l'activer :

1. installer la bibliothèque : `pip install ultralytics` ;
2. télécharger les poids depuis [Google Drive](https://drive.google.com/file/d/1mc_ARt8f7dgppIhFQmzzZH1Er25nodOG/view?usp=sharing) ;
3. placer le fichier dans `models/damage_yolo.pt`.

Sans ce modèle, l'agent image traite les illustrations SVG du kit et classe les photos en `low_quality`. Pour le réentraîner, voir [training/README.md](training/README.md).

## Commandes

| Commande | Effet |
|---|---|
| `python -m vericlaim data/sample-claim/claim.json` | Traite un dossier et affiche la décision en JSON |
| `python -m vericlaim data/synthetic-dataset/claims.json --claim-id CLM-SYN-001` | Traite un dossier d'un fichier qui en contient plusieurs |
| `python -m vericlaim <dossier.json> --show-store` | Affiche aussi l'EvidenceStore complet |
| `uvicorn api.main:app --reload` | Lance l'API sur http://localhost:8000 (documentation sur `/docs`) |
| `python scripts/demo.py --claim-id CLM-SYN-003` | Démonstration commentée d'un dossier dans le terminal (dossier, agents, EvidenceStore, décision, lettre) |
| `python scripts/demo.py --claim-id CLM-SYN-001 --degrade` | Même démonstration, puis rejoue le dossier sans devis et avec une date invalide |
| `python -m pytest -q` | Lance les tests |
| `python scripts/evaluate.py` | Évalue les jeux `official-dev` et `team-holdout` et écrit les résultats dans `results/` |

Si un fichier `policies.json` se trouve dans le même dossier que le dossier de sinistre, il est chargé automatiquement. Sinon, on le passe avec `--policies <chemin>`.

Routes de l'API :

| Route | Rôle |
|---|---|
| `GET /api/health` | État du service |
| `GET /api/cases` | Liste des dossiers synthétiques |
| `POST /api/cases/{claim_id}/analyze` | Analyse un dossier synthétique |
| `POST /api/analyze` | Analyse un dossier envoyé par formulaire, avec ses pièces jointes |
| `GET /api/metrics` | Dernières métriques produites par `scripts/evaluate.py` |

## Architecture

```text
 dossier (JSON + pièces jointes)
        │
        ▼
 ┌──────────────┐   invalid_input
 │  validation  │──────────────────────────────┐
 └──────┬───────┘                              │
        ▼                                      │
 ┌───────────────────────────────────────┐     │
 │ agents : formulaire │ document │ image│     │  low_quality
 └──────┬────────────────────────────────┘     │  extraction_failed
        ▼                                      │
 ┌──────────────────────────────────────────────┐
 │               EvidenceStore                  │  ◄── seule source de l'arbitre
 └──────┬───────────────────────────────────────┘
        ▼
 ┌──────────────┐   ┌──────────┐   ┌───────────────────┐
 │  cohérence   │──►│  fraude  │──►│ RAG contrat (BM25)│
 └──────────────┘   └──────────┘   └─────────┬─────────┘
                                             ▼
                                 ┌──────────────────────┐
                                 │   arbitre aveugle    │
                                 └──────────┬───────────┘
                                            ▼
                                 ┌──────────────────────┐   citation_invalid
                                 │ contrôle citations   │──► revue humaine
                                 └──────────┬───────────┘
                                            ▼
                                 ┌──────────────────────┐
                                 │   projet de lettre   │
                                 └──────────┬───────────┘
                                            ▼
                                   CLI / API FastAPI
```

L'orchestrateur ([vericlaim/pipeline.py](vericlaim/pipeline.py)) est du code déterministe : il appelle les étapes dans cet ordre, relance un agent en cas de panne passagère (2 tentatives au plus), puis vérifie l'EvidenceStore avec [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json) avant de le passer à l'arbitre.

### Rôle de chaque module

| Module | Rôle |
|---|---|
| [vericlaim/models.py](vericlaim/models.py) | Modèles pydantic : `Evidence`, `EvidenceStore`, `Fraud`, `Consistency`, `Decision`, statut des agents |
| [vericlaim/validation.py](vericlaim/validation.py) | Valide et normalise le dossier : champs obligatoires, dates, pièces jointes, police, libellés de garantie |
| [vericlaim/agents/form_agent.py](vericlaim/agents/form_agent.py) | Transforme le formulaire et la police en preuves (`ev-form-*`, `ev-policy-*`) |
| [vericlaim/agents/document_agent.py](vericlaim/agents/document_agent.py) | Extrait montant, date et lignes du devis texte ou PDF (`ev-pdf-*`) |
| [vericlaim/agents/image_agent.py](vericlaim/agents/image_agent.py) | Analyse les images : métadonnées des SVG du kit, ou détection YOLO sur photo (`ev-img-*`) |
| [vericlaim/consistency.py](vericlaim/consistency.py) | Croise les preuves : dates, montants, zones endommagées, pièces manquantes |
| [vericlaim/fraud.py](vericlaim/fraud.py) | Calcule le score de fraude à partir de signaux pondérés et explicables |
| [vericlaim/contract_rag.py](vericlaim/contract_rag.py) | Retrouve les clauses du contrat avec BM25 et les ajoute comme preuves (`ev-contract-c-0X`) |
| [vericlaim/arbiter.py](vericlaim/arbiter.py) | Applique les règles de décision en ne lisant que l'EvidenceStore, contrôle les citations, rédige la lettre |
| [vericlaim/pipeline.py](vericlaim/pipeline.py) | Orchestrateur : enchaîne les étapes, gère les reprises et les erreurs |
| [vericlaim/\_\_main\_\_.py](vericlaim/__main__.py) | Interface en ligne de commande |
| [api/main.py](api/main.py) | API FastAPI |
| [scripts/evaluate.py](scripts/evaluate.py) | Évaluation et métriques |
| [training/](training/) | Conversion de VehiDE au format YOLO et entraînement du détecteur |
| [tests/](tests/) | Tests des cas synthétiques, des garde-fous et de l'API |

### Règles de l'arbitre

Les règles sont appliquées dans l'ordre. La première qui s'applique fixe la décision.

| N° | Condition | Résultat |
|---|---|---|
| 0 | Dossier invalide | `undetermined`, `human_review` |
| 1 | Type d'incident exclu, garantie absente ou sinistre hors période | `not_covered`, `automatic` |
| 2 | Pièce manquante | `undetermined`, `human_review`, sans présumer de fraude |
| 3 | Risque de fraude élevé ou incohérence forte | `undetermined`, `fraud_review` |
| 4 | Dossier ambigu ou preuve trop incertaine | `undetermined`, `human_review` |
| 5 | Sinon | `covered`, `automatic`, franchise déduite |

Garde-fou final : si une citation ne correspond à aucune preuve de l'EvidenceStore, la décision passe en `human_review` avec l'erreur `citation_invalid`.

## Partie déterministe et partie probabiliste

| Déterministe (même entrée, même sortie) | Probabiliste |
|---|---|
| Orchestrateur, validation, agents formulaire et document, cohérence, score de fraude, recherche BM25, arbitre, contrôle des citations, lettre (modèle fixe) | Détection des dommages par YOLO sur les photos : boîtes et confiance dépendent du modèle entraîné |

L'analyse des SVG du kit repose sur leurs métadonnées : elle est donc aussi déterministe. Chaque preuve porte un champ `confidence` entre 0 et 1, que l'arbitre utilise pour envoyer en revue humaine les preuves trop incertaines.

## États d'erreur

Les erreurs restent visibles dans `errors` de l'EvidenceStore et de la décision, et dans le statut de chaque agent (`agents`).

| État | Quand | Effet |
|---|---|---|
| `invalid_input` | Champ obligatoire absent, date invalide, format inconnu, EvidenceStore non conforme au schéma | `undetermined`, `human_review` |
| `low_quality` | Image illisible, corrompue ou non analysable | Pas de nouvel essai, pièce signalée |
| `extraction_failed` | Devis vide ou montant introuvable | Pas de nouvel essai, pièce signalée |
| `citation_invalid` | Citation absente de l'EvidenceStore | Passage forcé en `human_review` |
| `needs_human_review` | Toute route autre que `automatic` | Le dossier attend un gestionnaire |
| `error` | Panne inattendue d'un agent | Nouvel essai, puis erreur visible si l'échec persiste |

## Score de fraude

Chaque signal détecté apporte un poids `w`. Les signaux se combinent ainsi :

```text
score = 1 - (1 - w1) × (1 - w2) × … × (1 - wn)
```

Le score reste entre 0 et 1. Un signal seul ne peut pas dépasser son propre poids.

| Signal | Poids | Déclencheur |
|---|---|---|
| `DATE_ESTIMATE_BEFORE_INCIDENT` | 0,40 | Devis daté avant le sinistre |
| `AMOUNT_MISMATCH` | 0,35 | Montant du devis différent du montant déclaré |
| `NO_VISIBLE_DAMAGE` | 0,20 | Aucune image ne montre de dommage |
| `ZONE_MISMATCH` | 0,15 | Zone endommagée différente de celle déclarée |
| `HIGH_AMOUNT` | 0,10 | Montant déclaré supérieur à 5 000 EUR |
| `VAGUE_NARRATIVE` | 0,10 | Description vague (« pendant la nuit », « inconnu », « sans témoin »…) |
| `EARLY_CLAIM` | 0,10 | Sinistre moins de 30 jours après le début du contrat |

| Niveau | Condition |
|---|---|
| `low` (`NOT_APPLICABLE`) | sinistre exclu par le contrat (panne mécanique, garantie absente, hors période) : évaluation de fraude sans objet. Les signaux restent visibles, mais aucune revue fraude n'est déclenchée. Cette règle passe avant les autres. |
| `high` | score ≥ 0,5 : route `fraud_review` |
| `unknown` | devis ou images absents : impossible de conclure |
| `medium` | score ≥ 0,25 |
| `low` | sinon |

Chaque signal garde son explication et les identifiants des preuves qui le justifient.

## Format de sortie

Exemple pour `CLM-SYN-001` (extrait de [results/example-decision.json](results/example-decision.json)) :

```json
{
  "claim_id": "CLM-SYN-001",
  "decision": "covered",
  "route": "automatic",
  "fraud_score": 0.0,
  "fraud_risk": "low",
  "fraud_signals": [],
  "eligible_amount_eur": 1550.0,
  "citations": ["ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-deductible",
                "ev-img-damage-left-side", "C-01", "C-05"],
  "confidence": 0.6,
  "needs_human_review": false,
  "explanation": "Collision couverte (clause C-01). Montant eligible : devis de 1850 EUR moins la franchise de 300 EUR, soit 1550 EUR (clause C-05).",
  "letter_draft": "Objet : votre dossier de sinistre CLM-SYN-001 ...",
  "errors": [],
  "latency_ms": 47.41
}
```

Les clauses `C-0X` sont citées à travers les preuves contrat `ev-contract-c-0X` de l'EvidenceStore. L'EvidenceStore complet de chaque dossier est enregistré dans `results/evidence/` et respecte [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).

Les métriques et le rapport de la dernière évaluation sont dans [results/metrics.json](results/metrics.json) et [results/RESULTS.md](results/RESULTS.md).

## Résultats

Chiffres de la dernière exécution de `python scripts/evaluate.py` ([results/metrics.json](results/metrics.json), généré le 2026-12-10).

### Les 4 cas officiels

| Dossier | Décision | Route | Risque de fraude | Montant éligible | Clauses citées | Attendu / obtenu |
|---|---|---|---|---|---|---|
| CLM-SYN-001 | `covered` | `automatic` | `low` | 1 550 EUR | C-01, C-05 | conforme |
| CLM-SYN-002 | `undetermined` | `human_review` | `unknown` | — | C-03 | conforme |
| CLM-SYN-003 | `undetermined` | `fraud_review` | `high` | — | C-01, C-04 | conforme |
| CLM-SYN-004 | `not_covered` | `automatic` | `low` | — | C-02 | conforme |

« Conforme » signifie que la décision, la route et le risque de fraude obtenus sont ceux attendus dans `expected-results.json`.

### Métriques par jeu

| Métrique | official-dev (4 dossiers) | team-holdout (9 dossiers) |
|---|---|---|
| Exactitude des décisions | 100 % | 100 % |
| Exactitude du routage | 100 % | 100 % |
| Taux de revue humaine | 50 % | 66,7 % |
| Décisions avec citation invalide | 0 % | 0 % |
| Latence moyenne | 57,09 ms | 52,01 ms |
| Latence p95 | 69,03 ms | 91,92 ms |
| Coût par dossier | 0 EUR | 0 EUR |

Le rapport complet, avec le niveau de fraude, les citations requises et la matrice de confusion, est dans [results/RESULTS.md](results/RESULTS.md).

### Modèle image

YOLOv8n fine-tuné sur VehiDE, mesuré sur le split de validation :

| mAP50 | mAP50-95 | Précision | Rappel |
|---|---|---|---|
| 0.416 | 0.257 | 0.528 | 0.404 |

Détails par classe, protocole et analyse : [training/README.md](training/README.md).

## Données et licences

| Jeu de données | Origine | Licence | Dans le dépôt |
|---|---|---|---|
| `data/sample-claim`, `data/synthetic-dataset` | Kit synthétique du hackathon | Fourni par les organisateurs, usage hackathon | Oui |
| `data/team-holdout` | 9 dossiers créés par l'équipe, avec résultats attendus | Créé par l'équipe | Oui |
| VehiDE (photos de dommages annotées) | Dataset public | Apache 2.0 | Non : téléchargé en local (voir [data/vehide/README.md](data/vehide/README.md)) |

Aucune donnée personnelle réelle n'est utilisée. Les poids du modèle (`*.pt`) et les données VehiDE sont exclus de Git par le `.gitignore`.

## Limites connues

- **Images du kit :** ce sont des SVG. Ils sont analysés à partir de leurs métadonnées, pas de leurs pixels. La vraie vision (YOLO entraîné sur VehiDE) ne s'applique qu'aux photos.
- **Holdout :** les dossiers `team-holdout` ont été écrits par l'équipe, qui connaissait les règles. Les résultats sur ce jeu sont donc probablement optimistes.
- **Modèle image :** il est fiable sur les dommages nets (vitre brisée, pièce manquante), mais faible sur les bosses et les rayures.
- **Zone sur photo :** VehiDE n'annote pas la pièce du véhicule. Sur une photo réelle, le modèle détecte le type de dommage mais pas sa zone : la cohérence de zone n'est donc pas vérifiable.
- **RAG lexical :** BM25 compare des mots, pas le sens. Une clause formulée avec d'autres mots peut être manquée.
- **Pas de LLM :** les explications et les lettres viennent de modèles de texte fixes. Elles sont fiables et vérifiables, mais peu variées.
- **Coût :** aucun service payant n'est appelé, soit 0 EUR par dossier (hors coût d'entraînement du modèle YOLO).
