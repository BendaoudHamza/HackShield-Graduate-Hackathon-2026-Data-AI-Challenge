# 1. Audit d'architecture

Version : `integration/deepvision` @ `2039a68`. Méthode : lecture du code, puis vérification en direct sur une API et une base MongoDB isolées. Les références sont données en `fichier:ligne`.

## 1.1 Vue d'ensemble

```
Navigateur ── Next.js 16.5 (App Router, TanStack Query)
               ├─ /api/v1/reviews/*  → proxy serveur (ajoute REVIEW_API_TOKEN + identité)
               └─ /api/v1/*          → rewrite "fallback" vers FastAPI (même origine, pas de CORS)
FastAPI 0.166 (backend/api/main.py)
  ├─ routes dossiers, pièces, traitement, preuves, décision, revue, évaluation
  └─ routes multimodales (backend/multimodal/router.py) : labs, capacités, mesures
ClaimProcessingService (backend/services/claim_processing.py)
  └─ LangGraph (backend/orchestration/graph.py), 5 nœuds en chaîne :
     specialists → analyze → contract_reasoner → validate_evidence → citation_firewall
     specialists = asyncio.gather(Form, Document, Vision, Audio)
PersistenceService (backend/services/persistence.py) → MongoDB 8, 13 collections
```

## 1.2 Points solides
- **Contrat unique** pour les agents : `AgentInput → AgentResult` (Pydantic), avec des codes d'erreur fermés et un `source_ref` traçable. Les 4 agents spécialisés le respectent, et des tests de conformité le vérifient.
- **Décision déterministe et pare-feu de citations.** L'arbitre ne lit que des preuves validées. Une citation qui n'existe pas dans l'EvidenceStore envoie le dossier en revue humaine (`claim_processing.py:179`).
- **Pièces vérifiées avant usage** : appartenance au dossier, chemin confiné, taille et SHA-256 contrôlés (`services/attachments.py:291`). Les SVG sont nettoyés puis rasterisés à l'upload (`security/uploads.py:94`).
- **Verrou de traitement** atomique : `find_one_and_update` sur `version` et `status != processing`. Vérifié : 5 traitements simultanés donnent un seul 202 et quatre 409 (S2).
- **Proxy de revue** côté serveur : le jeton n'atteint jamais le navigateur et l'identité est imposée par le serveur.
- **Évaluation réellement recalculée** : `/evaluation/metrics` réexécute le graphe sur les 4 dossiers. `expected-results.json` sert uniquement à noter le résultat (`evaluation/service.py:19`).

## 1.3 Incohérences et fragilités

| # | Constat | Effet | Référence |
|---|---|---|---|
| AR-1 | Plusieurs écritures sans transaction, et MongoDB sans replica set (donc pas de transaction multi-documents possible) | états partiels après un crash ou un conflit (QA-05, QA-13) | `docker-compose.yml`, `persistence.py:48`, `main.py:371-378` |
| AR-2 | Aucun bail sur l'état `processing` | dossier bloqué pour toujours (QA-02) | `persistence.py:24` |
| AR-3 | Les collections sont historisées par run, mais l'API les relit sans filtre de run | doublons visibles (QA-04) | `persistence.py:65-94` |
| AR-4 | Versions calculées par « lire le max puis insérer +1 » ; seule la décision réessaie | 500 en concurrence (QA-12) | `persistence.py:103,148` |
| AR-5 | Traitement synchrone dans la requête HTTP, avec un 202 trompeur | relances client et retraitements (QA-11) | `main.py:194` |
| AR-6 | `asyncio.gather` sans `return_exceptions` ni délai global par agent | une exception non capturée d'un agent fait échouer tout le dossier ; un appel bloqué bloque la requête (les appels LLM ont un délai de 30 s, mais l'OCR et OpenCV n'en ont pas) | `graph.py:107`, `multimodal/common/llm.py:94` |
| AR-7 | Ni authentification ni rate limit hors revue | exposition des données, coût OpenAI (QA-09) | `main.py` |
| AR-8 | Deux applications ASGI coexistent : `backend.api.main:app`, et `backend.multimodal.integrated_app` / `devserver` hérités de l'intégration | confusion possible au lancement ; la démo doit utiliser `backend.api.main:app` | `backend/multimodal/` |
| AR-9 | Pas de Dockerfile pour l'API ni pour le frontend ; Docker ne sert que pour MongoDB | déploiement manuel ; versions épinglées dans `pyproject.toml` et `package-lock.json` | racine |
| AR-10 | Le graphe LangGraph est une **chaîne linéaire** : les agents tournent en parallèle, sans boucle ni routage dynamique | à présenter honnêtement : orchestration déterministe, pas d'agent autonome | `graph.py:234-245` |

## 1.4 Communications entre modules
- **Frontend → API** : une seule origine. Les types sont générés depuis l'OpenAPI (`frontend/src/lib/api/schema.d.ts`). Un changement de schéma backend impose de régénérer ces types (`scripts/export_openapi.py`).
- **API → agents** : l'API transmet uniquement des `AttachmentRef` vérifiés, jamais un chemin fourni par le client.
- **Agents → EvidenceStore** : les preuves portent un `source_ref` de la forme `<fichier>#<localisateur>` ; les relations et les citations y renvoient.
- **Cœur → frontend** : le graphe ne dessine que des liens présents dans les données (relations, citations, signaux). Une citation absente de l'EvidenceStore est affichée en alerte, jamais masquée.

## 1.5 Priorités recommandées (avant toute mise en production)
1. QA-01 (unicité des pièces), QA-02 (bail de traitement), QA-03 (revue atomique et contrôlée) : ce sont des corruptions de données.
2. QA-04 (filtrage par run côté API) et QA-06 (identifiant de revue unique).
3. Traitement asynchrone (QA-11), limite de corps (QA-10), authentification et rate limit (QA-09).
