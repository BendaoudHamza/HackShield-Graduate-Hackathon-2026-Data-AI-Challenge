"""The validator rejects invented, tampered or unsupported citations; the orchestrator never ships them."""

from vericlaim.citations.validator import validate_decision
from vericlaim.contract.index import ContractIndex
from vericlaim.models import Reason

INDEX = ContractIndex()


def _decision(kit_results, cid="CLM-SYN-001"):
    res = kit_results[cid]
    return res.decision.model_copy(deep=True), res.store.model_copy(deep=True)


def test_valid_decision_passes(kit_results):
    d, s = _decision(kit_results)
    rep = validate_decision(d, s, INDEX)
    assert rep.valid and all(rep.checks.values())


def test_invented_evidence_id_rejected(kit_results):
    d, s = _decision(kit_results)
    d.citations.append("ev-invented-proof")
    rep = validate_decision(d, s, INDEX)
    assert not rep.valid and any("ev-invented-proof" in e for e in rep.errors)


def test_invented_clause_rejected(kit_results):
    d, s = _decision(kit_results)
    d.citations.append("C-99")
    assert not validate_decision(d, s, INDEX).valid


def test_clause_not_retrieved_rejected(kit_results):
    d, s = _decision(kit_results, "CLM-SYN-004")
    d.citations.append("C-05")  # exists in the contract, but was it retrieved for this claim? (yes) -> drop it
    s.evidences = [e for e in s.evidences if e.attributes.get("clause_id") != "C-05"]
    assert not validate_decision(d, s, INDEX).valid


def test_reason_citing_unknown_evidence_rejected(kit_results):
    d, s = _decision(kit_results)
    d.reasons.append(Reason(rule_id="X", statement="made up", evidence_ids=["ev-ghost"]))
    assert not validate_decision(d, s, INDEX).valid


def test_id_in_explanation_must_be_cited(kit_results):
    d, s = _decision(kit_results)
    d.explanation += " See ev-secret-note and C-04."
    rep = validate_decision(d, s, INDEX)
    assert not rep.valid and any("ev-secret-note" in e for e in rep.errors)


def test_tampered_clause_text_rejected(kit_results):
    d, s = _decision(kit_results)
    ev = s.get("ev-contract-c-05")
    ev.attributes["text"] = "The deductible is waived."
    rep = validate_decision(d, s, INDEX)
    assert not rep.valid and any("[L2]" in e for e in rep.errors)


def test_unsupported_amount_rejected(kit_results):
    d, s = _decision(kit_results)
    d.eligible_amount_eur = 1850  # deductible not applied
    rep = validate_decision(d, s, INDEX)
    assert not rep.valid and any("[L3]" in e for e in rep.errors)


def test_orchestrator_falls_back_when_decision_invalid(make_case, monkeypatch):
    import vericlaim.orchestrator as orch

    real = orch.arbitrate

    def bad_arbiter(store):
        d = real(store)
        d.citations.append("ev-hallucinated")
        return d

    monkeypatch.setattr(orch, "arbitrate", bad_arbiter)
    res = make_case("CLM-SYN-001")
    assert res.decision.route == "human_review"
    assert res.decision.decision == "undetermined"
    assert "citation_invalid" in res.decision.error_states
    assert "ev-hallucinated" not in res.decision.citations
    assert not res.validation.valid  # the rejected decision is observable in the trace
    assert res.trace["validation"]["errors"]
