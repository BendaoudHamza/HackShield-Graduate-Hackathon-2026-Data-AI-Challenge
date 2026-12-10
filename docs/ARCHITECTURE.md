# VeriClaim — Architecture multi-agent et multimodale

> Document d'architecture appartenant à l'équipe (`docs/`). Le fichier racine `ARCHITECTURE.md` fourni par les organisateurs reste intact.

## 1. Vue d'ensemble et flux en 10 étapes

```mermaid
flowchart TD
    S1["1. Ingestion & normalisation (NormalizedClaim)"] --> S2["2. Classification des pièces jointes"]
    S2 --> S3A["3a. ImageAnalysisAgent (Salim) -> ImageAnalysisOutput"]
    S2 --> S3B["3b. PDFAnalysisAgent (Salim) -> PDFAnalysisOutput"]
    S3A --> S4["4. EvidenceAdapter (frontière partagée gelée)"]
    S3B --> S4
    S4 --> S5["5. EvidenceStore validé et immuable"]
    S5 --> S6["6. Outils Python déterministes (1 seule exécution)"]
    S6 --> S7["7. GeneratorAgent (Yassir) -> GeneratorOutput"]
    S6 --> S8["8. ReflectionAgent (Yassir) -> 1 passe critique"]
    S7 --> S8
    S8 --> S9["9. EvidenceValidator (Yassir)"]
    S5 --> S9
    S9 --> S10["10. FinalAnalysisResult -> Futur Arbitre & Décision (Yassir)"]
```

## 2. Séparation des composants et arborescence

- **`src/vericlaim/schemas/`** *(partagé gelé)* : contrats `EvidenceStore`, `NormalizedClaim`, `ConsistencyAnalysisResult`, `agent_contracts.py` et `multimodal_contracts.py`.
- **`src/vericlaim/adapters/evidence_adapter.py`** *(partagé gelé)* : `EvidenceAdapter` convertissant `ImageAnalysisOutput` et `PDFAnalysisOutput` en `Evidence` validées sans jamais modifier l'`EvidenceStore` en place.
- **`src/vericlaim/agents/image_analysis/`** *(Salim)* : `ImageAnalysisAgent`, `ImageAnalysisBackend`, `SVGFixtureImageBackend`.
- **`src/vericlaim/agents/pdf_analysis/`** *(Salim)* : `PDFAnalysisAgent`, `PDFAnalysisBackend`, `OCRBackend`, `DeterministicDocumentBackend`.
- **`src/vericlaim/agents/generator/`** *(Yassir)* : `GeneratorAgent`, `GENERATOR_SYSTEM_PROMPT`, `serialize_generator_context`.
- **`src/vericlaim/agents/reflection/`** *(Yassir)* : `ReflectionAgent`, `REFLECTION_SYSTEM_PROMPT`, `serialize_reflection_context`.
- **`src/vericlaim/orchestration/orchestrator.py`** *(Yassir)* : `AgentOrchestrator` (`run`, `run_from_claim`, `run_multimodal_from_claim`).
- **`src/vericlaim/validation/evidence_validator.py`** *(Yassir)* : `EvidenceValidator`.
- **`src/vericlaim/analysis/`** *(socle partagé)* : `tools.py`, `relevance.py`, `consistency.py`, `llm.py`, `validator.py`, `live_check.py`.

## 3. Invariants et règles métier préservées

1. **Aucune dépendance circulaire** : `agents/image_analysis` et `agents/pdf_analysis` n'importent aucun module de `generator`, `reflection`, `orchestration` ou `validation`.
2. **Arbitre aveugle** : les composants aval (validation et futur arbitre couverture/fraude) ne consomment que l'`EvidenceStore` et les résultats structurés validés, jamais les fichiers bruts.
3. **Intégrité des citations** : toute citation `ev-*` est vérifiée par `EvidenceValidator` contre `EvidenceStore`.
4. **Indépendance des dimensions** :
   - Une image avec `damage_detected=false` sans conflit de zone n'est jamais transformée en contradiction (`ambiguous`, jamais `inconsistent`).
   - Une pièce jointe non pertinente reste conservée dans `EvidenceStore` et marquée `not_applicable` sur les comparaisons concernées.
   - Une pièce manquante, illisible ou non supportée génère un statut `ambiguous` / `human_review`, jamais une accusation de fraude.
   - Les contradictions (`C-04`) restent des signaux pour revue et non une preuve de fraude.
5. **Compatibilité `--precompute`** : `AgentOrchestrator(..., precompute_independent_tools=True)` exécute en parallèle les outils indépendants applicables une seule fois après filtrage préliminaire de pertinence.

## 4. Commandes de tests

- Tests isolés Image (Salim) : `uv run pytest tests/test_image_analysis_agent.py -q`
- Tests isolés PDF/OCR (Salim) : `uv run pytest tests/test_pdf_analysis_agent.py -q`
- Tests frontière `EvidenceAdapter` (partagé) : `uv run pytest tests/test_evidence_adapter.py -q`
- Tests raisonnement Yassir (`Generator`, `Reflection`, E2E) : `uv run pytest tests/test_generator_agent.py tests/test_reflection_agent.py tests/test_orchestrator_e2e.py -q`
- Suite complète hors ligne : `uv run pytest -q`

