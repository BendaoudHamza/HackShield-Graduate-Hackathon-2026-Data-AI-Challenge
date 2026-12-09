"""Gestion de l'EvidenceStore : construction, vérification de schéma, citations.

La fonction `check_against_official_schema` compare la sortie au contrat
JSON officiel `contracts/evidence-store.schema.json` (jsonschema) : toute
sortie invalide est rejetée explicitement et reste observable.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.pipeline.errors import ErrorState, PipelineError
from app.schemas.evidence_store import EvidenceStore

_OFFICIAL_SCHEMA_PATH = (
    Path(__file__).resolve().parents[3] / "contracts" / "evidence-store.schema.json"
)


def build_store(
    claim_id: str,
    domain: str = "auto",
) -> EvidenceStore:
    """Crée un EvidenceStore vide pour un dossier."""
    return EvidenceStore(
        claim_id=claim_id,
        domain="auto" if domain == "auto" else "auto",
        evidences=[],
        fraud={"score": 0.0, "signals": []},
        consistency={"status": "consistent", "issues": []},
    )


def check_against_official_schema(store: EvidenceStore) -> None:
    """Valide la sortie contre le contrat JSON officiel du hackathon.

    Lève PipelineError(INVALID_INPUT) si la structure ne respecte pas le
    contrat ; l'erreur reste observable.
    """
    validate_store_dict(store.to_dict())


def validate_store_dict(data: dict) -> None:
    """Valide un EvidenceStore sérialisé contre le schéma JSON officiel."""
    try:
        schema = json.loads(_OFFICIAL_SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:  # pragma: no cover
        raise PipelineError(
            ErrorState.EXTRACTION_FAILED,
            f"Contrat officiel illisible : {_OFFICIAL_SCHEMA_PATH}",
            {"error": str(exc)},
        ) from exc

    import jsonschema

    try:
        jsonschema.validate(instance=data, schema=schema)
    except jsonschema.ValidationError as exc:
        raise PipelineError(
            ErrorState.INVALID_INPUT,
            f"Sortie EvidenceStore invalide selon le contrat officiel : {exc.message}",
            {"path": list(exc.absolute_path), "instance": str(exc.instance)[:200]},
        ) from exc
