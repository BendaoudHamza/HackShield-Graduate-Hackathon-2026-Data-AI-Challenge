# Contrat d'intégration : agents multimodaux (Ibtissam) et orchestration (Douaa)

> **Remplacé** par le contrat 1.1.0 de Douaa ([douaa-contract-1.1.0/](douaa-contract-1.1.0/)). Points ouverts : [POINTS_A_VALIDER_DOUAA.md](POINTS_A_VALIDER_DOUAA.md). Ce document est conservé pour l'historique.

Statut : PROPOSITION v0.1 (historique). Le schéma officiel `contracts/evidence-store.schema.json` n'est pas modifié.

## 1. Principe

- Chaque agent multimodal est une **fonction pure côté orchestrateur**. Elle reçoit une entrée typée et renvoie un `AgentResult`. Elle ne lève jamais d'exception non gérée.
- L'EvidenceStore reste **celui de Douaa**. Mes agents renvoient des preuves conformes, et c'est son module `backend/evidence/` qui les insère, valide l'unicité et rejette les citations invalides.
- Les données de visualisation (bbox, masques, texte OCR complet) passent par un canal **séparé** des preuves (`artifacts`). L'arbitre ne les reçoit jamais, ce qui préserve son aveuglement aux pièces brutes.

## 2. Entrée

```python
class ClaimFile(BaseModel):
    file_id: str            # identifiant stable, ex. "f-damage-left-side"
    path: Path              # chemin absolu déjà résolu et confiné par l'API
    declared_type: Literal["image", "pdf", "document", "audio", "unknown"]
    original_name: str      # nom affiché ; sert de base au source_ref
    sha256: str
    size_bytes: int

class AgentInput(BaseModel):
    claim_id: str
    run_id: str
    files: list[ClaimFile]          # seulement les pièces pertinentes pour cet agent
    form: dict | None = None        # formulaire brut (agent formulaire uniquement)
    deadline_s: float = 60.0        # budget de temps fixé par l'orchestrateur
```

## 3. Sortie

```python
AgentStatus = Literal[
    "ok",                 # au moins une preuve valide produite
    "partial",            # certaines pièces traitées, d'autres en erreur
    "invalid_input",      # type non supporté, fichier vide, formulaire illisible
    "low_quality",        # image floue ou hors domaine, OCR de confiance insuffisante
    "extraction_failed",  # aucune voie d'extraction n'a abouti
    "unavailable",        # dépendance externe indisponible (API, quota, timeout)
]

class AgentError(BaseModel):
    code: AgentStatus
    message: str            # message lisible, sans secret ni contenu brut sensible
    source_ref: str | None
    retryable: bool         # True pour timeout ou rate limit ; l'orchestrateur décide du retry

class AgentMetrics(BaseModel):
    latency_ms: float
    engine: str             # ex. "txt-regex", "pdfium-text", "rapidocr", "openai-vision", "opencv"
    engines_tried: list[str]
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0   # calculé à partir de la table de prix configurée, documentée
    retries: int = 0

class AgentResult(BaseModel):
    agent: Literal["form", "document", "vision", "audio"]
    agent_version: str
    status: AgentStatus
    evidences: list[Evidence]       # conformes à evidence-store.schema.json
    errors: list[AgentError]
    metrics: AgentMetrics
    artifacts: dict                 # pour l'UI uniquement, jamais transmis à l'arbitre
```

Point d'entrée : `backend/multimodal/__init__.py` expose `run_form_agent`, `run_document_agent`, `run_vision_agent` et `run_audio_agent`, toutes avec la signature `(AgentInput) -> AgentResult` (sync, ou async si Douaa préfère).

## 4. Conventions des preuves

- `evidence_id` : `ev-<modalité>-<sujet>[-<qualificatif>]`, en minuscules ASCII, par exemple `ev-form-incident-date`, `ev-pdf-estimate-amount` ou `ev-image-left-side-damage`. En cas de collision, on ajoute un suffixe numérique. L'unicité finale est garantie par l'EvidenceStore de Douaa.
- `source_ref` : `<nom-de-fichier>#<localisation>`, par exemple `claim.json#/incident/date`, `repair-estimate.txt#line-5` ou `damage-left-side.svg#bbox=0.39,0.40,0.52,0.56`.
- `confidence` : confiance calibrée de l'extraction, **pas** une probabilité de fraude.
- Le texte de `claim` est factuel et rédigé en français, sans conclusion de couverture ni de fraude.
- Noms d'attributs normalisés (alignés sur `expected-evidence-store.json`) :

| Agent | evidence_id (exemples) | attributes |
| --- | --- | --- |
| form | `ev-form-incident-date` | `incident_date` (ISO 8601) |
| form | `ev-form-incident-type` | `incident_type` (`collision`, `mechanical_failure`, ...) |
| form | `ev-form-declared-amount` | `declared_amount_eur` |
| form | `ev-form-description` | `description`, `language` |
| form | `ev-form-policy-reference` | `policy_id` |
| form | `ev-form-attachments` | `attachment_count`, `image_count`, `repair_document_count`, `files` |
| document (`source_type: pdf`) | `ev-pdf-estimate-amount` | `amount_eur`, `currency`, `tax_basis` (TTC/HT) |
| document | `ev-pdf-estimate-date` | `estimate_date` |
| document | `ev-pdf-estimate-reference` | `document_reference` |
| document | `ev-pdf-damaged-zones` | `zones` (liste normalisée) |
| document | `ev-pdf-vehicle` | `vehicle_model` |
| (tous les documents) | — | `extraction_engine`, `field_method`, `injection_suspected` |
| vision | `ev-image-<stem>-damage` ou `-clear` | `zone`, `severity` (`none`, `minor`, `moderate`, `severe`), `damage_type`, `view`, `bbox`, `image_quality` |
| audio (P2) | `ev-audio-<fait>` | valeur, `t_start`, `t_end` |

Remarque : le suffixe `-damage` ou `-clear` dépend du **résultat de l'analyse**, jamais du nom de fichier.

## 5. Ce dont le frontend a besoin de l'API de Douaa

| Méthode | Route | Usage (page) |
| --- | --- | --- |
| POST | `/api/claims` (multipart : formulaire et fichiers) | Portail client |
| GET | `/api/claims?status=&route=` | Dashboard, file de revue |
| GET | `/api/claims/{id}` | Suivi du dossier |
| GET | `/api/claims/{id}/evidence-store` | Toutes les pages d'analyse |
| GET | `/api/claims/{id}/agents/{agent}` | Pages Vision et Document (`AgentResult` complet, avec `artifacts`) |
| GET | `/api/claims/{id}/decision` | Decision Intelligence (décision, citations, lettre) |
| GET | `/api/claims/{id}/graph` | Evidence Graph |
| GET | `/api/claims/{id}/runs/{run_id}/events` (SSE) | Command Center |
| GET | `/api/files/{file_id}` | Prévisualisation sécurisée (pas de chemin dans l'URL) |
| POST | `/api/claims/{id}/review-actions` | Revue humaine : `{action: approve, override, request_documents, escalate, reason, actor}` |
| GET | `/api/claims/{id}/review-actions` | Historique |
| GET | `/api/metrics/overview` | Dashboard |
| GET | `/api/evaluation/latest` | Evaluation Lab |

Pour simplifier, je peux livrer les routes `/api/claims/{id}/agents/*` et `/api/files/*` dans `backend/multimodal/router.py` (`APIRouter`). Douaa les monte avec une seule ligne `app.include_router(...)`.

### Événements d'exécution (Command Center)

```json
{ "run_id": "...", "claim_id": "...", "seq": 7, "ts": "2026-12-10T10:00:00.123Z",
  "node": "vision", "status": "pending|running|succeeded|failed|retrying|skipped",
  "attempt": 1, "duration_ms": 842, "evidence_ids": ["ev-image-left-side-damage"],
  "error": { "code": "unavailable", "message": "...", "retryable": true } }
```

### Graphe de preuves

Le schéma officiel stocke `consistency.issues` comme une liste de chaînes, sans lien vers les preuves. Il faut donc une structure de graphe **à part**, produite par Douaa :

```json
{ "nodes": [ { "id": "ev-pdf-estimate-date", "kind": "source|evidence|clause|contradiction|risk_signal|decision", "label": "...", "ref": "..." } ],
  "edges": [ { "source": "...", "target": "...", "relation": "extracted_from|supports|contradicts|cites|triggers" } ] }
```

## 6. Questions ouvertes pour Douaa

1. Signatures sync ou async ? L'orchestrateur LangGraph applique-t-il lui-même les retries à partir de `retryable` ?
2. Est-il d'accord pour ajouter l'état `unavailable` aux états d'erreur de ARCHITECTURE.md ?
3. Qui charge `policies.json` et produit les preuves `source_type: contract` ? (Proposition : elle, via le RAG.)
4. CLM-SYN-003 : `expected-results.json` exige C-01 et C-04, alors que le guide évaluateur ne cite que C-04.
5. Persistance des actions de revue humaine : SQLite local ou Supabase ?
6. Format du `run_id` et transport des événements : SSE ou polling ?
