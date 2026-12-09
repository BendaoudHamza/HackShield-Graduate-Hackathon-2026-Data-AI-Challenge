"""Le validateur doit rejeter toute citation inventee et rester observable."""

from vericlaim import validator
from vericlaim.models import Evidence, Reason
from tests.conftest import DATASET


def _run(pipeline, cid="CLM-SYN-001"):
    return pipeline.run_file(DATASET / "claims.json", cid)


def test_invented_evidence_id_is_rejected(pipeline):
    res = _run(pipeline)
    forged = res.decision.model_copy(update={
        "citations": res.decision.citations + ["ev-image-invented"],
        "reasons": res.decision.reasons + [Reason(text="faux", citations=["ev-image-invented"])],
    })
    out = validator.enforce(forged, res.evidence_store, pipeline.retriever.ids())
    assert out.status == "citation_invalid"
    assert out.route == "human_review" and out.decision == "undetermined"
    assert "ev-image-invented" not in out.citations
    assert any(e.state.value == "citation_invalid" for e in out.errors)


def test_invented_clause_is_rejected(pipeline):
    res = _run(pipeline)
    forged = res.decision.model_copy(update={"citations": res.decision.citations + ["C-99"]})
    assert validator.enforce(forged, res.evidence_store, pipeline.retriever.ids()).status == "citation_invalid"


def test_decision_without_clause_is_rejected(pipeline):
    res = _run(pipeline)
    forged = res.decision.model_copy(update={
        "citations": [c for c in res.decision.citations if c.startswith("ev-")], "reasons": []})
    assert validator.enforce(forged, res.evidence_store, pipeline.retriever.ids()).status == "citation_invalid"


def test_accusatory_wording_is_rejected(pipeline):
    res = _run(pipeline, "CLM-SYN-003")
    forged = res.decision.model_copy(update={"explanation": "Fraude averee."})
    assert validator.enforce(forged, res.evidence_store, pipeline.retriever.ids()).status == "citation_invalid"


def test_valid_decision_passes_unchanged(pipeline):
    res = _run(pipeline)
    assert validator.enforce(res.decision, res.evidence_store, pipeline.retriever.ids()) == res.decision


def test_schema_detects_duplicates(pipeline):
    res = _run(pipeline)
    store = res.evidence_store.model_copy(update={"evidences": res.evidence_store.evidences * 2})
    assert any("duplique" in e for e in validator.schema_errors(store))


def test_evidence_id_pattern_enforced():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Evidence(evidence_id="BAD_ID", source_type="form", source_ref="x", claim="x", confidence=1)
