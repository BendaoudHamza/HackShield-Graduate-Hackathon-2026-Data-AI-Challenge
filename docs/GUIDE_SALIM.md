# Guide complet pour Salim — Architecture & Périmètre Multimodal (VeriClaim)

Bienvenue sur le socle multi-agent et multimodal de **VeriClaim** (Équipe **CORLEONE DUO** : Yassir & Salim).  
Ce guide t'explique **l'architecture globale du projet**, **ton périmètre exact sans conflit Git**, **comment fonctionnent tes deux agents**, et **comment brancher de vrais modèles CV / PDF / OCR** tout en restant 100 % compatible avec le reste du pipeline.

---

## 1. Vue d'ensemble : comment VeriClaim fonctionne de bout en bout

VeriClaim analyse un sinistre automobile en **10 étapes déterministes et traçables**.  
Tu es responsable de **l'extraction visuelle et documentaire (étapes 3a et 3b)** : ton travail transforme des fichiers bruts (images et documents PDF/devis) en résultats structurés fiables, sans jamais prendre de décision d'indemnisation ou de fraude.

```mermaid
flowchart TD
    S1["1. Ingestion & normalisation (NormalizedClaim)"] --> S2["2. Classification des pièces jointes"]
    S2 --> S3A["3a. ImageAnalysisAgent — SALIM"]
    S2 --> S3B["3b. PDFAnalysisAgent — SALIM"]
    S3A -->|"ImageAnalysisOutput"| S4["4. EvidenceAdapter — FRONTIÈRE PARTAGÉE GELÉE"]
    S3B -->|"PDFAnalysisOutput"| S4
    S4 --> S5["5. EvidenceStore validé & immuable"]
    S5 --> S6["6. Outils Python déterministes (1 seule exécution)"]
    S6 --> S7["7. GeneratorAgent — YASSIR"]
    S6 --> S8["8. ReflectionAgent — YASSIR"]
    S7 --> S8
    S8 --> S9["9. EvidenceValidator — YASSIR"]
    S5 --> S9
    S9 --> S10["10. FinalAnalysisResult -> Couverture, Fraude & Arbitre — YASSIR"]
```

### Principe clé : la frontière `EvidenceAdapter`
- **Tu ne modifies jamais `EvidenceStore` directement** et **tu n'importes rien de `generator`, `reflection`, `orchestration` ou `validation`**.
- Tes deux agents retournent exclusivement `ImageAnalysisOutput` et `PDFAnalysisOutput` (définis dans `src/vericlaim/schemas/multimodal_contracts.py`).
- `EvidenceAdapter` (`src/vericlaim/adapters/evidence_adapter.py`) se charge automatiquement de convertir tes sorties en preuves `ev-*` valides pour Yassir.

---

## 2. Ton périmètre exact (zéro conflit Git)

| Catégorie | Fichiers / dossiers | Règle |
|---|---|---|
| **Ton périmètre exclusif (Salim)** | `src/vericlaim/agents/image_analysis/` (`agent.py`, `interfaces.py`, `models.py`, `svg_backend.py`)<br>`src/vericlaim/agents/pdf_analysis/` (`agent.py`, `interfaces.py`, `models.py`, `document_backend.py`)<br>`tests/test_image_analysis_agent.py`<br>`tests/test_pdf_analysis_agent.py`<br>`docs/MULTIMODAL_PIPELINE.md` | Tu développes, améliores et ajoutes tes backends librement ici. |
| **Périmètre exclusif de Yassir** | `src/vericlaim/agents/generator/`<br>`src/vericlaim/agents/reflection/`<br>`src/vericlaim/orchestration/`<br>`src/vericlaim/validation/`<br>`tests/test_generator_agent.py`, `tests/test_reflection_agent.py`, `tests/test_orchestrator_e2e.py` | **Ne pas modifier** dans ta branche. |
| **Partagé gelé (coordination requise)** | `src/vericlaim/schemas/` (`multimodal_contracts.py`, `agent_contracts.py`, `evidence.py`, `claim.py`, `analysis.py`)<br>`src/vericlaim/adapters/evidence_adapter.py`<br>`pyproject.toml`, `uv.lock`, `tests/test_evidence_adapter.py` | **Ne pas modifier seul.** Si un champ manque dans un contrat ou si tu veux ajouter une lib via `uv add`, préviens Yassir d'abord. |
| **Organisateurs (lecture seule absolue)** | `data/**`, `contracts/**`, `README.md`, `BRIEF.md`, `ARCHITECTURE.md`, `DATASETS.md`, `EVALUATION.md`, `EVALUATOR_GUIDE.md`, `RESULTS_EXPECTATIONS.md`, `SUBMISSION.md`, `.env.example` | **INTERDICTION ABSOLUE** de modifier, renommer ou formater ces fichiers. |

---

## 3. Mission A — `ImageAnalysisAgent` (Vision par ordinateur)

Dossier : `src/vericlaim/agents/image_analysis/`

### Comment ça marche actuellement
1. `ImageAnalysisAgent` reçoit un chemin d'image (`image_path`, `source_ref`).
2. Par défaut, il utilise `SVGFixtureImageBackend` (`svg_backend.py`), qui enveloppe `analyze_svg_image` (`src/vericlaim/vision/svg_analyzer.py`) pour les tests hors ligne sur les fixtures `.svg` du hackathon (`is_synthetic_fixture=True`).
3. Pour une image raster (`.jpg`, `.png`) sans vrai modèle CV branché, `ImageAnalysisAgent` retourne honnêtement `status="unsupported"`, `detected_damage=None`, `confidence=0.0`, `bounding_boxes=[]` — **aucune détection n'est fabriquée**.
4. Si la confiance retournée par un backend est inférieure à `ImageAnalysisConfig.low_confidence_threshold` (défaut `0.5`), `ImageAnalysisAgent` bascule automatiquement le statut en `"uncertain"` avec un avertissement.

### Comment brancher ton futur modèle CV réel (ex. évalué sur VehiDE)
Il te suffit de créer une classe (dans `src/vericlaim/agents/image_analysis/`) qui implémente le protocole `ImageAnalysisBackend` (`interfaces.py`) :

```python
from pathlib import Path
from vericlaim.agents.image_analysis.models import BoundingBox, ImageAnalysisOutput


class MyAutomotiveCVBackend:
    model_name: str = "mon-detecteur-auto"
    model_version: str = "1.0.0"

    def supports_extension(self, extension: str) -> bool:
        return extension.lower() in {".jpg", ".jpeg", ".png"}

    def analyze(self, image_path: Path, *, source_ref: str) -> ImageAnalysisOutput:
        # 1. Exécuter l'inférence CV sur image_path (sans modifier l'image)
        # 2. Retourner status="analyzed" si detected_damage=True,
        #    "no_damage_detected" si detected_damage=False, "uncertain" si douteux.
        return ImageAnalysisOutput(
            source_ref=source_ref,
            detected_damage=True,
            damage_type="dent_and_scratch",
            vehicle_zone="portiere avant gauche",
            severity="moderate",
            confidence=0.88,
            bounding_boxes=[
                BoundingBox(
                    x_min=10.0,
                    y_min=20.0,
                    x_max=140.0,
                    y_max=110.0,
                    label="door_dent",
                    confidence=0.88,
                )
            ],
            status="analyzed",
            is_synthetic_fixture=False,  # OBLIGATOIRE : False pour une vraie inférence CV
            model_name=self.model_name,
            model_version=self.model_version,
            summary=f"Enfoncement détecté sur {source_ref}.",
            extraction_metadata={"image_format": image_path.suffix.lstrip(".").lower()},
        )
```

Puis Yassir ou l'orchestrateur peut l'injecter directement sans changer une ligne ailleurs :
```python
agent = ImageAnalysisAgent(backend=MyAutomotiveCVBackend())
```

### Règles impératives sur la partie Vision
- **Ne jamais modifier** le comportement de `SVGFixtureImageBackend` pour les tests CI hors ligne (la suite `pytest` doit tourner sans Internet ni téléchargement de poids lourds).
- **Ne jamais commiter le dataset VehiDE** ni de gros fichiers de poids dans Git (mets-les dans `data/vehide/` qui doit rester ignoré, et documente leur licence/usage).
- Respecte les invariants Pydantic de `ImageAnalysisOutput` :
  - `status="analyzed"` exige `detected_damage=True` ;
  - `status="no_damage_detected"` exige `detected_damage=False` ;
  - `status="unsupported"` ou `"failed"` exigent `detected_damage=None` et `bounding_boxes=[]`.

---

## 4. Mission B — `PDFAnalysisAgent` (Intelligence documentaire & OCR)

Dossier : `src/vericlaim/agents/pdf_analysis/`

### Comment ça marche actuellement
1. `PDFAnalysisAgent` reçoit un chemin de document (`document_path`, `source_ref`).
2. Par défaut, `DeterministicDocumentBackend` (`document_backend.py`) gère en Python pur :
   - Les fichiers texte synthétiques `.txt` (`repair-estimate.txt`) avec provenance (`fichier#Section`, `page_number=1`).
   - Les fichiers `.pdf` natifs (vérification `%PDF-` et `%%EOF`/`endobj`, extraction des flux texte et des tableaux délimités par `|`).
   - Les fichiers corrompus, binaires, vides ou aux extensions inconnues (`status="failed"`, `"empty"`, `"unsupported"`).
   - **La distinction incomplétude vs erreur** : si un document est lisible mais qu'il lui manque des champs (`reference`, `damaged_zone`, `amount_eur`, `estimate_date`), le backend retourne `status="partial"` et liste les champs absents dans `missing_fields` **sans jamais inventer de valeurs**.
   - **La détection des PDF scannés** : si un `.pdf` contient trop peu de texte natif (`< min_text_chars_for_native_pdf`), `is_scanned=True`. Sans `OCRBackend`, il retourne `status="scanned_ocr_required"`. Si un `OCRBackend` est fourni, il l'appelle et retourne `status="ocr_extracted"` (`ocr_applied=True`).

### Comment brancher un moteur OCR ou extracteur PDF avancé
Implémente `OCRBackend` ou `PDFAnalysisBackend` (`src/vericlaim/agents/pdf_analysis/interfaces.py`) :

```python
from pathlib import Path
from vericlaim.agents.pdf_analysis.models import PDFPageReference


class MyOCRBackend:
    ocr_name: str = "mon-moteur-ocr"
    ocr_version: str = "1.0.0"

    def extract_text(self, pdf_path: Path) -> tuple[str, list[PDFPageReference], float]:
        # Retourne (texte_brut, references_pages, confiance_entre_0_et_1)
        pages = [PDFPageReference(page_number=1, section="ocr", source_ref=f"{pdf_path.name}#page=1")]
        return "Reference: DEV-123\n...", pages, 0.85
```

Injection dans `PDFAnalysisAgent` :
```python
agent = PDFAnalysisAgent(ocr_backend=MyOCRBackend())
```

### Règles impératives sur la partie PDF
- **N'émets aucune décision métier** (jamais de `covered`, `not_covered`, `fraud_score`, ni d'accusation de fraude).
- **Conserve la provenance exacte** : `field.source_ref` et `field.page_number` sur chaque `PDFExtractedField`, ainsi que `page_references`.
- **Utilise les noms de champs canoniques** pour que `EvidenceAdapter` les relie automatiquement aux outils de comparaison de Yassir :
  - `reference` (string)
  - `vehicle_model` (string, optionnel)
  - `damaged_zone` (string)
  - `amount_eur` (float > 0)
  - `estimate_date` (ISO `YYYY-MM-DD`)

---

## 5. Environnement `uv` et commandes quotidiennes

> Rappel : on utilise **uniquement `uv`** (Python 3.14), jamais `pip install` ni de `requirements.txt`.

### Installation / synchronisation de l'environnement
```powershell
uv sync
```

### Lancer uniquement tes tests multimodaux (rapide, hors ligne)
```powershell
uv run pytest tests/test_image_analysis_agent.py tests/test_pdf_analysis_agent.py -v
```

### Vérifier l'intégration avec la frontière partagée et l'orchestrateur
```powershell
uv run pytest tests/test_evidence_adapter.py tests/test_orchestrator_e2e.py -q
```

### Lancer toute la suite du projet (doit rester à 100 % vert avant toute PR)
```powershell
uv run pytest -q
```

---

## 6. Workflow Git recommandé pour travailler sans conflit

```powershell
# 1. Partir de la branche commune à jour (contenant les contrats gelés)
git switch BRANCH_CORLEONE-DUO
git pull origin BRANCH_CORLEONE-DUO

# 2. Créer ta branche dédiée
git switch -c feature/multimodal-cv-pdf-salim

# 3. Travailler uniquement dans :
#    - src/vericlaim/agents/image_analysis/
#    - src/vericlaim/agents/pdf_analysis/
#    - tests/test_image_analysis_agent.py
#    - tests/test_pdf_analysis_agent.py
#    - docs/MULTIMODAL_PIPELINE.md

# 4. Vérifier tous les tests avant de commit
uv run pytest -q

# 5. Vérifier qu'aucun fichier organisateur ni aucun fichier de Yassir n'a été modifié
git status --short
```

### Checklist avant d'ouvrir ta Pull Request vers `BRANCH_CORLEONE-DUO`
1. `uv run pytest -q` passe à 100 % hors ligne (aucun appel API externe ni modèle téléchargé pendant `pytest`).
2. Aucun import vers `agents.generator`, `agents.reflection`, `orchestration` ou `validation` dans `image_analysis/` et `pdf_analysis/`.
3. Aucun secret (`.env`, clé API, token) ni dataset lourd (VehiDE) dans `git status`.
4. Si tu as besoin d'un nouveau package (ex. `pypdf`, `pillow`, `onnxruntime`), valide sa compatibilité **Python 3.14** et préviens Yassir avant de toucher à `pyproject.toml` / `uv.lock`.

---

## 7. Références utiles dans le dépôt

- Contrats gelés et exemples JSON complets : [docs/AGENT_CONTRACTS.md](file:///c:/Users/YES-SIR/projects/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/docs/AGENT_CONTRACTS.md)
- Documentation détaillée du pipeline multimodal : [docs/MULTIMODAL_PIPELINE.md](file:///c:/Users/YES-SIR/projects/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/docs/MULTIMODAL_PIPELINE.md)
- Matrice complète des propriétés de fichiers : [docs/DEVELOPMENT_OWNERSHIP.md](file:///c:/Users/YES-SIR/projects/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/docs/DEVELOPMENT_OWNERSHIP.md)
- Architecture globale : [docs/ARCHITECTURE.md](file:///c:/Users/YES-SIR/projects/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/docs/ARCHITECTURE.md)
