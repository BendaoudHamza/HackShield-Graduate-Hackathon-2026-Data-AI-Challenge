import pytest

from vericlaim.evidence_store import Evidence, EvidenceError, EvidenceStore


def test_add_and_schema_valid():
    s = EvidenceStore("CLM-T")
    s.add(Evidence("ev-form-incident-date", "form", "date", 1.0, "c.json", {"incident_date": "2026-01-01"}))
    assert "ev-form-incident-date" in s and s.validate() == []


@pytest.mark.parametrize("ev", [
    Evidence("EV-001", "form", "x", 1.0),            # wrong id pattern
    Evidence("ev-x", "email", "x", 1.0),             # wrong source type
    Evidence("ev-x", "form", "x", 1.5),              # confidence out of range
])
def test_rejects_invalid(ev):
    with pytest.raises(EvidenceError):
        EvidenceStore("C").add(ev)


def test_duplicate_id_rejected():
    s = EvidenceStore("C")
    s.add(Evidence("ev-a", "form", "x", 1))
    with pytest.raises(EvidenceError):
        s.add(Evidence("ev-a", "form", "y", 1))
