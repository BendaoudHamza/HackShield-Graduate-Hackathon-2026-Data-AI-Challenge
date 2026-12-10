# Handoff backend DeepVision — Ibtissam

État vérifié le 10 décembre 2026 sur `feature/douaa-core`. Contrat HTTP `1.1.0` préservé ; les ajouts frontend sont additifs, notamment les métadonnées des pièces et l’évaluation de fraude structurée. Aucun `ObjectId`, chemin de stockage ou contenu brut n’est exposé.

## Architecture opérationnelle

FastAPI appelle `ClaimProcessingService`, qui orchestre un graphe LangGraph déterministe, le Contract Reasoner, le moteur fraude, l’auditeur de cohérence, le Blind Arbiter et le Citation Firewall. Les sorties et historiques sont persistés via `PersistenceService` et PyMongo Async dans MongoDB. Les fichiers bruts restent dans `UPLOAD_STORAGE_ROOT`; MongoDB ne conserve que leurs métadonnées et SHA-256.

Les agents Formulaire, Document, Vision et Audio doivent implémenter `SpecialistAgent.analyze(AgentInput) -> AgentResult`. Le frontend consomme uniquement les schémas de `docs/openapi.json`. Les zones inconnues sont valides avec `zone="unknown"`; elles ne doivent jamais être inventées.

## Configuration

Copier `.env.example` vers `.env` et renseigner localement, sans commit :

- `MONGODB_URI`, `MONGODB_DB` ;
- `UPLOAD_STORAGE_ROOT` ;
- `REVIEW_API_TOKEN` pour les routes de revue ;
- `CORS_ALLOWED_ORIGINS` pour la liste explicite des origines frontend autorisées ;
- `OPENAI_API_KEY` et les modèles OpenAI facultatifs.

La base OpenAI est obligatoirement `https://api.openai.com/v1`. Le démarrage FastAPI ne dépend pas d’OpenAI : le fallback déterministe reste fonctionnel.

## Lancement

```powershell
docker compose up -d mongodb
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --reload
```

API : `http://127.0.0.1:8000/api/v1`
Swagger : `http://127.0.0.1:8000/docs`

## Endpoints opérationnels

- Dossiers : `POST/GET /claims`, `GET /claims/{claim_id}`, `GET /claims/{claim_id}/status`.
- Pièces : `GET /attachments/allowed`, `POST /claims/{claim_id}/attachments`, `GET /claims/{claim_id}/artifacts`.
- Traitement : `POST /claims/{claim_id}/process`.
- Traçabilité : `GET /claims/{claim_id}/events`, `/results`, `/relations`, `/history`.
- Métier : `GET /claims/{claim_id}/evidence`, `/decision`, `/fraud-signals`, `/fraud-assessment`, `/clauses`, `/letter`. Une fraude non évaluable est exposée avec `risk_level="unknown"` et `score=null`, même si le schéma AXA conserve son score brut numérique interne.
- Revue : `GET /reviews/pending`, `/reviews/history`, `POST /reviews/{claim_id}/decision`, `/request-documents`. Envoyer `x-review-token` et `x-reviewer-id`.
- Évaluation : `GET /evaluation/metrics` exécute uniquement les quatre cas officiels.

Toutes les routes publiées sont exécutables : aucune route ne renvoie encore volontairement HTTP 501.

CORS autorise par défaut `http://localhost:5173` et `http://127.0.0.1:5173`, sans credentials navigateur ni wildcard. Les méthodes sont limitées à `GET`, `POST` et `OPTIONS`; adapter `CORS_ALLOWED_ORIGINS` à l’URL exacte du frontend.

## Limites restantes

- Les agents multimodaux d’Ibtissam ne sont pas présents dans cette branche locale ; leur branche n’était pas accessible lors de la validation. Le contrat `SpecialistAgent` est prêt pour leur injection.
- Le traitement démontré résout les pièces synthétiques autorisées sous `data/`; l’upload sécurisé est opérationnel, mais le branchement des fichiers uploadés aux extracteurs réels doit être effectué par les agents multimodaux.
- Le RAG hybride OpenAI est opérationnel et testé en smoke, tandis que le pipeline courant utilise BM25 comme fallback sans coût.
- L’authentification des revues est un token partagé de prototype, pas un IdP/RBAC de production.
- MongoDB local standalone n’offre pas les transactions multidocuments ; les opérations unitaires et verrous optimistes sont utilisés.
