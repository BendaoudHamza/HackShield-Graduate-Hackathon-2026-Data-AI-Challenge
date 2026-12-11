# Architecture backend DeepVision

## Décision d’architecture

Le backend suit une architecture modulaire Evidence-First. Les frontières sont définies par des modèles Pydantic stricts et un graphe déterministe. Les composants multimodaux peuvent échouer indépendamment sans autoriser un contournement des validations.

```text
Ingestion non fiable
  -> validation et classification
  -> spécialistes parallèles
  -> fusion + validation EvidenceStore
  -> RAG contractuel + fraude
  -> cohérence + relations
  -> revalidation
  -> arbitre aveugle
  -> Citation Firewall
  -> décision ou revue humaine
  -> projet de lettre + audit
```

## Modules

| Module | Responsabilité | État phase 1 |
| --- | --- | --- |
| `backend/api` | contrat HTTP versionné et OpenAPI | dossiers et sorties du flux synthétique opérationnels |
| `backend/evidence` | modèles, compatibilité schéma, citations | fondation implémentée |
| `backend/orchestration` | protocoles et graphe LangGraph | graphe synthétique déterministe implémenté |
| `backend/rag` | parsing, BM25, hybride et clauses | fallback BM25 branché ; RRF OpenAI disponible |
| `backend/fraud` | règles, score explicable, seuils absolus/relatifs | implémenté et persisté |
| `backend/coherence` | contradictions dates/montants et ambiguïtés | implémenté |
| `backend/arbiter` | décision sans accès aux pièces | moteur déterministe aveugle branché |
| `backend/letter` | projets de lettres déterministes | implémenté et persisté |
| `backend/persistence` | MongoDB, index, sérialisation BSON, repositories | implémenté |
| `backend/services` | services applicatifs découplés de FastAPI et MongoDB | implémenté initialement |
| `backend/security` | uploads, SHA-256, injection, secrets | implémenté |
| `backend/observability` | événements, résultats, latence et coûts | persisté par run |
| `backend/providers` | adaptateur OpenAI | Structured Outputs et embeddings testés en réseau économique |

## Arbitrage aveugle

`ArbiterInput` ne possède ni pièce jointe, ni chemin, ni formulaire brut. Sa configuration `extra="forbid"` rejette tout champ supplémentaire. `DeterministicBlindArbiter` décide uniquement à partir de l’EvidenceStore validé et des relations.

## Compatibilité et persistance

Le schéma officiel reste la frontière d’échange. MongoDB est la base principale, via `pymongo.AsyncMongoClient`. FastAPI dépend de `PersistenceService`, qui dépend de repositories ; les règles métier ne manipulent ni collection ni `ObjectId`.

Les agrégats bornés sont imbriqués : `EvidenceStore` conserve ses preuves, fraude et cohérence conformément au schéma officiel. Les flux non bornés ou à cycle indépendant sont séparés : événements, résultats d’agents, relations, décisions versionnées, revues, lettres, audits et métriques. Les pièces brutes restent dans un stockage sécurisé externe ; `attachments` ne contient que métadonnées, hash et référence opaque.

Les écritures unitaires utilisent l’atomicité MongoDB. Les mises à jour concurrentes s’appuient sur `version` et un filtre optimiste. Les transactions multidocuments sont réservées à Atlas ou à un replica set ; le Compose local standalone n’en dépend pas.

## Politique d’échec

Les retries sont limités et réservés aux erreurs déclarées `retryable`. Les entrées invalides, citations invalides et insuffisances de preuve ne sont jamais transformées en décision plausible. Elles produisent un état observable ou une revue humaine.

## Dépendances

Python 3.12.10 est vérifié. OpenAI est optionnel au runtime et utilise exclusivement `https://api.openai.com/v1`; l’indisponibilité du fournisseur ne bloque ni FastAPI, ni MongoDB, ni le fallback déterministe.
