# Contrats partagés et gelés (Multimodal & Multi-Agent)

Tous les modèles partagés utilisent `ConfigDict(extra="forbid")` et réutilisent `UnitScore` (`[0.0, 1.0]`, rejet des booléens/`NaN`/`Inf`), `NonEmptyStr`, `DamageSeverity`, `NormalizedClaim` et `EvidenceStore`.

## 1. Contrats multimodaux (`src/vericlaim/schemas/multimodal_contracts.py`)

### A. `ImageAnalysisOutput`
- Statuts autorisés : `"analyzed" | "no_damage_detected" | "uncertain" | "unsupported" | "failed"`.
- Invariants :
  - `"analyzed"` exige `detected_damage=True` ; `"no_damage_detected"` exige `detected_damage=False`.
  - `"unsupported"` et `"failed"` exigent `detected_damage=None` et `bounding_boxes=[]`.
  - `is_synthetic_fixture` distingue explicitement une fixture SVG (`true`) d'une inférence par modèle CV réel (`false`).

```json
{
  "source_ref": "photo-porte-gauche.jpg",
  "source_type": "image",
  "detected_damage": true,
  "damage_type": "dent_and_scratch",
  "vehicle_zone": "portiere avant gauche",
  "severity": "moderate",
  "confidence": 0.89,
  "bounding_boxes": [
    {"x_min": 12.0, "y_min": 24.0, "x_max": 180.0, "y_max": 140.0, "label": "door_dent", "confidence": 0.89}
  ],
  "status": "analyzed",
  "is_synthetic_fixture": false,
  "model_name": "automotive-damage-detector",
  "model_version": "1.0.0",
  "summary": "Enfoncement et rayure détectés sur la portière avant gauche.",
  "warnings": [],
  "error_message": null,
  "extraction_metadata": {"image_format": "jpeg"}
}
```

### B. `PDFAnalysisOutput`
- Types : `"repair_estimate" | "invoice" | "police_report" | "claim_declaration" | "insurance_policy" | "other" | "unknown"`.
- Statuts : `"extracted" | "partial" | "scanned_ocr_required" | "ocr_extracted" | "empty" | "unsupported" | "failed"`.
- Invariant : `"failed"`, `"unsupported"` et `"empty"` exigent `extracted_fields=[]`.

```json
{
  "source_ref": "devis-garage.pdf",
  "document_type": "repair_estimate",
  "extracted_fields": [
    {"field_name": "reference", "value": "DEV-2026-001", "confidence": 0.95, "page_number": 1, "source_ref": "devis-garage.pdf#Reference"},
    {"field_name": "amount_eur", "value": 1850.0, "confidence": 0.95, "page_number": 1, "source_ref": "devis-garage.pdf#Montant total TTC"}
  ],
  "missing_fields": ["damaged_zone", "estimate_date"],
  "tables": [],
  "page_references": [{"page_number": 1, "section": "page_1", "source_ref": "devis-garage.pdf#page=1"}],
  "is_scanned": false,
  "ocr_applied": false,
  "confidence": 0.95,
  "status": "partial",
  "warnings": ["Champs manquants ou non valides : damaged_zone, estimate_date."],
  "errors": [],
  "parser_name": "vericlaim-deterministic-document-parser",
  "parser_version": "1.0.0",
  "extraction_metadata": {"document_format": "pdf"}
}
```

## 2. Frontière `EvidenceAdapter` (`src/vericlaim/adapters/evidence_adapter.py`)

- `adapt_image` : convertit `analyzed`, `no_damage_detected` et `uncertain` en `Evidence(source_type="image", ...)`. Sur `failed` ou `unsupported`, ne crée aucune preuve et journalise une `issue`. Si `confidence < low_confidence_threshold` ou `status == "uncertain"`, ajoute une `issue`.
- `adapt_pdf` : convertit chaque champ extrait en `Evidence(source_type="pdf", ...)` avec IDs canoniques (`ev-pdf-estimate-reference`, `ev-pdf-estimate-zone`, `ev-pdf-estimate-amount`, `ev-pdf-estimate-date` ou `ev-pdf-<slug>`) dédupliqués. Sur `failed`, `unsupported`, `empty` ou `scanned_ocr_required`, ne crée aucune preuve et journalise une `issue`.
- `merge_into_store` : retourne un nouvel `EvidenceStore` validé par Pydantic sans modifier l'original, en conservant `fraud` neutre (`score=0.0`, `signals=[]`).

## 3. Contrats de raisonnement (`src/vericlaim/schemas/agent_contracts.py`)

| Modèle | Rôle | Invariants clés |
|---|---|---|
| `AgentExecutionContext` | Contexte figé + `EvidenceStore` + `tool_results` | `claim.claim_id == claim_id == evidence_store.claim_id` |
| `GeneratorInput` / `GeneratorOutput` | Entrée / proposition initiale de `GeneratorAgent` | `extra="forbid"`, aucune donnée brute transmise hors `AgentExecutionContext` |
| `ReflectionInput` / `ReflectionOutput` | Revue critique (`approved` / `corrected` / `rejected`) | `approved => corrected_output=None` ; `corrected => corrected_output` requis ; `rejected => requires_human_review=True` |
| `FinalAnalysisResult` | Sortie validée de `AgentOrchestrator` | Contient `analysis` (`ConsistencyAnalysisResult`), décisions, erreurs éventuelles et `total_metrics` |

