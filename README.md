# VeriClaim

VeriClaim transforme un dossier de sinistre automobile en décision traçable : EvidenceStore validé, clauses citées, score de fraude explicable, routage automatique ou revue humaine, et projet de lettre.

Ce dépôt contient le prototype complet, les données synthétiques du projet et le kit de départ du hackathon. Aucune donnée client réelle, aucun secret et aucun jeu de données sous licence ne sont inclus.

## Démarrage rapide (reproductible)

Prérequis : Python **3.12** et Git. Le modèle ONNX (`models/vehide_yolov8n.onnx`) est déjà dans le dépôt.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --offline
```

Sous Linux/macOS :

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python run.py --offline
```

`run.py --offline` lance l'API et l'interface sur `http://127.0.0.1:8000`, initialise SQLite et précharge les quatre dossiers synthétiques. Le mode offline est déterministe : il n'appelle ni Ollama ni aucun service externe.

### CLI

```powershell
.\.venv\Scripts\python.exe -m backend.cli --offline data/sample-claim/claim.json
.\.venv\Scripts\python.exe -m backend.cli --offline --synthetic CLM-SYN-001 --output results/example-decision.json
```

### Tests et évaluation

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m backend.eval_runner --offline --output results/eval-report.json
.\.venv\Scripts\python.exe -m backend.rag_benchmark --output results/rag-benchmark.json
```

Les tests se lancent depuis n'importe quel répertoire. Le rapport d'évaluation inclut un bloc `metadata` (horodatage UTC, commit Git, état du worktree, version Python, plateforme, mode offline, provenance des labels).

`rag_benchmark` couvre toujours le lexical BM25 ; les colonnes denses nécessitent Ollama local. `llm_benchmark` nécessite aussi Ollama et n'est donc pas reproductible hors ligne.

Pour le lint (optionnel) :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff check backend tests run.py
```

### Mode live avec Ollama (optionnel)

```powershell
ollama pull qwen3.5:2b
ollama pull embeddinggemma-2:270m
.\.venv\Scripts\python.exe run.py --pull
```

Copier `.env.example` vers `.env` pour changer les modèles, l'URL Ollama ou les limites d'upload. Sans Ollama joignable, le système reste en mode offline (BM25 + lettre template).

### OCR scanné (optionnel)

`paddleocr` n'est pas installé par défaut. Pour les PDF/images scannés :

```powershell
.\.venv\Scripts\python.exe -m pip install paddleocr
$env:PADDLEOCR_MODELS_DIR="chemin/vers/modeles"
```

Les `.txt` et PDF à texte natif fonctionnent sans OCR.

## Ce qui est mesuré

| Périmètre | Résultat reproductible |
|---|---|
| Régression officielle (4 dossiers imposés) | `4/4`, `all_passed=true` |
| Suite synthétique de perturbations | `38/38` décisions, `0%` de paiement automatique erroné, `100%` de citations valides |
| Fraude | précision `1.0`, rappel `1.0`, F1 `1.0` (`TP=14, FP=0, TN=24, FN=0`) |
| Latence offline | médiane `≈10–20 ms`, p95 `≈30–55 ms`, max `≈0.2–0.35 s` (démarrage ONNX à froid inclus) |
| YOLOv8n VehiDE | mAP@0.5 `0.4222`, mAP@0.5:0.95 `0.2592`, rappel `0.4230` |

Les labels de la suite synthétique ont été écrits avec les règles : `100%` est un signal de non-régression, pas une preuve de généralisation hors distribution. Les quatre cas officiels restent le test imposé du projet. Les résultats détaillés et leurs limites sont dans [docs/VERICLAIM_IMPLEMENTATION_AND_RESULTS.md](docs/VERICLAIM_IMPLEMENTATION_AND_RESULTS.md) et [docs/DECISIONS.md](docs/DECISIONS.md).

## Garanties de conception

- L'arbitre ne lit que l'EvidenceStore validé, jamais les pièces brutes (vérifié par test AST).
- Toute citation doit pointer vers un `evidence_id` existant ; sinon la sortie est rejetée.
- Une exclusion ne produit pas de refus automatique sans clause citée.
- Une incohérence, une pièce manquante ou un doute route vers la revue humaine.
- Le texte du dossier est traité comme une donnée non fiable : une injection de prompt force au minimum la revue humaine sans changer le type de dommage ni le montant.
- Les uploads sont limités en nombre, taille et extensions ; les noms sont nettoyés et confinés.
- Les chemins d'attachement sont confinés aux répertoires de données autorisés.

## Structure

```text
backend/                 API, orchestration, agents, raisonnement, stockage, CLIs
frontend/                Interface de revue et tableau de bord
data/sample-claim/       Dossier de démonstration synthétique
data/synthetic-dataset/  4 dossiers, polices, clauses et résultats attendus
contracts/               Contrat JSON de l'EvidenceStore
tests/                   Tests unitaires, intégration, API et non-régression
models/                  Détecteur YOLOv8n ONNX et métriques
results/                 Rapport d'évaluation, example-decision, benchmark RAG/LLM
docs/                    Implémentation, décisions, spécifications
```

## Kit de départ et documents du projet

- [BRIEF.md](BRIEF.md) — sujet et objectifs
- [ARCHITECTURE.md](ARCHITECTURE.md) — flux cible
- [EVALUATION.md](EVALUATION.md) — grille de notation
- [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md) — métriques attendues
- [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md) — protocole de notation
- [SUBMISSION.md](SUBMISSION.md) — checklist de rendu
- [DATASETS.md](DATASETS.md) — données autorisées et confidentialité
- [docs/VERICLAIM_IMPLEMENTATION_AND_RESULTS.md](docs/VERICLAIM_IMPLEMENTATION_AND_RESULTS.md) — implémentation et résultats
- [docs/DECISIONS.md](docs/DECISIONS.md) — écarts assumés par rapport à la spécification

## Limites connues

- La détection YOLOv8n est entraînée sur VehiDE ; sa précision reste limitée (mAP@0.5 `0.4222`) et les photos réelles peuvent nécessiter une revue.
- Le score de fraude est un index heuristique explicable, pas une probabilité calibrée ni une preuve de fraude.
- L'OCR arabe/scanné dépend de PaddleOCR et de modèles locaux.
- La suite synthétique ne remplace pas un jeu de validation externe.
- Aucune authenticité de document n'est prouvée : le système détecte des incohérences et des traces de manipulation.

## Licence des données

Chaque équipe doit vérifier la licence des jeux externes utilisés. `data/sample-claim` et `data/synthetic-dataset` sont synthétiques et fournis pour la démonstration.
