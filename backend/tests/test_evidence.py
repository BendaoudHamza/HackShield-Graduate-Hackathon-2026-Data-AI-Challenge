"""The Evidence model follows contracts/evidence-store.schema.json, and evidence ids are always valid."""

from __future__ import annotations

import json
import re
import typing

import pytest
from pydantic import ValidationError

from conftest import REPO
from vericlaim.evidence import EVIDENCE_ID_PATTERN, Evidence, SourceType, evidence_id

SCHEMA = json.loads((REPO / "contracts" / "evidence-store.schema.json").read_text())
ITEM = SCHEMA["properties"]["evidences"]["items"]


def test_model_matches_the_contract():
    """Same required fields, same id pattern, same source types as the JSON schema."""
    required = {name for name, f in Evidence.model_fields.items() if f.is_required()}
    assert required == set(ITEM["required"])
    assert set(Evidence.model_fields) == set(ITEM["properties"])
    assert ITEM["properties"]["evidence_id"]["pattern"] == EVIDENCE_ID_PATTERN
    assert list(typing.get_args(SourceType)) == ITEM["properties"]["source_type"]["enum"]


@pytest.mark.parametrize(("parts", "expected"), [
    (("image", "damage_closeup", "dent", 1), "ev-image-damage-closeup-dent-1"),
    (("image", "Whole Car", "shattered_glass", 2), "ev-image-whole-car-shattered-glass-2"),
    (("image", "damage-left-side", "", "clear"), "ev-image-damage-left-side-clear"),
])
def test_evidence_id_is_always_valid(parts, expected):
    """Underscores, spaces and capitals become a valid id; empty parts are dropped."""
    assert evidence_id(*parts) == expected
    assert re.fullmatch(EVIDENCE_ID_PATTERN, expected)


def test_bad_records_are_refused():
    """An id outside the pattern or a confidence above 1 is refused."""
    with pytest.raises(ValidationError):
        Evidence(evidence_id="ev_image", source_type="image", claim="x", confidence=0.5)
    with pytest.raises(ValidationError):
        Evidence(evidence_id="ev-image", source_type="image", claim="x", confidence=1.5)
