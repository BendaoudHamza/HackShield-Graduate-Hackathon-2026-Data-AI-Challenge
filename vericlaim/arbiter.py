"""Step 6 - blind arbiter.

Input : the EvidenceStore as a plain dict (JSON round-tripped by the pipeline).
Output: a decision whose every claim cites evidence ids / clause ids.

This module performs NO file or network access and imports nothing that does
(tests/test_arbiter_blind.py runs it with `open` patched to raise and all raw files deleted).
Rules are deterministic and ordered; the first matching rule decides.
"""
from __future__ import annotations

from typing import Any


def _index(store: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {e["evidence_id"]: e for e in store["evidences"]}


def _clause_ids(ev: dict[str, dict]) -> set[str]:
    return {e["attributes"]["clause_id"] for e in ev.values()
            if e["source_type"] == "contract" and "clause_id" in e.get("attributes", {})}


def _codes(store, kind=None):
    return [f for f in store.get("findings", []) if kind is None or f["kind"] == kind]


def _ids(findings) -> list[str]:
    out = []
    for f in findings:
        for i in f["evidence_ids"]:
            if i not in out:
                out.append(i)
    return out


def _conf(ev, ids) -> float:
    vals = [ev[i]["confidence"] for i in ids if i in ev]
    return round(min(vals), 3) if vals else 0.0


def decide(store: dict[str, Any], fraud: dict[str, Any]) -> dict[str, Any]:
    ev = _index(store)
    clauses = _clause_ids(ev)
    findings = store.get("findings", [])
    policy = [f for f in findings if f["kind"] == "policy"]
    missing = _codes(store, "missing")
    quality = _codes(store, "quality")
    contra = _codes(store, "contradiction")

    base = {"claim_id": store["claim_id"], "retrieved_clauses": sorted(clauses)}

    def out(decision, route, citations, supports, explanation, fraud_score, fraud_risk, signals,
            eligible=None, extra=None):
        conf = _conf(ev, [c for c in citations if c.startswith("ev-")])
        # Decision confidence = the weakest cited evidence: a decision is never surer than the
        # least reliable fact it rests on (e.g. an OCR amount at 0.7 caps the decision at 0.7).
        if route != "automatic":
            conf = round(conf * 0.6, 3)  # an abstention is by definition low-confidence
        d = {**base, "decision": decision, "route": route, "fraud_score": fraud_score, "fraud_risk": fraud_risk,
             "fraud_signals": signals, "eligible_amount_eur": eligible, "citations": citations,
             "supports": supports, "confidence": conf, "needs_human_review": route != "automatic",
             "explanation": explanation}
        if extra:
            d.update(extra)
        return d

    sig_codes = [s["code"] for s in fraud["signals"]]

    # Rule order matters and follows the contract: first "can we decide at all?" (policy found,
    # type covered, inside the period), then "is the file complete?", then "is it suspicious?",
    # and only then "pay". A missing document therefore always wins over a fraud score: we ask
    # for the piece instead of accusing the customer (clause C-03).

    # R0 - policy not found
    if any(f["code"] == "policy_not_found" for f in policy):
        return out("undetermined", "human_review", ["ev-policy-not-found", "C-03"],
                   [{"evidence_id": "ev-policy-not-found", "used_for": "found"}],
                   "Police introuvable : decision impossible, revue humaine.", None, "unknown", [])

    # R1 - exclusion (C-02) : type not covered
    nc = [f for f in policy if f["code"] == "type_not_covered"]
    itype = ev.get("ev-form-incident-type", {}).get("attributes", {}).get("incident_type")
    # Only mechanical failure is explicitly excluded by C-02 in the synthetic contract. Any other
    # uncovered type (theft, glass...) is left to a human rather than refused by the machine.
    if nc and itype != "mechanical_failure":
        # The synthetic contract has no explicit exclusion clause for this type: do not decline
        # automatically, a human decides.
        return out("undetermined", "human_review", ["ev-form-incident-type", "ev-policy-coverage", "C-03"],
                   [{"evidence_id": "ev-form-incident-type", "used_for": "incident_type"},
                    {"evidence_id": "ev-policy-coverage", "used_for": "coverage"}],
                   nc[0]["message"] + " Aucune clause d'exclusion explicite : revue humaine.", None, "unknown", [])
    if nc:
        cites = ["ev-form-incident-type", "ev-policy-coverage", "C-02"]
        info = [f["message"] for f in contra]
        return out("not_covered", "automatic", cites,
                   [{"evidence_id": "ev-form-incident-type", "used_for": "incident_type"},
                    {"evidence_id": "ev-policy-coverage", "used_for": "coverage"}],
                   f"{nc[0]['message']} Exclusion prevue par la clause C-02. Aucune indemnisation : "
                   "le score de fraude n'est pas applique (constats d'incoherence conserves pour audit).",
                   0.0, "low", [], extra={"informational_findings": info})

    # R2 - outside policy period (C-01)
    op = [f for f in policy if f["code"] == "outside_policy_period"]
    if op:
        return out("not_covered", "automatic", ["ev-form-incident-date", "ev-policy-period", "C-01"],
                   [{"evidence_id": "ev-form-incident-date", "used_for": "incident_date"},
                    {"evidence_id": "ev-policy-period", "used_for": "effective_from"}],
                   op[0]["message"] + " La clause C-01 exige un sinistre pendant la periode de validite.",
                   0.0, "low", [], extra={"informational_findings": [f["message"] for f in contra]})

    # R3 - missing / unreadable evidence (C-03): never invent a conclusion
    # "All images bad" = no damage detection and no explicit "no damage" result, only blurry or
    # dark photos: we cannot say anything about the car, so we ask for new photos.
    blocking_q = [f for f in quality if f["code"] in ("extraction_failed", "document_rejected")]
    all_images_bad = not any("-damage-" in i or i.endswith("-no-damage") for i in ev) and any(
        f["code"] == "low_quality" for f in quality)
    if missing or blocking_q or all_images_bad:
        fs = missing + blocking_q + ([f for f in quality if f["code"] == "low_quality"] if all_images_bad else [])
        ids = _ids(fs)
        return out("undetermined", "human_review", ids + ["C-03"],
                   [{"evidence_id": i, "used_for": "missing_or_unreadable"} for i in ids],
                   "Impossible de prendre une decision complete : une piece justificative requise est manquante "
                   "ou inexploitable (" + "; ".join(f["message"] for f in fs) + "). Veuillez fournir le document "
                   "avant de poursuivre l'evaluation. Une piece manquante n'est pas une preuve de fraude (C-03).",
                   None, "unknown", sig_codes,
                   extra={"pending_signals": [s["message"] for s in fraud["signals"]]})

    # R4 - fraud review (C-04, with C-01 for the consistency requirement)
    # Either the noisy-OR score crosses the threshold, or the consistency checker found the
    # sources incompatible (even if each contradiction alone weighs little).
    if fraud["score"] >= fraud["threshold"] or store["consistency"]["status"] == "inconsistent":
        ids = _ids([f for f in contra])
        return out("undetermined", "fraud_review", ids + ["C-01", "C-04"],
                   [{"evidence_id": i, "used_for": "contradiction"} for i in ids],
                   "Contradictions materielles detectees : " + " | ".join(f["message"] for f in contra)
                   + " Transmission en revue fraude (C-04). Un signal de fraude n'est pas une preuve de fraude.",
                   fraud["score"], fraud["level"], sig_codes)

    # R5 - ambiguity -> human review
    # Not suspicious enough for fraud review, but a single low-weight contradiction or a photo
    # without visible damage is still not enough to pay automatically.
    has_damage = any("-damage-" in i for i in ev)
    if contra or quality or not has_damage:
        fs = contra + quality
        ids = _ids(fs) or [i for i in ev if i.endswith("-no-damage")]
        clause = "C-04" if contra else "C-03"
        reason = " | ".join(f["message"] for f in fs) or "aucun dommage visible sur les photos fournies"
        return out("undetermined", "human_review", ids + [clause],
                   [{"evidence_id": i, "used_for": "ambiguity"} for i in ids],
                   f"Dossier ambigu ({reason}) : revue humaine requise avant decision.",
                   fraud["score"], fraud["level"], sig_codes)

    # R6 - covered (C-01) with deductible (C-05)
    amount = ev["ev-form-declared-amount"]["attributes"]["amount_eur"]
    ded = ev["ev-policy-deductible"]["attributes"]["deductible_eur"]
    # The DECLARED amount is paid (the quote only confirms it); a quote far above the declared
    # amount was already caught upstream as amount_mismatch. Never negative after the deductible.
    eligible = max(amount - ded, 0.0)
    dmg_ids = [i for i in ev if "-damage-" in i][:3]
    est = [i for i in ev if i.startswith("ev-pdf-estimate-amount")][:1]
    cites = ["ev-form-incident-date", "ev-policy-period", "ev-form-declared-amount", *est, *dmg_ids,
             "ev-policy-deductible", "C-01", "C-05"]
    supports = [{"evidence_id": "ev-form-incident-date", "used_for": "incident_date"},
                {"evidence_id": "ev-policy-period", "used_for": "effective_from"},
                {"evidence_id": "ev-form-declared-amount", "used_for": "amount_eur"},
                *[{"evidence_id": i, "used_for": "amount_eur"} for i in est],
                *[{"evidence_id": i, "used_for": "zone"} for i in dmg_ids],
                {"evidence_id": "ev-policy-deductible", "used_for": "deductible_eur"}]
    est_txt = f", confirme par le devis ({ev[est[0]]['attributes']['amount_eur']:g} EUR)" if est else ""
    return out("covered", "automatic", cites, supports,
               f"Collision couverte (C-01) : sinistre pendant la periode de validite, dommages photographies "
               f"coherents avec la declaration. Le montant eligible est le montant declare de {amount:g} EUR{est_txt} "
               f"moins la franchise de {ded:g} EUR (C-05), soit {eligible:g} EUR.",
               fraud["score"], fraud["level"], sig_codes, eligible=eligible)
