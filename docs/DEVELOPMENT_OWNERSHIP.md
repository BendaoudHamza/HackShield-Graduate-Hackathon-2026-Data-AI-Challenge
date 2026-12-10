# Matrice de propriété et collaboration Git (Équipe CORLEONE DUO)

Ce document fixe les frontières strictes entre **Yassir (Développeur A : Core AI, raisonnement et décision)** et **Salim (Développeur B : IA multimodale et intelligence documentaire)** afin d'éviter tout conflit Git lors du développement parallèle.

## 1. Propriété exclusive — Développeur A : Yassir

- `src/vericlaim/agents/generator/` (`__init__.py`, `agent.py`, `prompts.py`, `models.py`)
- `src/vericlaim/agents/reflection/` (`__init__.py`, `agent.py`, `prompts.py`, `models.py`)
- `src/vericlaim/orchestration/` (`__init__.py`, `orchestrator.py`)
- `src/vericlaim/validation/` (`__init__.py`, `evidence_validator.py`)
- Futur moteur de décision (récupération clauses `C-01`–`C-05`, couverture, score de fraude, arbitre aveugle)
- `tests/test_generator_agent.py`, `tests/test_reflection_agent.py`, `tests/test_orchestrator_e2e.py`

## 2. Propriété exclusive — Développeur B : Salim

- `src/vericlaim/agents/image_analysis/` (`__init__.py`, `agent.py`, `interfaces.py`, `models.py`, `svg_backend.py`, futurs adaptateurs CV/VehiDE)
- `src/vericlaim/agents/pdf_analysis/` (`__init__.py`, `agent.py`, `interfaces.py`, `models.py`, `document_backend.py`, futurs adaptateurs PDF/OCR)
- `tests/test_image_analysis_agent.py`, `tests/test_pdf_analysis_agent.py`
- Évaluation expérimentale des modèles multimodaux et mise à jour de `docs/MULTIMODAL_PIPELINE.md` (en coordination pour les docs)

## 3. Propriété partagée (gelée — modification uniquement après accord des deux développeurs)

- `src/vericlaim/schemas/` (`agent_contracts.py`, `multimodal_contracts.py`, `evidence.py`, `claim.py`, `analysis.py`, `__init__.py`)
- `src/vericlaim/adapters/` (`__init__.py`, `evidence_adapter.py`)
- `src/vericlaim/agents/__init__.py`
- `src/vericlaim/analysis/` (`llm.py`, `tools.py`, `relevance.py`, `consistency.py`, `validator.py`, `live_check.py`)
- `src/vericlaim/ingestion/`, `src/vericlaim/vision/`
- `pyproject.toml`, `uv.lock`, `.python-version`, `tests/test_evidence_adapter.py`

## 4. Fichiers organisateurs (lecture seule absolue — jamais modifier)

- `README.md`, `BRIEF.md`, `ARCHITECTURE.md`, `DATASETS.md`, `EVALUATION.md`, `EVALUATOR_GUIDE.md`, `RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`, `COLLABORATION.md`, `contracts/**`, `data/**`, `.env.example`, `Sinistres_Fraude_VeriClaim_Fiche_Projet_Hackathon 1 1.docx`.

## 5. Règles anti-conflit et workflow Git recommandé

1. **Aucune modification unilatérale des fichiers partagés** : tout changement dans `schemas/` ou `adapters/evidence_adapter.py` fait l'objet d'une PR dédiée validée par Yassir et Salim avant reprise du travail parallèle.
2. **Salim ne modifie jamais `EvidenceStore` directement** : ses agents retournent exclusivement `ImageAnalysisOutput` et `PDFAnalysisOutput`.
3. **Branches dédiées recommandées** (à créer manuellement par les développeurs depuis `BRANCH_CORLEONE-DUO` une fois ce socle fusionné) :

```powershell
# Yassir (Core AI, décision et intégration)
git switch BRANCH_CORLEONE-DUO
git switch -c feature/core-decision-yassir
uv run pytest tests/test_generator_agent.py tests/test_reflection_agent.py tests/test_orchestrator_e2e.py -q

# Salim (Vision par ordinateur & PDF/OCR)
git switch BRANCH_CORLEONE-DUO
git switch -c feature/multimodal-cv-pdf-salim
uv run pytest tests/test_image_analysis_agent.py tests/test_pdf_analysis_agent.py -q
```

4. **Procédure d'intégration** : fusionner les branches par Pull Requests séparées vers `BRANCH_CORLEONE-DUO`, rebaser la seconde branche après la première fusion, puis valider l'ensemble par `uv run pytest -q`.

