# Suivi technique — Équipe CORLEONE DUO (VeriClaim)

Ce document suit l'avancement réel de l'implémentation sur la branche `BRANCH_CORLEONE-DUO`. Les documents de cadrage initiaux et fichiers organisateurs restent intacts.

## 1. Fonctionnalités implémentées

### Milestone 1 — Schémas et ingestion déterministe
- Durcissement de `EvidenceStore` (`src/vericlaim/schemas/evidence.py`) conforme à `contracts/evidence-store.schema.json` : rejet des champs inconnus (`extra="forbid"`), chaînes non vides, rejet des booléens/NaN/Inf pour les scores, unicité des identifiants `ev-*`.
- Modèles normalisés (`src/vericlaim/schemas/claim.py`) unifiant `data/sample-claim/claim.json` et `data/synthetic-dataset/claims.json` + `policies.json`.
- Chargeurs sécurisés (`src/vericlaim/ingestion/loader.py`), parseur de devis texte (`src/vericlaim/ingestion/estimate_parser.py`) et constructeur d'`EvidenceStore` (`src/vericlaim/ingestion/evidence_builder.py`) avec erreurs explicites (`invalid_input`, `extraction_failed`).
- Modalité image déterministe sur SVG (`src/vericlaim/vision/svg_analyzer.py`) avec détection de zone, présence/gravité de dommage et gestion des cas ambigus (`low_quality` / `ambiguous`).

### Décision d'architecture 001 (`docs/decisions/001-dataset-anomalies-and-schema-normalization.md`)
- Documentation de l'anomalie du devis `repair-estimate.txt` partagé entre `CLM-SYN-003` et `CLM-SYN-004` et des rôles distincts des clauses `C-01` à `C-05`.
- Séparation stricte de trois responsabilités : pertinence des preuves, évaluation de la couverture et évaluation du risque de fraude.

### Milestone 2 & 2.1 — Pertinence, cohérence et `EvidenceAnalysisAgent` stabilisé
- Modèles d'analyse (`src/vericlaim/schemas/analysis.py`) : `EvidenceRelevance` (`relevant` | `not_applicable` | `uncertain`), `ConsistencyFinding`, `AgentExecutionMetrics`, `ConsistencyAnalysisResult`.
- Baseline déterministe (`src/vericlaim/analysis/relevance.py` et `consistency.py`) :
  - Conservation intégrale des preuves et de leur provenance dans `EvidenceStore` (`relevance_status` et `relevance_reason` ajoutés dans `attributes`, sans modifier `ConsistencyStatus` officiel).
  - Enrichissement des expressions françaises (ex. « côté conducteur » mappé vers gauche/latéral, « dégâts », « porte ») et correction du contrôle de conflit de zones lorsque des termes latéraux sont partagés entre deux côtés opposés (`left` vs `right`).
- Registre fermé d'outils déterministes en lecture seule (`src/vericlaim/analysis/tools.py`) : `analyze_text_lexically`, `get_svg_analysis`, `compare_dates`, `compare_amounts`, `compare_damage_locations`, `validate_evidence_references`, avec schémas concis et mise en cache des appels redondants.
- Interface LLM agnostique (`src/vericlaim/analysis/llm.py`) : `LLMBackend`, `DeterministicToolUsingBackend` (hors ligne) et `OpenAICompatibleLLMBackend` (chargeur `.env` stdlib, en-tête `User-Agent`, reprise bornée sur `HTTP 429` avec respect du délai fournisseur, télémétrie tokens/429, masquage `[REDACTED]` des clés/tokens/identifiants privés).
- Couche de validation stricte (`src/vericlaim/analysis/validator.py`) : validation JSON (tolérant un encadrement Markdown ```` ```json ... ``` ````) + Pydantic (`extra="forbid"`), contrôle d'existence de chaque `evidence_id` (`citation_invalid`), rejet des champs interdits (fraude/couverture/décision), rejet des contradictions fondées sur `uncertain`/`not_applicable` et des ambiguïtés citant une preuve `not_applicable`, journalisation.
- Agent orchestrateur (`src/vericlaim/analysis/agent.py`) : sérialisation compacte sans duplication, prompt structuré, boucle d'outils bornée, reprises de validation optionnelles et collecte de `AgentExecutionMetrics`.

### Milestone 2.2 — Optimisation des performances de l'`EvidenceAnalysisAgent`
- **Réduction des appels LLM et mode précalculé** (`src/vericlaim/analysis/agent.py`, `src/vericlaim/analysis/llm.py`, `src/vericlaim/analysis/live_check.py`) :
  - Ajout de `precompute_independent_tools: bool = False` (et drapeau CLI `--precompute`) pour exécuter en un lot parallèle les outils indépendants applicables avant l'appel LLM, ramenant l'exécution à **1 seul appel LLM** sans envoi de schémas d'outils (`tools=[]`).
  - Suppression dynamique des schémas d'outils (`active_tools = []`) dès le tour suivant lorsque tous les outils de comparaison/analyse applicables ont déjà été exécutés, et sélection ciblée des schémas via `applicable_tool_schemas()` selon les modalités présentes (ex. omission de `compare_dates`/`compare_amounts` sur `CLM-SYN-002` sans devis PDF).
- **Optimisation du contexte** (`src/vericlaim/analysis/agent.py`, `src/vericlaim/analysis/tools.py`) :
  - Suppression des champs dupliqués à la racine (`incident_type`, `description`) lorsque les preuves `form` les portent déjà, filtrage des attributs techniques non sémantiques (`_CONTEXT_NOISE_ATTRS` : formats, indices bruts, dates de police/franchise déjà évaluées ailleurs), tout en conservant intégralement chaque `evidence_id`, `source_ref` et les preuves `uncertain`/`not_applicable`.
  - En mode `--precompute`, filtrage préliminaire des outils pré-exécutés selon la pertinence (`classify_evidence_relevance`) : les outils `compare_dates` / `compare_amounts` ne sont plus précalculés sur un devis non pertinent face à une panne mécanique, tout en conservant toutes les preuves dans l'`EvidenceStore` et le contexte.
  - Enrichissement de `compare_damage_locations` (retour `status="ambiguous"` avec `inconclusive_visual_images` lorsqu'une image porte `damage_detected=False` sans devis ni autre dommage visuel) et durcissement de `validator.py` (rejet de `declared_vs_visual_damage="inconsistent"` si toutes les images citées ont `damage_detected=False`).
  - Prompt système compacté de **2 934 → 2 554 caractères (-12,9 %)** (tout en conservant les règles explicites sur `damage_detected=false` → `ambiguous`, la liste des outils en règle 1 et l'exclusion des résultats précalculés `not_applicable` en règle 4) et schémas d'outils simplifiés (sans unions `["type", "null"]`).
- **Exécution parallèle et cache durci** (`src/vericlaim/analysis/tools.py`, `src/vericlaim/schemas/analysis.py`) :
  - `EvidenceToolRegistry.execute_batch(..., max_workers=4)` exécute en parallèle via `ThreadPoolExecutor` les outils indépendants (`analyze_text_lexically`, `get_svg_analysis`, `compare_dates`, `compare_amounts`, `compare_damage_locations`), puis séquentiellement `validate_evidence_references`, avec restitution déterministe, gestion individuelle des erreurs sur les outils autorisés et rejet immédiat (`AgentToolError`) de tout outil non autorisé.
  - Cache par instance (isolé par sinistre) protégé par `threading.Lock`, normalisation des arguments (`None` ignorés, chaînes trimmées) et `copy.deepcopy` anti-mutation.
  - Métriques enrichies dans `AgentExecutionMetrics` : `tool_calls_total`, `parallel_tool_calls`, `cache_hits`, `tool_execution_ms`, `context_chars`.

### Restructuration multi-agent & multimodale parallèle (Yassir & Salim)
- **Contrats partagés gelés** :
  - `src/vericlaim/schemas/agent_contracts.py` (`AgentExecutionContext`, `GeneratorInput`, `GeneratorOutput`, `ReflectionInput`, `ReflectionOutput`, `ReflectionCritique`, `FinalAnalysisResult`).
  - `src/vericlaim/schemas/multimodal_contracts.py` (`BoundingBox`, `ImageAnalysisOutput`, `PDFPageReference`, `PDFTable`, `PDFExtractedField`, `PDFAnalysisOutput`).
- **Frontière d'intégration partagée** : `src/vericlaim/adapters/evidence_adapter.py` (`EvidenceAdapter` convertissant `ImageAnalysisOutput` et `PDFAnalysisOutput` en `Evidence` validées sans mutation ni fabrication sur échec/unsupported/scanned).
- **Périmètre Yassir (Core AI & Décision)** : `src/vericlaim/agents/generator/`, `src/vericlaim/agents/reflection/`, `src/vericlaim/orchestration/orchestrator.py` (`AgentOrchestrator` avec `run`, `run_from_claim` et `run_multimodal_from_claim`), `src/vericlaim/validation/evidence_validator.py`.
- **Périmètre Salim (IA multimodale)** : `src/vericlaim/agents/image_analysis/` (`ImageAnalysisAgent`, `ImageAnalysisBackend`, `SVGFixtureImageBackend`), `src/vericlaim/agents/pdf_analysis/` (`PDFAnalysisAgent`, `PDFAnalysisBackend`, `OCRBackend`, `DeterministicDocumentBackend`).
- **Documentation équipe** : `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT_OWNERSHIP.md`, `docs/AGENT_CONTRACTS.md`, `docs/MULTIMODAL_PIPELINE.md`.

## 2. Analyse et traitement de `CLM-SYN-004`

- **Différence de comportement observée initialement** : sur `CLM-SYN-004` (panne moteur déclarée + devis de carrosserie joint), la baseline déterministe classait le devis `not_applicable`, passait les contrôles croisés en `skipped` et retournait `consistent`, tandis que l'agent Groq retournait `ambiguous` (en 28,6 s) ou voyait sa première réponse rejetée lorsque le LLM appelait `compare_dates` sur ce devis hors sujet.
- **Cause identifiée** : les outils `compare_*` ne jugent pas la pertinence d'une pièce ; l'ancien prompt incitait le modèle à appeler `compare_dates` avant de filtrer les preuves `not_applicable`, puis à traiter l'absence de devis *mécanique* pertinent comme une insuffisance (`evidence_sufficiency -> ambiguous`).
- **Traitement retenu (sans codage en dur sur l'identifiant)** :
  1. Distinction explicite dans le prompt et le validateur : `inconsistent` = contradiction entre preuves `relevant` ; `ambiguous` = insuffisance réelle empêchant de conclure sur les contrôles applicables (`CLM-SYN-002`) ; `not_applicable` = preuve conservée mais exclue des comparaisons (`skipped`), ne devant créer ni contradiction ni ambiguïté artificielle ; `consistent` = aucune contradiction sur les comparaisons applicables et informations suffisantes.
  2. Le validateur rejette désormais explicitement tout finding `ambiguous` qui citerait une preuve `not_applicable` dans `evidence_ids`.
- **Constat honnête après stabilisation sur Groq (`openai/gpt-oss-120b`)** :
  - L'agent classe désormais les 4 preuves du devis carrosserie (`reference`, `zone`, `amount`, `date`) en `not_applicable`, passe les 3 contrôles croisés en `skipped` avec 0 contradiction, en 1 appel LLM et ~4,4–4,6 s (0 erreur 429).
  - Sur `evidence_sufficiency`, la variabilité stochastique du modèle produit selon les exécutions soit `consistent` (aligné avec la baseline, 4 593 ms), soit `ambiguous` (4 385 ms, le modèle notant l'absence de devis *mécanique*). L'issue finale de couverture (`C-02` → `not_covered` / `automatic`, risque faible) restera déterminée dans le Milestone 3 à partir des faits pertinents, sans être faussée par ce cas limite.

## 3. Tests automatisés hors ligne (sans clé API ni Internet)

Commande exécutée : `uv run pytest -q`

- Couverture : `tests/test_evidence.py`, `tests/test_ingestion.py`, `tests/test_vision.py`, `tests/test_analysis.py`, `tests/test_evidence_analysis_agent.py`, `tests/test_semantic_evaluation.py`, `tests/test_performance_optimization.py`, `tests/test_image_analysis_agent.py`, `tests/test_pdf_analysis_agent.py`, `tests/test_evidence_adapter.py`, `tests/test_generator_agent.py`, `tests/test_reflection_agent.py`, `tests/test_orchestrator_e2e.py`.
- Comprend les schémas `EvidenceStore`, l'ingestion des deux formats officiels et cas d'erreur, l'analyse SVG et le pipeline multimodal (`ImageAnalysisAgent` / `PDFAnalysisAgent` / `EvidenceAdapter`), l'analyse de pertinence/cohérence indépendante des identifiants, les reformulations sémantiques, les informations ambiguës, les contradictions, la séparation des responsabilités, les 6 outils Python avec cache normalisé/isolé et exécution parallèle, le pipeline multi-agent `Generator -> Reflection -> EvidenceValidator`, la sanitisation des secrets et la collecte des métriques.
- **Résultat actuel de la suite automatisée : 296 tests passés, 0 échec** en `3,28 s` (exécuté hors ligne via `uv run pytest -q`).

### Mesures comparatives Avant / Après (Milestone 2.2 — hors ligne sur les 4 cas officiels)

| Scénario | Contexte JSON (car.) Avant → Après | Prompt système + contexte + schémas tour 1 (car.) Avant → Après | Mode standard (`precompute=False`) | Mode précalculé (`precompute=True`) |
|---|---|---|---|---|
| `CLM-SYN-001` | 1 989 → **1 635** (-17,8 %) | 6 637 → **5 957** (-10,2 %) | 2 appels LLM, 6 outils (**5 en parallèle**), 3,34 ms | **1 appel LLM**, 5 outils (**5 en parallèle**), 0 schéma, **1,67 ms** |
| `CLM-SYN-002` | 1 259 → **1 029** (-18,3 %) | 5 907 → **4 663** (-21,1 %, 4 schémas) | 2 appels LLM, 6 outils (**5 en parallèle**), 1,61 ms | **1 appel LLM**, 3 outils (**3 en parallèle**), 0 schéma, **1,19 ms** |
| `CLM-SYN-003` | 2 032 → **1 648** (-18,9 %) | 6 680 → **5 970** (-10,6 %) | 2 appels LLM, 6 outils (**5 en parallèle**), 2,03 ms | **1 appel LLM**, 5 outils (**5 en parallèle**), 0 schéma, **1,72 ms** |
| `CLM-SYN-004` | 1 715 → **1 424** (-17,0 %) | 6 363 → **5 521** (-13,2 %, 5 schémas) | 2 appels LLM, 5 outils (**4 en parallèle**), 1,70 ms | **1 appel LLM**, 4 outils (**4 en parallèle**), 0 schéma, **1,42 ms** |

*(Taille finale du prompt système : 2 554 caractères vs 2 934 avant Milestone 2.2, soit -12,9 %. Le gain en production sur Groq vient surtout de la réduction à 1 seul appel LLM et 0 schéma en `--precompute`.)*

## 4. Tests d'intégration réels sur Groq (`openai/gpt-oss-120b`)

Ces tests sont séparés de la suite `pytest` et s'exécutent uniquement lorsqu'un fichier `.env` local est configuré (`uv run python -m vericlaim.analysis.live_check`).

### Configuration requise (aucun secret dans le dépôt)
Créer un fichier `.env` local (ignoré par `.gitignore`) contenant les trois variables :
- `LLM_API_KEY` : clé API du fournisseur compatible OpenAI
- `LLM_BASE_URL` : `https://api.groq.com/openai/v1`
- `LLM_MODEL` : `openai/gpt-oss-120b`

### Comparaison en direct Groq : Milestone 2.1 vs Milestone 2.2 (standard et `--precompute` après corrections)

*(Pass standard enregistré avant les trois corrections finales dans `results/milestone-2.2-live-standard.json` ; pass `--precompute` relancé et enregistré après les trois corrections dans `results/milestone-2.2-live-precompute.json`.)*

| Scénario | Milestone 2.1 | Milestone 2.2 Standard *(avant correctifs finaux)* | Milestone 2.2 `--precompute` *(après correctifs finaux)* |
|---|---|---|---|
| `CLM-SYN-001` | `consistent` (`ok=True`), 4 appels, 6 558 / 2 395 tok., 7 152 ms | `ambiguous` (`ok=False`, `compare_damage_locations` non appelé), **3 appels**, **4 292** / 2 609 tok., 27 964 ms (2 × 429) | **`consistent` (`ok=True`)**, **1 appel**, **1 452** / 1 572 tok., **5 140 ms** (**0 × 429**, 5 outils parallèles) |
| `CLM-SYN-002` | `ambiguous` (`ok=True`), 2 appels, 2 821 / 1 776 tok., 6 284 ms | `inconsistent` (`ok=False`, image `damage_detected=false`), **1 appel**, **1 057** / 1 731 tok., 21 231 ms (1 × 429) | **`ambiguous` (`ok=True`)**, **1 appel**, **1 185** / 1 376 tok., **3 375 ms** (**0 × 429**, 3 outils parallèles) |
| `CLM-SYN-003` | `inconsistent` (`ok=True`), 3 appels, 5 025 / 2 450 tok., 7 863 ms | **`inconsistent` (`ok=True`)**, **3 appels**, **4 293** / 2 895 tok., 55 134 ms (3 × 429) | **`inconsistent` (`ok=True`)**, **1 appel**, **1 446** / 1 764 tok., **4 124 ms** (**0 × 429**, 5 outils parallèles) |
| `CLM-SYN-004` | `consistent`/`ambiguous` (4/4 devis `not_applicable`), 1 appel, 1 455–1 481 tok., 4 385–4 593 ms | **`consistent` (`ok=True`)**, **1 appel**, **1 226** / 1 875 tok., 15 589 ms (1 × 429) | `ambiguous` (4/4 devis `not_applicable`, 3 contrôles devis `skipped`, `evidence_sufficiency=consistent`, `declared_vs_visual_damage=ambiguous`), **1 appel**, **1 115** / 2 171 tok., 15 166 ms (1 × 429, `['analyze_text_lexically']`) |
| `REF-PORTE-GAUCHE` | `consistent` (`ok=True`), 4 appels, 56 638 ms (3 × 429) | — *(non relancé en mode standard)* | **`consistent` (`ok=True`)**, **1 appel**, **1 720** / 1 883 tok., **31 277 ms** (2 × 429, 5 outils parallèles) |
| `REF-COTE-CONDUCTEUR` | `consistent` (`ok=True`), 4 appels, 22 713–62 970 ms (4 × 429) | — *(non relancé en mode standard)* | **`consistent` (`ok=True`)**, **1 appel**, **1 729** / 1 797 tok., **25 794 ms** (2 × 429, 5 outils parallèles) |
| `REF-LATERAL-GAUCHE` | `consistent` (`ok=True`), 4 appels, 43 841–52 658 ms (4–5 × 429) | — *(non relancé en mode standard)* | **`consistent` (`ok=True`)**, **1 appel**, **1 729** / 1 928 tok., **30 827 ms** (2 × 429, 5 outils parallèles) |

## 5. Limitations identifiées

- **Résultats en direct `--precompute` (6/7 `ok=True`, 0 fausse contradiction)** :
  - Après les trois correctifs, `CLM-SYN-001`, `CLM-SYN-002`, `CLM-SYN-003` et les 3 reformulations `REF-*` réussissent en **1 appel LLM** chacun (1 185–1 729 tokens d'entrée).
  - Sur `CLM-SYN-004`, le modèle classe bien les 4 preuves du devis carrosserie en `not_applicable`, passe les 3 contrôles devis en `skipped` et marque `evidence_sufficiency="consistent"` (en 1 appel, 1 115 tokens, 1 seul outil `analyze_text_lexically`), mais émet un finding `declared_vs_visual_damage="ambiguous"` faute de photo sur la panne mécanique, ramenant le statut global à `ambiguous` au lieu de `consistent`.
  - Le mode standard n'a pas été relancé sur Groq après les correctifs finaux pour économiser le quota TPD.
- **Plafond gratuit Groq (8 000 TPM et 200 000 TPD sur `openai/gpt-oss-120b`)** : le modèle produit ~1 376 à 2 171 tokens de sortie par dossier en `--precompute`. Le mode `--precompute` réduit fortement les appels (`1` appel LLM au lieu de `3–4`) et les tokens d'entrée (`1 115–1 729` au lieu de `4 292–7 348`), supprimant les `429` sur les 3 premiers scénarios enchaînés, mais l'enchaînement des 7 scénarios déclenche encore 1 à 2 reprises `429` sur les suivants.
- **Variabilité résiduelle sur `CLM-SYN-004`** : même à `temperature=0.0`, le LLM oscille entre `consistent` et `ambiguous` pour `evidence_sufficiency` sur une panne mécanique sans devis mécanique, tout en classant correctement le devis carrosserie en `not_applicable`.
- **Modalité image** : l'analyseur SVG lit uniquement les métadonnées textuelles et les formes rouges ; les photos raster (`.jpg`/`.png`, ex. VehiDE) nécessiteront un adaptateur de vision dédié.
- **Couverture et fraude non encore implémentées** : `fraud.score = 0.0` reste une valeur neutre temporaire d'ingestion ; aucun RAG contractuel ni décision d'indemnisation n'est encore en place.

## 6. Prochain Milestone recommandé

**Milestone 3 — Récupération contractuelle (`C-01`–`C-05`), évaluation indépendante de la couverture, moteur de fraude explicable et arbitre aveugle :**
1. Parser et indexer les clauses de `data/synthetic-dataset/contracts/auto-policy-synthetic.md` avec leurs références exactes.
2. Implémenter l'évaluation indépendante du risque de fraude à partir des contradictions sur les seules preuves pertinentes (en distinguant `fraud_risk: "unknown"` pour les preuves insuffisantes de type `CLM-SYN-002`).
3. Implémenter l'arbitre aveugle (recevant uniquement l'`EvidenceStore` validé et les clauses contractuelles) avec rejet explicite `citation_invalid` en cas de citation `ev-*` ou `C-*` inventée, puis le banc d'évaluation avec cas perturbés.
