"""Step 7 - citation check. A decision is rejected (and routed to a human) if:
  * it cites an evidence_id absent from the EvidenceStore,
  * it cites a clause that does not exist in the contract or was not retrieved into the store,
  * a 'support' entry points to evidence that does not carry the attribute it is used for,
  * it has no citation at all.
"""
from __future__ import annotations

import re
from typing import Any

CLAUSE_RE = re.compile(r"^C-\d{2}$")
# used_for -> attribute that must exist on the cited evidence (None = existence suffices)
SUPPORT_ATTR = {"incident_date": "incident_date", "incident_type": "incident_type", "coverage": "coverage",
                "effective_from": "effective_from", "amount_eur": "amount_eur", "deductible_eur": "deductible_eur",
                "zone": "zone", "found": "found", "missing_or_unreadable": None, "contradiction": None,
                "ambiguity": None}


def check(decision: dict[str, Any], store: dict[str, Any], contract_clause_ids: set[str]) -> dict[str, Any]:
    ev = {e["evidence_id"]: e for e in store["evidences"]}
    # A clause counts only if the RAG step actually put it in the store: the arbiter must not cite
    # a clause it "remembers" but never retrieved for this case (no hallucinated clauses).
    retrieved = {e["attributes"]["clause_id"] for e in ev.values() if "clause_id" in e.get("attributes", {})}
    errors, ok_ids = [], 0
    cites = decision.get("citations") or []
    if not cites:
        errors.append("decision sans citation")
    for c in cites:
        if CLAUSE_RE.match(c):
            if c not in contract_clause_ids:
                errors.append(f"clause {c} inexistante dans le contrat")
            elif c not in retrieved:
                errors.append(f"clause {c} non recuperee dans l'EvidenceStore")
            else:
                ok_ids += 1
        elif c in ev:
            ok_ids += 1
        else:
            errors.append(f"evidence_id {c} absent de l'EvidenceStore")
    # Existence is not enough: "ev-form-incident-date used_for amount_eur" would cite a real
    # evidence for a fact it does not contain. Each support must carry the attribute it backs.
    support_ok = 0
    for s in decision.get("supports", []):
        e = ev.get(s["evidence_id"])
        need = SUPPORT_ATTR.get(s["used_for"], "?")
        if e is None:
            errors.append(f"support {s['evidence_id']} absent")
        elif need == "?":
            errors.append(f"usage inconnu {s['used_for']}")
        elif need is not None and need not in e.get("attributes", {}):
            errors.append(f"{s['evidence_id']} ne contient pas '{need}' et ne peut pas soutenir la conclusion")
        else:
            support_ok += 1
    n_sup = len(decision.get("supports", []))
    return {"valid": not errors, "errors": errors, "citations_total": len(cites), "citations_existing": ok_ids,
            "supports_total": n_sup, "supports_valid": support_ok}


def enforce(decision: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Invalid output is rejected explicitly and stays observable."""
    if report["valid"]:
        return {**decision, "status": "ok"}
    return {
        "claim_id": decision.get("claim_id"), "decision": "undetermined", "route": "human_review",
        "status": "citation_invalid", "fraud_score": decision.get("fraud_score"),
        "fraud_risk": decision.get("fraud_risk", "unknown"), "fraud_signals": decision.get("fraud_signals", []),
        "eligible_amount_eur": None, "citations": [], "confidence": 0.0, "needs_human_review": True,
        "explanation": "Sortie de l'arbitre rejetee : citations invalides (" + "; ".join(report["errors"]) + ").",
        "rejected_output": decision,
    }


def regenerate(decision: dict[str, Any], store: dict[str, Any], contract_clause_ids: set[str]) -> tuple[dict, dict]:
    """One regeneration attempt after a rejection (BRIEF: 'rejetee puis regeneree').

    The rejected output is rebuilt from what CAN be verified: invalid citations are dropped.
    A conclusion is kept only if every one of its supports was valid and at least one store
    evidence and one retrieved clause remain; otherwise the case falls back to a human
    (enforce). Both the rejected output and the regenerated one stay observable."""
    first = check(decision, store, contract_clause_ids)
    if first["valid"]:
        return {**decision, "status": "ok"}, first
    # We never "repair" a conclusion: if a support was wrong the reasoning itself is wrong, so the
    # case goes to a human. We only drop extra citations that were not needed for the conclusion.
    bad_support = [s for s in decision.get("supports", []) if any(s["evidence_id"] in e for e in first["errors"])]
    kept = [c for c in decision.get("citations") or [] if not any(f" {c} " in f" {e} " for e in first["errors"])]
    has_ev = any(not CLAUSE_RE.match(c) for c in kept)
    has_clause = any(CLAUSE_RE.match(c) for c in kept)
    if bad_support or not (has_ev and has_clause):
        rej = enforce(decision, first)
        return {**rej, "regeneration": {"attempted": True, "succeeded": False, "first_errors": first["errors"]}}, first
    regen = {**decision, "citations": kept}
    second = check(regen, store, contract_clause_ids)
    if not second["valid"]:
        rej = enforce(decision, second)
        return {**rej, "regeneration": {"attempted": True, "succeeded": False, "first_errors": first["errors"]}}, second
    return ({**regen, "status": "ok", "regenerated": True, "rejected_output": decision,
             "regeneration": {"attempted": True, "succeeded": True, "first_errors": first["errors"],
                              "dropped_citations": [c for c in decision.get("citations") or [] if c not in kept]}},
            {**second, "first_attempt": first})
