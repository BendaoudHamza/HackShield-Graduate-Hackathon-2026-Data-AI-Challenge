# Contrat d’intégration DeepVision

**Version :** 1.1.0
**Statut :** stable pour l’intégration initiale
**Périmètre :** backend Douaa, agents multimodaux et frontend Ibtissam

## 1. Principes non négociables

- Le schéma officiel `contracts/evidence-store.schema.json` reste inchangé.
- Les spécialistes produisent uniquement des objets typés ; aucun dictionnaire libre ne traverse une frontière d’agent.
- Le coordinateur est déterministe. Un LLM ne choisit ni les contrôles obligatoires ni leur ordre.
- L’arbitre accepte exclusivement `ArbiterInput`. Ce modèle contient un `EvidenceStore` et des relations, jamais un chemin, une pièce brute ou un `AgentInput`.
- Les fichiers et textes extraits sont des données non fiables. Une instruction présente dans une pièce ne modifie jamais les règles système.
- Une décision est rejetée lorsqu’une citation n’existe pas ou n’a pas de provenance. Le contrôle sémantique de pertinence doit indiquer explicitement s’il a été exécuté.
- Les exemples OpenAPI décrivent un contrat ; ils ne constituent pas des résultats d’exécution.

## 2. Versionnement et compatibilité

La version d’API est portée par le préfixe `/api/v1`. Les modèles internes sont importés depuis `backend.evidence.models`. Les changements additifs restent compatibles dans la version 1. Toute suppression, modification de type ou nouvelle valeur obligatoire nécessite une version majeure et une coordination entre les deux branches.

## 3. Conventions

| Élément | Convention |
| --- | --- |
| Dossier | identifiant métier non vide, par exemple `CLM-SYN-001` |
| Preuve | `ev-` suivi de lettres minuscules, chiffres ou tirets |
| Relation | `rel-` suivi de lettres minuscules, chiffres ou tirets |
| Revue | `rev-` suivi de lettres minuscules, chiffres ou tirets |
| Dates | ISO 8601 ; UTC pour les événements techniques |
| Montants | nombre décimal et suffixe de devise dans le nom, par exemple `amount_eur` |
| Confiance et risque | nombre entre 0 et 1 ; un risque heuristique n’est pas une probabilité calibrée |
| JSON | noms en `snake_case`, UTF-8 |

## 4. Modèles communs

Les définitions exécutables se trouvent dans `backend/evidence/models.py`.

### Evidence

Champs obligatoires : `evidence_id`, `source_type`, `claim`, `confidence`. `source_ref` est requis par DeepVision pour qu’une preuve puisse être citée, même si le schéma officiel le rend facultatif. `attributes` ne contient que des valeurs JSON.

`source_type` appartient à `form`, `image`, `pdf`, `audio`, `contract`.

### EvidenceStore

Le document contient exactement les blocs métier officiels : `claim_id`, `domain`, `evidences`, `fraud`, `consistency`. Le domaine officiel actuel est `auto`. Les `evidence_id` sont uniques.

Les relations du graphe, événements, métriques et revues sont stockés séparément pour ne pas étendre silencieusement le schéma officiel.

### Relations Evidence Graph

`EvidenceRelation` expose `relation_id`, `source_id`, `target_id`, `relation_type`, `confidence`, `explanation` et `attributes`. Les types initiaux sont : `supports`, `contradicts`, `derived_from`, `applies_to`, `raises_risk`, `referenced_by`.

Le frontend peut mapper `source_id` et `target_id` vers des nœuds React Flow. Une contradiction confirmée utilise `contradicts`; une information manquante reste un état ou une issue, pas une contradiction inventée.

## 5. Signatures Python des agents

Les protocoles exécutables sont dans `backend/orchestration/contracts.py`.

```python
class SpecialistAgent(Protocol):
    name: str
    async def analyze(self, agent_input: AgentInput) -> AgentResult: ...

class EvidenceEnricher(Protocol):
    name: str
    async def enrich(self, evidence_store: EvidenceStore) -> AgentResult: ...

class BlindArbiter(Protocol):
    async def decide(self, arbiter_input: ArbiterInput) -> DecisionResult: ...
```

Les agents Formulaire, Vision, Document et Audio implémentent `SpecialistAgent`. Le RAG contractuel, la fraude et la cohérence consomment un `EvidenceStore` validé. L’arbitre consomme uniquement `ArbiterInput`.

## 6. Résultat et erreurs d’agent

`AgentResult` contient :

- `agent_name`, `claim_id`, `status` ;
- `evidences` et `relations` additives ;
- `errors` structurées ;
- `metrics` avec latence, nombre de tentatives, modèle éventuel, tokens et coût estimé.

États de résultat : `success`, `partial`, `failure`, `skipped`.

Codes d’erreur communs : `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid`, `needs_human_review`, `timeout`, `provider_unavailable`, `internal_error`.

Un résultat `failure` contient au moins une erreur. Une erreur ne disparaît pas lors de la fusion : elle devient un événement observable.

## 7. Décision et Citation Firewall

`DecisionResult` contient : `claim_id`, `decision`, `route`, `fraud_score`, `fraud_signals`, `eligible_amount_eur`, `citations`, `confidence`, `needs_human_review`, `explanation`.

Décisions : `covered`, `not_covered`, `undetermined`. Routes : `automatic`, `human_review`, `fraud_review`.

Le bloc officiel AXA `EvidenceStore.fraud.score` reste numérique afin de préserver strictement son schéma JSON. Il représente le résultat brut du moteur et ne suffit jamais à qualifier le risque. Lorsque les preuves sont insuffisantes, notamment pour `CLM-SYN-002`, la sortie décisionnelle expose `fraud_score: null` et `GET /claims/{claim_id}/fraud-assessment` expose `risk_level: "unknown"`, `score: null` et un motif explicite. Le score brut interne `0.10` ne doit donc jamais être présenté comme une évaluation fiable de ce dossier.

Le validateur applique progressivement :

1. **Existence** : chaque preuve existe ; une clause `C-xx` est acceptée seulement si une preuve contractuelle la référence.
2. **Provenance** : chaque preuve décisionnelle possède un `source_ref`.
3. **Pertinence** : un contrôle déterministe ou sémantique confirme que la citation soutient l’affirmation. Tant que ce niveau n’est pas exécuté, `relevance_valid` vaut `null`, jamais `true` par défaut.

Une citation invalide produit `citation_invalid`. Après une nouvelle tentative limitée, le dossier passe en `needs_human_review`.

## 8. Contrat HTTP FastAPI

La source exécutable est `backend/api/main.py`. Le schéma statique est exporté dans `docs/openapi.json` par `scripts/export_openapi.py`.

| Méthode | Route | Finalité |
| --- | --- | --- |
| GET | `/api/v1/health` | disponibilité réelle de l’API |
| POST | `/api/v1/claims` | créer un dossier |
| POST | `/api/v1/claims/{claim_id}/attachments` | importer une pièce binaire avec en-tête `x-filename` |
| POST | `/api/v1/claims/{claim_id}/process` | lancer le graphe déterministe |
| GET | `/api/v1/claims/{claim_id}/status` | état courant |
| GET | `/api/v1/claims/{claim_id}/evidence` | EvidenceStore validé |
| GET | `/api/v1/claims/{claim_id}/events` | événements et métriques des agents |
| GET | `/api/v1/claims/{claim_id}/relations` | relations Evidence Graph |
| GET | `/api/v1/claims/{claim_id}/decision` | décision validée |
| GET | `/api/v1/claims/{claim_id}/fraud-assessment` | niveau, score nullable, signaux et motif d’incertitude |
| GET | `/api/v1/reviews` | file de revue humaine |
| POST | `/api/v1/reviews/{claim_id}/decision` | décision ou modification humaine motivée |
| POST | `/api/v1/reviews/{claim_id}/request-documents` | demande de pièces complémentaires |

Dans le Sprint 3, toutes les routes publiées sont opérationnelles avec MongoDB pour le flux synthétique. Aucune route ne renvoie volontairement HTTP 501. Les routes spécialisées pour fraude, clauses, lettre, historique, artefacts et métriques sont des extensions additives du contrat 1.1.0.

## 9. Revue humaine

Une revue conserve l’identité technique du relecteur, l’action, le motif, la décision avant intervention, la décision après intervention et les pièces demandées. Une modification sans motif est refusée. Les actions initiales sont `request_documents`, `confirm`, `override`.

Le portail doit afficher : EvidenceStore, relations, contradictions, signaux de risque, motifs de routage, événements et décisions avant/après. Il ne doit jamais présenter un score élevé comme une preuve de fraude.

## 10. Séquence d’intégration avec Ibtissam

1. Importer les modèles communs ou reproduire exactement leurs schémas TypeScript depuis `docs/openapi.json`.
2. Faire retourner `AgentResult` aux quatre agents multimodaux.
3. Garantir des `source_ref` stables et des identifiants de preuve uniques.
4. Consommer les relations via `/relations` pour le graphe.
5. Traiter HTTP 501 comme « backend pas encore implémenté », pas comme un dossier vide.
6. Exécuter les tests de contrat avant toute fusion dans `BRANCH_DeepVision`.

## 11. AgentInput et pièces jointes

Import commun : `from backend.evidence.models import AgentInput, AttachmentRef, SourceDescriptor`.

`AgentInput` contient `claim_id: str`, `domain: str`, `form_data: dict[str, JsonValue]`, `attachments: list[AttachmentRef]` et `run_id: str | None`. `run_id` suit `run-[a-z0-9-]+`. Les agents ne modifient jamais l’objet reçu.

`AttachmentRef` contient : `attachment_id`, `media_type`, `path`, `filename`, `content_type`, `size_bytes`, `sha256`, `source_ref_base`. Seuls `attachment_id`, `media_type` et `path` sont requis pour compatibilité avec les agents déjà commencés. Avant production d’une preuve citable, `sha256` et `source_ref_base` deviennent obligatoires. `path` est interne au backend et ne doit jamais être affiché ni transmis à l’arbitre.

La référence d’une preuve suit exactement `<source_ref_base>#<locator>`. Exemples : `claims.json#/incident/date`, `repair-estimate.txt#Montant total TTC`, `auto-policy-synthetic.md#C-01`. Le locator identifie un champ JSON Pointer, une zone documentaire, un timestamp audio, une région d’image ou une clause.

Signatures stables :

```python
from backend.evidence.models import AgentInput, AgentResult, ArbiterInput, DecisionResult, EvidenceStore
from backend.orchestration.contracts import BlindArbiter, EvidenceEnricher, SpecialistAgent

async def analyze(agent_input: AgentInput) -> AgentResult: ...
async def enrich(evidence_store: EvidenceStore) -> AgentResult: ...
async def decide(arbiter_input: ArbiterInput) -> DecisionResult: ...
```

## 12. Dictionnaire d’attributs métier normalisés

Règles générales : dates ISO `YYYY-MM-DD`, montants numériques en EUR, dimensions en pixels, coordonnées de boîtes normalisées entre 0 et 1. Une valeur inconnue est omise ou vaut `null`; ne jamais utiliser `0`, chaîne vide ou `false` comme substitut. `severity="unknown"` est autorisé lorsqu’une image a été analysée mais ne permet pas une estimation.

### Formulaire

| Attribut | Type | Requis | Valeurs / unité |
| --- | --- | --- | --- |
| `incident_date` | string date | oui pour une preuve de date | ISO 8601 |
| `incident_type` | string | oui pour orientation | `collision`, `mechanical_failure`, `theft`, `glass`, `other`, `unknown` |
| `amount_eur` | number >= 0 | oui pour une preuve de montant | EUR |
| `incident_description` | string | facultatif | texte non fiable |
| `policy_id` | string | facultatif | identifiant de police |
| `reported_by` | string | facultatif | `policyholder`, `third_party`, `agent`, `unknown` |

### Document

| Attribut | Type | Requis | Valeurs / unité |
| --- | --- | --- | --- |
| `document_type` | string | oui | `repair_estimate`, `police_report`, `invoice`, `other`, `unknown` |
| `amount_eur` | number >= 0 | si montant extrait | EUR |
| `estimate_date` | string date | si date extraite | ISO 8601 |
| `document_reference` | string | facultatif | référence imprimée |
| `currency` | string | avec un montant | `EUR` dans le jeu officiel |
| `extraction_quality` | number 0..1 | facultatif | score technique, pas confiance métier |

### Vision

| Attribut | Type | Requis | Valeurs / unité |
| --- | --- | --- | --- |
| `zone` | string | oui pour une preuve de dommage | `front_bumper`, `rear_bumper`, `left_front_door`, `left_rear_door`, `right_front_door`, `right_rear_door`, `hood`, `roof`, `trunk`, `windshield`, `other`, `unknown` |
| `severity` | string | oui | `none`, `minor`, `moderate`, `severe`, `unknown` |
| `damage_type` | string | facultatif | `scratch`, `dent`, `crack`, `broken`, `deformation`, `other`, `unknown` |
| `bbox_normalized` | array[4] number | facultatif | `[x_min,y_min,x_max,y_max]`, chaque valeur 0..1 |
| `image_width_px`, `image_height_px` | integer > 0 | facultatif | pixels |

Les libellés officiels français comme « portière avant gauche » sont normalisés en `left_front_door`; le texte original peut être conservé dans `zone_raw`.

### Audio

| Attribut | Type | Requis | Valeurs / unité |
| --- | --- | --- | --- |
| `transcript` | string | oui si transcription réussie | texte non fiable |
| `language_code` | string | facultatif | code BCP 47, ex. `fr`, `ar`, `ary` |
| `incident_date` | string date | si explicitement déclarée | ISO 8601 |
| `amount_eur` | number >= 0 | si explicitement déclaré | EUR |
| `speaker_count` | integer >= 1 | facultatif | nombre estimé |
| `transcription_confidence` | number 0..1 | facultatif | confiance technique |
| `start_ms`, `end_ms` | integer >= 0 | facultatif | millisecondes |

### Contract RAG

| Attribut | Type | Requis | Valeurs / unité |
| --- | --- | --- | --- |
| `clause_id` | string | oui | pattern `C-\d{2}` |
| `clause_title` | string | oui | titre exact |
| `clause_text` | string | oui | texte retrouvé, non généré |
| `retrieval_method` | string | oui | `bm25`, `semantic`, `hybrid` |
| `retrieval_score` | number | facultatif | score propre au moteur, non comparable entre moteurs |
| `coverage_key` | string | facultatif | ex. `collision_damage` |
| `is_exclusion` | boolean | facultatif | vrai uniquement si la clause formule une exclusion |
| `policy_id` | string | facultatif | police évaluée |

Chaque preuve doit contenir `attributes.source_id`. Si le registre porte un hash, elle contient aussi `attributes.source_sha256`.

## 13. AgentEvent et suivi d’exécution

`AgentEvent` est distinct de `AgentResult`. Champs : `event_id`, `run_id`, `claim_id`, `agent_name`, `event_type`, `timestamp`, `attempt`, `latency_ms`, `error_code`, `evidence_ids`. Types d’événements : `pending`, `started`, `retrying`, `completed`, `failed`, `skipped`. Un événement `failed` exige `error_code`; `retrying` peut en porter un. `/events` expose des `AgentEvent`; `/results` expose les résultats agrégés.

## 14. Citation Firewall et affirmations

La provenance vérifie maintenant l’identité de la source dans un registre, la concordance du `source_type`, le `source_ref_base`, le locator autorisé et le SHA-256 lorsqu’il est disponible. Une chaîne non vide ne suffit plus. Chaque clause citée doit être adossée à une preuve contractuelle dont la provenance est elle-même valide.

`DecisionAssertion` relie une affirmation atomique à `evidence_ids` et `clause_ids`. `DecisionResult.assertions` est additif et facultatif pour compatibilité. Les nouvelles décisions doivent le remplir.

## 15. API frontend, états et sécurité

Routes additives : `GET /claims`, `GET /claims/{claim_id}`, `GET /attachments/allowed`, `GET /claims/{claim_id}/artifacts`, `GET /claims/{claim_id}/results`, `/fraud-signals`, `/fraud-assessment`, `/clauses`, `/letter`, `/history`, `GET /evaluation/metrics`, `GET /reviews/pending`, `GET /reviews/history`. `/reviews` reste un alias déprécié de la file d’attente.

États : `created -> processing -> completed`; branches terminales ou d’attente : `failed`, `needs_human_review`, `fraud_review`, `cancelled`. Une reprise crée un nouveau `run_id` et ne supprime pas l’historique précédent.

Uploads acceptés : JPEG/PNG 10 MiB, PDF/TXT 15 MiB, WAV/MP3/M4A 24 MiB. Le backend vérifie taille réelle, extension, type MIME et signature magique, calcule SHA-256, remplace le nom côté stockage, résout le chemin dans une racine dédiée et interdit archives, exécutables, SVG actifs et traversées de chemin. Le contenu n’est jamais interprété comme instruction système.

Erreurs HTTP : `400` requête malformée, `404` dossier absent, `409` conflit ou doublon, `413` taille dépassée, `415` type interdit, `422` schéma invalide, `429` limite atteinte, `500` erreur interne tracée, `503` fournisseur indisponible. Aucun message ne révèle chemin local, secret ou contenu sensible.

## 16. Persistance MongoDB

Ce changement ne modifie aucun schéma HTTP 1.1.0. La persistance est interne et repose sur `AsyncMongoClient`. Les identifiants publics restent `claim_id`, `run_id`, `event_id`, `review_id`, etc. `_id` n’est jamais requis ni exposé.

Collections : `claims`, `attachments`, `evidence_stores`, `agent_runs`, `agent_events`, `agent_results`, `evidence_relations`, `fraud_assessments`, `decisions`, `reviews`, `letters`, `audit_logs`, `evaluation_metrics`. Les décisions, évaluations de fraude et lettres sont versionnées ; les événements et audits sont append-only. `MONGODB_URI` accepte local ou Atlas et `MONGODB_DB` sélectionne la base.

L’arbitre reçoit toujours un `ArbiterInput` construit par le service métier. Aucun repository de pièces jointes, chemin de stockage ou client MongoDB n’est injecté dans l’arbitre.

## 17. OpenAI et fallback

OpenAI est une extension interne additive : aucun schéma public 1.1.0 n’est remplacé. `OpenAIProvider` utilise `https://api.openai.com/v1`, Structured Outputs Pydantic, un timeout de 30 secondes, au plus deux retries, un budget par appel et le suivi des tokens/coûts. `ContractReasoner` utilise les embeddings pour le RAG hybride lorsqu’un fournisseur est injecté et BM25 comme fallback déterministe. Une indisponibilité ne produit jamais une décision plausible par défaut.

Les données de dossier sont encapsulées comme non fiables avant tout appel LLM. Les règles contractuelles, le Blind Arbiter et le Citation Firewall restent déterministes. Les routes de revue humaine exigent `x-review-token` et `x-reviewer-id`; `reviewer_id` doit correspondre au principal authentifié.
