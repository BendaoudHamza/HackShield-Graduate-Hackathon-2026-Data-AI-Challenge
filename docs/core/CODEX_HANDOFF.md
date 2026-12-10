# Handoff DeepVision intégré — Ibtissam

État vérifié le 10 décembre 2026 sur `integration/deepvision`. Le contrat HTTP 1.1.0 reste compatible et aucune route publiée ne renvoie volontairement HTTP 501.

## Architecture opérationnelle

FastAPI appelle `ClaimProcessingService`, qui construit un `AgentInput` à partir du dossier et de pièces autorisées. Pour un upload réel, les métadonnées viennent de MongoDB et le résolveur contrôle l'appartenance au dossier, le chemin sous `UPLOAD_STORAGE_ROOT`, la taille, le type et le SHA-256 avant de transmettre un chemin interne aux agents.

LangGraph exécute les agents Formulaire, Document et Vision, puis le moteur fraude, l'auditeur de cohérence, le Contract Reasoner, le Blind Arbiter et le Citation Firewall. Les événements, résultats, relations, décisions et historiques sont persistés avec PyMongo Async. Le Blind Arbiter ne reçoit jamais les pièces brutes. Audio reste prévu mais non disponible.

Les modes d'exécution persistés sont `synthetic`, `real` et `fallback`. Un SVG propre est assaini puis rasterisé en PNG ; un SVG actif ou contenant des références externes est rejeté.

## Configuration privée

Copier `.env.example` vers `.env` sans jamais le commiter, puis définir au minimum :

```dotenv
MONGODB_URI=mongodb://localhost:27017
MONGODB_DB=deepvision
UPLOAD_STORAGE_ROOT=var/uploads
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
REVIEW_API_TOKEN=une-valeur-locale-forte
```

OpenAI est facultatif. Pour l'activer :

```dotenv
DEEPVISION_AI_ENABLED=true
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=valeur-privee
```

La clé ne doit apparaître ni dans Git, ni dans les logs, ni dans les rapports. En cas d'indisponibilité, le pipeline conserve son fallback déterministe observable.

## Lancement

Depuis la racine :

```powershell
docker compose up -d mongodb
.\.venv\Scripts\python.exe -m pip install -e ".[test,multimodal-ocr]"
.\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --reload --host 127.0.0.1 --port 8000
```

Dans un second terminal :

```powershell
cd frontend
npm ci
$env:VERICLAIM_API_URL="http://127.0.0.1:8000"
npm run dev
```

- Frontend : `http://localhost:3000`
- API : `http://127.0.0.1:8000/api/v1`
- Swagger : `http://127.0.0.1:8000/docs`
- MongoDB : `mongodb://127.0.0.1:27017`

Next.js relaie `/api/v1/*` vers FastAPI. Les polices utilisent désormais Segoe UI/Cascadia Mono et leurs fallbacks système : aucun téléchargement Google Fonts n'est requis au démarrage ou pendant les tests.

## Endpoints utiles au frontend

- Dossiers : `POST/GET /claims`, `GET /claims/{claim_id}`, `GET /claims/{claim_id}/status`.
- Pièces : `GET /attachments/allowed`, `POST /claims/{claim_id}/attachments`, `GET /claims/{claim_id}/artifacts`.
- Traitement : `POST /claims/{claim_id}/process`.
- Traçabilité : `GET /claims/{claim_id}/events`, `/results`, `/relations`, `/history`.
- Métier : `GET /claims/{claim_id}/evidence`, `/decision`, `/fraud-signals`, `/fraud-assessment`, `/clauses`, `/letter`.
- Revue : `GET /reviews/pending`, `/reviews/history`, `POST /reviews/{claim_id}/decision`, `/request-documents`.
- Évaluation : `GET /evaluation/metrics`.

Les routes de revue exigent `x-review-token` et `x-reviewer-id`; le token reste côté serveur. Une fraude non évaluable est exposée avec `risk_level="unknown"` et `score=null` dans la vue publique.

## Validation vérifiée

- Suite Python fusionnée : 146 tests réussis, aucun échec.
- Quatre dossiers officiels AXA validés.
- Lint et build Next.js réussis.
- Les quatre scénarios Chrome desktop précédemment en timeout passent avec deux workers (`CI=1`).
- Smoke OpenAI réel : Structured Output avec `gpt-6-luna`, embeddings `text-embedding-3-large`, clauses C-01/C-05 retrouvées.
- Pipeline CLM-SYN-001 avec RAG OpenAI réel : `covered`, `automatic`, 1 550 EUR, Citation Firewall valide.

## Limites

- AudioAgent n'est pas implémenté.
- Le token partagé des routes de revue est adapté au prototype, pas à une production avec IdP/RBAC.
- MongoDB standalone n'offre pas les transactions multidocuments ; les écritures unitaires, index uniques et verrous optimistes restent utilisés.
- Les tests Playwright utilisent des réponses API capturées ; l'E2E API réel upload → agents → décision est couvert côté Python.
