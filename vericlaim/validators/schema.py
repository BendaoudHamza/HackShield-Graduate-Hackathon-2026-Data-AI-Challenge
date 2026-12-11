"""Validation d'un EvidenceStore contre le contrat JSON de l'organisateur."""
import json

import jsonschema

from vericlaim.config import SCHEMA_PATH


def validate_evidence_store_json(data: dict) -> None:
    """Leve jsonschema.ValidationError si `data` ne respecte pas le contrat."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(data, schema)
