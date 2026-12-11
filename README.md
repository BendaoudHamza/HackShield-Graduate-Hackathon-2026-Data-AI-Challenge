# VeriClaim Hackathon

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## How to run the platform

Lancer les trois services depuis la racine du dépôt, avec Docker Desktop déjà démarré (Docker Compose v2). Le premier démarrage télécharge les images et installe les dépendances.

```powershell
docker compose up --build -d
```

Une fois les conteneurs démarrés :

| Service | Adresse |
| --- | --- |
| Espace client | http://127.0.0.1:3000 |
| File agent | http://127.0.0.1:3000/agent |
| API backend (Swagger) | http://127.0.0.1:8000/docs |
| Service vision (Swagger) | http://127.0.0.1:8001/docs |

Vérifier l’état :

```powershell
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
```

Le portail client et la file agent fonctionnent sans clé API. Les dossiers déposés sont enregistrés pour une revue manuelle.

La prédiction d’image demande le poids V6 local, non versionné dans Git. Le placer ici avant le démarrage :

```text
vision-service/models/best.pt
```

Sans ce fichier, le service vision répond sur `/health`, mais `/ready` reste indisponible et la prédiction est désactivée. Avec le fichier en place, attendre que tous les contrôles de santé passent :

```powershell
docker compose up --build -d --wait
Invoke-RestMethod http://127.0.0.1:8001/ready
```

Les explications Groq sont facultatives. Pour les activer, copier l’exemple, renseigner `GROQ_API_KEY` dans `.env`, puis recréer le backend :

```powershell
Copy-Item .env.example .env
docker compose up --build -d backend
```

Arrêter la plateforme :

```powershell
docker compose down
```

`docker compose down -v` supprime aussi le volume des pièces déposées. Pour lancer chaque service sans Docker, suivre [Run services individually](#run-services-individually).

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

## Infrastructure VeriClaim

### Portails client et agent

L’interface Next.js, TypeScript et Tailwind est disponible sur
http://127.0.0.1:3000 après `docker compose up --build -d`.
L’espace client permet de déposer un formulaire et des pièces, puis de
suivre le dossier avec la référence retournée. L’espace agent
(`/agent`) affiche la file, permet de télécharger les pièces et d’enregistrer
une décision motivée. La décision est consultable dans le suivi client.

Le backend réutilise l’ingestion et stocke les dossiers et pièces dans
`portal.sqlite3` sur le volume d’uploads. Le dépôt passe en revue manuelle.
Le traitement automatique des dépôts dépend du raccordement des agents
d’extraction à l’EvidenceStore. Le portail est destiné aux données
synthétiques sur l’interface locale de la machine et fonctionne sans comptes
ni clé LLM.

Le backend expose aussi une analyse multipart avec les agents et la vision CPU V6. Voir la section Analyse de sinistre.

Cette infrastructure fournit le socle du workflow. Le backend expose aussi
`POST /claims/contract-reasoning` pour évaluer la couverture du contrat synthétique
à partir de preuves déjà extraites. Le format des preuves et des citations est
décrit dans [ARCHITECTURE.md](ARCHITECTURE.md#raisonnement-contractuel).

### Architecture

```mermaid
flowchart LR
    Browser[Browser] -->|HTTP :3000| Web[Next.js client and agent portals]
    Web -->|HTTP backend:8000| Backend[FastAPI backend]
    Backend -->|HTTP image prediction| Vision[FastAPI vision service]
    Backend -->|read-only| Data[(data and contracts)]
    Backend -->|read/write| Results[(results)]
    Backend -->|read/write| Uploads[(named uploads volume)]
    Vision -->|read-only| Models[(vision-service/models)]
```

The three containers share the `vericlaim-network` bridge network. The browser talks to the Next.js portal, which calls the backend. In the analysis workflow, the backend sends prepared JPEG/PNG bytes to the vision service over HTTP. The backend securely rasterizes supported SVG before inference. The vision service can start without its model, but `/ready` remains unavailable and prediction is disabled until the pinned checkpoint is mounted.

### Project structure

```text
backend/                 FastAPI API, settings, logging and vision HTTP client
  app/api/               Health, claim processing and portal routes
  app/clients/           Outbound service clients
  tests/                 Backend unit and integration tests
vision-service/          FastAPI CPU inference service
  app/api/               Liveness, readiness and prediction routes
  app/inference/         Checkpoint verification and YOLO inference
  models/                Pinned local V6 model weights (not committed)
  tests/                 Vision service tests
web/                     Next.js client and agent portals
contracts/               Existing AXA JSON contracts (read-only in Docker)
data/                    Existing synthetic claims and optional local datasets
results/                 Writable output directory
docker-compose.yml       Local infrastructure and web portals
```

### Service responsibilities

| Service | Responsibility | Host URL |
| --- | --- | --- |
| `backend` | API health and asynchronous Vision Agent integration | http://localhost:8000 |
| `vision-service` | CPU image inference and model readiness | http://localhost:8001 |
| `web` | Client and agent portals | http://127.0.0.1:3000 |

The backend exposes `GET /`, `GET /health`, `GET /health/vision`, and Swagger documentation at `/docs`. The vision service exposes `GET /` and `GET /health` as liveness checks, `GET /ready` as model readiness, and `POST /api/v1/predict` for bounded JPEG/PNG input. Empty detections are a successful response.

### Prerequisites

- Docker Desktop with Docker Compose v2, running on Windows.
- Git for source control.
- Python 3.11 for running the services or tests outside Docker.

### Environment configuration

Compose uses safe defaults and does not require a `.env` file. To customize ports or settings in PowerShell, copy the example and edit `.env`:

```powershell
Copy-Item .env.example .env
```

The key settings are `BACKEND_PORT` (8000), `VISION_PORT` (8001), `WEB_PORT` (3000), `VISION_SERVICE_URL` (`http://vision-service:8001`), `BACKEND_URL` (`http://backend:8000`), `MODEL_PATH` (`/app/models/best.pt`), and `VISION_TIMEOUT_SECONDS` (30 seconds). The Vision Service pins the V6 checksum in code. Image bounds, class map, size, confidence threshold, NMS threshold, and inference concurrency are explicit settings in `.env.example`. Leave secrets out of Git. No external API key is needed for vision inference.

Before starting the vision container, place the authorized checkpoint at `vision-service/models/best.pt`. The directory is Git-ignored, excluded from the Docker build context, and mounted read-only into the container. The service does not download or train models. It rejects a checkpoint whose SHA-256 does not match the verified V6 artifact.

### Start and stop with Docker Compose

Run from this repository directory:

```powershell
docker compose up --build
```

Wait for health checks and inspect service state:

```powershell
docker compose up --build -d --wait
docker compose ps
```

Use the host URLs listed above. Check health in PowerShell:

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/health/vision
Invoke-RestMethod http://localhost:8001/health
Invoke-RestMethod http://localhost:8001/ready
```

Open the API documentation at http://localhost:8000/docs and http://localhost:8001/docs. The portal is at http://localhost:3000.

Stop containers and the Compose network:

```powershell
docker compose down
```

Uploaded documents remain in the named `vericlaim-uploads` volume. Results are written to the local `results/` directory. Input `data/`, `contracts/`, and model files are mounted read-only. `docker compose down -v` removes named volumes and their contents.

### Run services individually

In separate PowerShell terminals, install each service's dependencies and launch Uvicorn or Next.js:

```powershell
Push-Location backend
python -m pip install -r requirements.txt
$env:VISION_SERVICE_URL = "http://127.0.0.1:8001"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
Pop-Location
```

```powershell
Push-Location vision-service
python -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
$env:MODEL_PATH = (Resolve-Path .\models\best.pt).Path
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001
Pop-Location
```

```powershell
Push-Location web
npm ci
$env:BACKEND_URL = "http://127.0.0.1:8000"
npm run dev
Pop-Location
```

### Claim analysis API

`POST /api/v1/claims/analyze` accepts a `multipart/form-data` submission. Send the claim JSON as the text field `claim`, each file as an `attachments` part, and optionally `generate_letter=true` to request a draft. Omit the letter option to receive analysis only.

Use the existing claim JSON structure. For this endpoint each declared attachment path is a basename, such as `repair-estimate.txt`. Set it to the exact multipart filename. If a dataset uses relative directories in attachment references, replace those references with their basenames in the submitted copy of the JSON. The backend resolves references within a temporary directory reserved for this request and removes the files after processing. An omitted upload for a declared attachment becomes a recoverable processing error. An uploaded file must have a matching declaration.

Each request can declare and upload up to eight attachments. Limits are 64 KiB for the claim JSON field, 12 MiB per attachment, and 24 MiB for the complete multipart request.

Run this from the repository root in PowerShell with the backend listening on port 8000.

```powershell
curl.exe --fail-with-body http://localhost:8000/api/v1/claims/analyze `
  -F 'claim=<data/sample-claim/claim.json' `
  -F 'attachments=@data/sample-claim/damage-left-side.svg' `
  -F 'attachments=@data/sample-claim/damage-front-bumper.svg' `
  -F 'attachments=@data/sample-claim/damage-rear-view.svg' `
  -F 'attachments=@data/sample-claim/repair-estimate.txt' `
  -F 'generate_letter=true'
```

The response includes `claim_id`, `status`, `evidence`, `attachments`, `agents`, `contract_reasoning`, `consistency`, `fraud`, `evidence_store`, `decision`, `letter`, `errors`, `processing_ms`, and `created_at`. Use `status` for processing state (`success`, `partial`, or `failed`) and `decision.route` for insurance routing when a decision is available. A successfully analyzed claim can still require human review. Render available results alongside any stage errors and handle nullable reasoning, decision, and letter fields.

Read the request and response schemas in the backend Swagger UI (`/docs`) or `/openapi.json`. The API returns 400 for malformed multipart data, 413 for size limits, 415 for other content types, and 422 for invalid submission fields or invalid claim data. Structurally invalid claims return the analysis error envelope when ingestion reports the failure. Other request errors expose a stable `detail.code`.

The workflow validates `evidence_store` against the repository's JSON Schema and verifies evidence and clause citations before returning a decision. Evidence IDs are unique within a claim. Use `(claim_id, evidence_id)` to identify evidence across claims. The current contract corpus covers the four synthetic policies. Unknown policies and missing evidence needed to establish coverage can result in human review. Vision detections report possible damage classes and boxes. The current model does not determine the side of a vehicle, even when it returns detections.

### Tests and validation

Install development dependencies and run each service's tests from its directory:

```powershell
Push-Location backend
python -m pip install -r requirements-dev.txt
python -m pytest tests
Pop-Location

Push-Location vision-service
python -m pip install -r requirements-dev.txt
python -m pytest tests
Pop-Location

Push-Location web
npm ci
npm run build
Pop-Location
```

Validate Compose configuration and container health with:

```powershell
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
```

### Troubleshooting

- If Docker reports a pipe or daemon connection error on Windows, start Docker Desktop and confirm the current user can access its engine.
- If a host port is occupied, set `BACKEND_PORT`, `VISION_PORT`, or `WEB_PORT` in `.env` and restart Compose.
- If `/health/vision` reports `degraded`, inspect `docker compose logs vision-service`; backend health remains independent.
- `/health` can remain healthy while `/ready` returns 503 if the model is missing, invalid, or not loaded. Prediction requires the exact pinned V6 checkpoint; model weights are not downloaded by this project.
- Inspect logs with `docker compose logs --follow backend vision-service web`.

### Vision smoke test and performance check

With the backend and vision containers ready, run the local smoke benchmark from the backend container. It performs two warmups followed by ten sequential requests over the three official synthetic SVG illustrations. It reports mean, median, and maximum model inference, HTTP request, and total agent latency, plus observed detections. Check resident memory with `docker stats`.

```powershell
docker compose cp backend/scripts/benchmark_vision_agent.py backend:/tmp/benchmark_vision_agent.py
docker compose exec backend python /tmp/benchmark_vision_agent.py
```

These illustrations verify operational wiring only; they are not real vehicle photographs and do not support an accuracy claim. V6 validation and test-set metrics are documented in [ARCHITECTURE.md](ARCHITECTURE.md).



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
