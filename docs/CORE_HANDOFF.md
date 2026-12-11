# Core handoff vers Claude Code

## Version et migration obligatoire

Contrat `1.1.0`, additif sauf une correction sémantique indispensable : `GET /api/v1/claims/{claim_id}/events` retourne désormais `list[AgentEvent]`, et non `list[AgentResult]`. Utiliser `/results` pour les résultats agrégés. Adapter le client avant intégration.

## Imports Python communs

```python
from backend.evidence.models import (
    AgentEvent, AgentInput, AgentResult, AttachmentRef,
    DecisionAssertion, Evidence, EvidenceRelation, EvidenceStore,
    SourceDescriptor,
)
from backend.orchestration.contracts import SpecialistAgent
from backend.evidence.attributes import AudioAttributes, ContractAttributes, DocumentAttributes, FormAttributes, VisionAttributes
```

## Interface à implémenter

```python
class VisionAgent:
    name = "vision"
    async def analyze(self, agent_input: AgentInput) -> AgentResult: ...
```

La même interface s’applique à `form`, `document` et `audio`. Ne pas retourner de dictionnaire libre. Ne pas importer un module arbitre ni lire une décision existante.

## Construction d’une preuve

1. Utiliser un `evidence_id` stable `ev-<agent>-<concept>`.
2. Reprendre `source_ref_base` de l’`AttachmentRef`.
3. Ajouter un locator précis après `#`.
4. Définir `attributes.source_id` avec `attachment_id` ou l’identifiant enregistré.
5. Copier `attributes.source_sha256` si le registre possède un hash.
6. Utiliser exclusivement les attributs normalisés de `INTEGRATION_CONTRACT.md`.
7. Omettre une valeur inconnue ou utiliser `null`; ne jamais l’inventer.

## Événements à émettre

Pour chaque tentative : `pending`, `started`, puis `completed`, `failed` ou `skipped`. Avant une nouvelle tentative, émettre `retrying` avec le même `run_id`, `attempt` incrémenté et un `error_code`. `evidence_ids` n’est rempli qu’après production réelle des preuves.

## Relations Evidence Graph

Utiliser `EvidenceRelation` avec `supports`, `contradicts`, `derived_from`, `applies_to`, `raises_risk` ou `referenced_by`. Une absence de donnée n’est pas une contradiction. Une relation doit citer des identifiants existants et contenir une explication courte.

## Endpoints frontend

Générer les types TypeScript depuis `docs/openapi.json`. Toutes les routes publiées sont opérationnelles avec MongoDB. Utiliser `/reviews/pending` pour la file active et `/reviews/history` pour les interventions terminées. `/reviews` est déprécié. Les routes de revue exigent `x-review-token` et `x-reviewer-id`.

## Uploads

Envoyer le corps binaire en `application/octet-stream` avec l’en-tête `x-filename`. Avant envoi, consulter `/attachments/allowed`. Ne jamais transmettre un chemin local Windows dans l’API.

## Vérification avant fusion

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe .\scripts\export_openapi.py
```

Vérifier ensuite que le test `test_exported_openapi_matches_runtime_schema` passe. Ne pas modifier `contracts/evidence-store.schema.json`, `data/` ou les décisions selon `claim_id`.

## Persistance MongoDB

La persistance est transparente pour les agents. Ils continuent à échanger exclusivement les modèles Pydantic 1.1.0. Ne pas importer `pymongo` dans un agent multimodal et ne jamais placer un `ObjectId` dans une preuve ou une réponse frontend. Les événements produits sont persistés séparément par le coordinateur. Les pièces brutes ne sont jamais lues depuis MongoDB par l’arbitre.

## OpenAI

Importer uniquement `OpenAIProvider`, `OpenAISettings` et `OpenAITask` depuis `backend.providers.openai`. Ne jamais importer le SDK dans un agent métier ni journaliser clé, prompt ou pièce brute. Structured Outputs utilise les modèles Pydantic ; le RAG hybride est accessible par `ContractReasoner` avec fallback BM25.
