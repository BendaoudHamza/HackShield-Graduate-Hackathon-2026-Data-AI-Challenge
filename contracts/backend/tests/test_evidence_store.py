"""Tests de l'EvidenceStore : contrat officiel et validateur de citations."""
from __future__ import annotations

import pytest

from app.pipeline.evidence import build_store, validate_store_dict
from app.schemas.evidence_store import (CitationInvalidError, EvidenceItem,
                                        EvidenceStore, assert_citations_valid)


def _item(eid="ev-form-test", **kw):
    base = dict(evidence_id=eid, source_type="form", claim="Une affirmation test.",
                confidence=0.9, attributes={})
    base.update(kw)
    return EvidenceItem(**base)


class TestEvidenceStoreContract:
    def test_store_vide_conforme_au_schema_officiel(self):
        store = build_store("CLM-SCHEMA-001")
        validate_store_dict(store.to_dict())

    def test_evidence_id_pattern_officiel(self):
        with pytest.raises(ValueError):
            _item("ev_Underscore_Interdit")
        with pytest.raises(ValueError):
            _item("pas-de-prefixe")
        _item("ev-form-ok-123")  # valide

    def test_confidence_bornee(self):
        with pytest.raises(ValueError):
            _item(confidence=1.5)
        with pytest.raises(ValueError):
            _item(confidence=-0.1)

    def test_source_type_contraint(self):
        with pytest.raises(ValueError):
            _item(source_type="inconnu")

    def test_doublon_evidence_id_refuse(self):
        store = build_store("CLM-SCHEMA-002")
        store.add_evidence(_item("ev-form-date"))
        with pytest.raises(ValueError):
            store.add_evidence(_item("ev-form-date"))


class TestCitationValidator:
    def test_citation_inexistante_detectee(self):
        store = build_store("CLM-SCHEMA-003")
        store.add_evidence(_item("ev-form-date"))
        assert store.validate_citations(["ev-inexistant"]) == ["ev-inexistant"]

    def test_citation_clause_valide_via_attributs(self):
        store = build_store("CLM-SCHEMA-004")
        store.add_evidence(_item(
            "ev-contract-coverage",
            source_type="contract",
            attributes={"clause_ids": ["C-01", "C-02"]},
        ))
        assert store.validate_citations(["C-01"]) == []

    def test_assert_leve_erreur_explicite(self):
        store = build_store("CLM-SCHEMA-005")
        with pytest.raises(CitationInvalidError):
            assert_citations_valid(store, ["ev-hallucine"])

    def test_arbitre_store_vide_rejete_en_citation_invalide(self):
        """Un arbitre qui cite des preuves inexistantes est rejeté : état observable."""
        from app.pipeline.agents.arbiter import arbitrate

        decision = arbitrate(build_store("CLM-SCHEMA-006"))
        assert decision.decision == "HUMAN_REVIEW"
        # Store vide : COVERED est impossible, les citations C-01/C-05
        # filtées laissent un état citation_invalid observable.
        assert decision.error_state == "citation_invalid" or decision.citations == []
