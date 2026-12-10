"""Blind arbiter: decides from the EvidenceStore only.

Allowed imports: vericlaim.models, vericlaim.policy_logic, vericlaim.textnorm (all pure, no I/O). This is
enforced by tests/test_blind_arbiter.py. Rules are applied in order; the first that fires decides
(docs/PLAN.md section 5). Every reason cites evidence ids and, where a clause justifies it, clause ids
taken from the contract evidence retrieved for that need - never hardcoded.
"""

from __future__ import annotations

from vericlaim.models import Decision, Evidence, EvidenceStore, Reason
from vericlaim.policy_logic import (
    ANNOTATION_NOTE_EN,
    ANNOTATION_NOTE_FR,
    annotation_images,
    clause_for,
    coverage_status,
    damage_images,
    date_conflicts,
    photo_evidence,
    quote_amounts,
    weak_damage_images,
)

PIPELINE_VERSION = "0.1.0"
LOW_CONFIDENCE = 0.6
RULE_CERTAINTY = {"R0": 0.5, "R1a": 0.85, "R1": 1.0, "R2": 1.0, "R3": 0.9, "R4": 0.85, "R5": 0.8, "R6": 1.0}


def _cid(ev: Evidence | None) -> list[str]:
    return [ev.attributes["clause_id"]] if ev else []


def _eid(ev: Evidence | None) -> list[str]:
    return [ev.evidence_id] if ev else []


class _Builder:
    def __init__(self, store: EvidenceStore):
        self.store = store
        self.reasons: list[Reason] = []

    def reason(self, rule_id: str, statement: str, evidence_ids: list[str], clause_ids: list[str] | None = None):
        ids = list(dict.fromkeys(i for i in evidence_ids if i))
        self.reasons.append(Reason(rule_id=rule_id, statement=statement, evidence_ids=ids,
                                   clause_ids=list(dict.fromkeys(clause_ids or []))))

    def build(self, rule: str, decision: str, route: str, explanation: str, explanation_fr: str,
              eligible: float | None = None) -> Decision:
        store = self.store
        ev_ids = list(dict.fromkeys(i for r in self.reasons for i in r.evidence_ids))
        clause_ids = list(dict.fromkeys(c for r in self.reasons for c in r.clause_ids))
        for c in clause_ids:  # the clause evidence itself is part of the citation trail
            ce = next((e for e in store.by_source("contract") if e.attributes.get("clause_id") == c), None)
            if ce and ce.evidence_id not in ev_ids:
                ev_ids.append(ce.evidence_id)
        factual = [store.get(i) for i in ev_ids if store.get(i) and store.get(i).source_type != "contract"]
        base = min((e.confidence for e in factual), default=0.5)
        errors = list(dict.fromkeys(s.error_state for s in store.stage_results if s.error_state))
        if route != "automatic" and "needs_human_review" not in errors:
            errors.append("needs_human_review")
        if annotated := annotation_images(store, ev_ids):  # D-17: never let an annotation pass for vision
            refs = ", ".join(sorted({e.source_ref.split("#")[0] for e in annotated}))
            explanation = f"{explanation} {ANNOTATION_NOTE_EN.format(refs=refs)}"
            explanation_fr = f"{explanation_fr} {ANNOTATION_NOTE_FR.format(refs=refs)}"
        return Decision(
            claim_id=store.claim_id, decision=decision, route=route, fraud_score=store.fraud.score,
            fraud_risk=store.fraud.risk_level, fraud_signals=list(store.fraud.signals), eligible_amount_eur=eligible,
            citations=ev_ids + clause_ids, confidence=round(base * RULE_CERTAINTY[rule], 3),
            needs_human_review=route != "automatic", explanation=explanation, explanation_fr=explanation_fr,
            reasons=self.reasons, error_states=errors,
            status_messages=[f"{s.stage}: {s.message}" for s in store.stage_results if s.status != "ok"],
            pipeline_version=PIPELINE_VERSION)


def arbitrate(store: EvidenceStore) -> Decision:
    b = _Builder(store)
    cov_clause, ev_clause = clause_for(store, "coverage"), clause_for(store, "evidence")
    fraud_clause, ded_clause = clause_for(store, "fraud"), clause_for(store, "deductible")
    fa = store.fraud

    # R0 - unusable input
    if store.get("ev-intake-error") or store.get("ev-policy-not-found") or not store.get("ev-form-incident-date"):
        ids = [i for i in ("ev-intake-error", "ev-policy-not-found", "ev-form-incident-date") if store.get(i)]
        b.reason("R0_invalid_input", "The claim cannot be assessed: the claim form is invalid or the policy record "
                 "is unavailable.", ids)
        return b.build("R0", "undetermined", "human_review",
                       "Claim cannot be assessed automatically (policy or mandatory field unavailable); sent to a "
                       "claims handler.",
                       "Le dossier ne peut pas etre evalue automatiquement (police ou champ obligatoire "
                       "indisponible) ; il est transmis a un gestionnaire.")

    cov = coverage_status(store)

    # R1a - the declared date puts the claim outside the policy period, but a dated document contradicts that date:
    # R1 cannot be applied on a contradicted date, so the file goes to fraud review (C-04), not to a refusal (D-16).
    # Exclusions (R2) do not depend on the date and stay first among the cover rules.
    conflicts = date_conflicts(store)
    if cov.status == "outside_period" and conflicts and fraud_clause is not None:
        for iss in conflicts:
            b.reason("R1a_date_conflict", iss.description, iss.evidence_ids, _cid(fraud_clause))
        b.reason("R1a_period", f"The declared {cov.detail}, but that date is contradicted by the documents, so the "
                 "policy-period condition cannot be decided on it.", cov.evidence_ids + _eid(cov.clause),
                 _cid(cov.clause))
        for s in fa.signal_details:
            b.reason("R1a_signal", f"{s.description} (signal '{s.signal_id}', contribution {s.contribution:.2f}).",
                     s.evidence_ids, _cid(fraud_clause))
        return b.build("R1a", "undetermined", "fraud_review",
                       "The declared incident date is contradicted by the documents and would place the claim outside "
                       "the policy period. The file is sent to fraud review; this is a review signal, not a finding "
                       "of fraud.",
                       "La date declaree du sinistre est contredite par les pieces et placerait le sinistre hors de la "
                       "periode de garantie. Le dossier est transmis en revue fraude ; il s'agit d'un signal de "
                       "controle, pas d'une conclusion de fraude.")

    # R1 / R2 - outside cover (decided before any fraud consideration)
    if cov.status in ("outside_period", "excluded", "not_in_coverage") and cov.clause is not None:
        rule = "R1" if cov.status == "outside_period" else "R2"
        cl = _cid(cov.clause)
        b.reason(f"{rule}_{cov.status}", f"Not covered: {cov.detail} (clause {cl[0]}).",
                 cov.evidence_ids + _eid(cov.clause), cl)
        if cov.status != "not_in_coverage" and (pc := store.get("ev-policy-coverage")):
            b.reason(f"{rule}_policy", f"Policy coverage on file: {', '.join(pc.attributes.get('coverage', []))}.",
                     [pc.evidence_id])
        notes = [i for i in store.consistency.issue_details if i.kind == "relevance"]
        for n in notes:
            b.reason(f"{rule}_note", n.description, n.evidence_ids)
        return b.build(rule, "not_covered", "automatic",
                       f"Claim not covered: {cov.detail}. Clause {cl[0]} applies.",
                       f"Sinistre non couvert : {cov.detail}. La clause {cl[0]} s'applique.")

    # R3 - contradictions / high fraud risk -> fraud review (never an accusation)
    if fa.score >= fa.thresholds.get("high", 0.5) and fraud_clause is not None:
        for s in fa.signal_details:
            b.reason("R3_signal", f"{s.description} (signal '{s.signal_id}', contribution {s.contribution:.2f}).",
                     s.evidence_ids, _cid(fraud_clause))
        b.reason("R3_consistency", "The consistency of the reported damage with the declared event is not established "
                 "(coverage condition).", cov.evidence_ids + _eid(cov_clause), _cid(cov_clause))
        return b.build("R3", "undetermined", "fraud_review",
                       f"Material contradictions found (fraud score {fa.score:.2f}). The file is sent to fraud review; "
                       "this is a review signal, not a finding of fraud.",
                       f"Contradictions importantes detectees (score {fa.score:.2f}). Le dossier est transmis en revue "
                       "fraude ; il s'agit d'un signal de controle, pas d'une conclusion de fraude.")

    # R4 - insufficient evidence (missing evidence is not proof of fraud)
    amounts = quote_amounts(store)
    images = damage_images(store)
    desc = store.get("ev-form-description")
    missing = []
    if not amounts:
        missing.append("a readable repair quote related to the declared loss")
    if not images and (weak := weak_damage_images(store)):
        missing.append("a photo with strong damage evidence (the detector found only scratches on "
                       f"{', '.join(e.source_ref.split('#')[0] for e in weak)}, which is weak evidence)")
    elif not images:
        missing.append("a photo showing the declared damage")
    if desc is None or not desc.attributes.get("has_description"):
        missing.append("an incident description")
    if missing and ev_clause is not None:
        docs = [e.evidence_id for e in store.by_source("pdf") if e.evidence_id.endswith(("-document", "-unreadable",
                                                                                              "-amount-conflict"))]
        support = ["ev-form-attachments"] + [e.evidence_id for e in photo_evidence(store)] + docs
        support += [e.evidence_id for e in store.by_source("form") if e.evidence_id.startswith("ev-intake-")]
        support += [i.evidence_ids[0] for i in store.consistency.issue_details if i.kind == "relevance"]
        b.reason("R4_missing_evidence", f"Missing: {'; '.join(missing)}. Missing evidence requires human review and "
                 "is not, by itself, a fraud indicator.", support, _cid(ev_clause))
        return b.build("R4", "undetermined", "human_review",
                       f"Evidence is insufficient to decide ({'; '.join(missing)} missing). The file is sent to a "
                       "claims handler; no fraud conclusion is drawn from missing evidence.",
                       "Les pieces sont insuffisantes pour decider. Le dossier est transmis a un gestionnaire ; "
                       "l'absence de pieces ne constitue pas un indice de fraude.")

    # R5 - medium risk, unmapped coverage, degraded stages or low-confidence key evidence
    low_conf = [e for e in amounts + images if e.confidence < LOW_CONFIDENCE]
    degraded = [s for s in store.stage_results if s.error_state in ("invalid_input", "low_quality",
                                                                     "extraction_failed", "needs_human_review")]
    distinct_amounts = {float(e.attributes["amount_eur"]) for e in amounts}
    causes = []
    if fa.risk_level == "medium":
        causes.append((f"medium fraud risk (score {fa.score:.2f})", [i for s in fa.signal_details
                                                                     for i in s.evidence_ids], _cid(fraud_clause)))
    if cov.status == "unknown" or cov.clause is None:
        causes.append((f"coverage could not be established ({cov.detail})", cov.evidence_ids or
                       ["ev-form-incident-type"], _cid(cov_clause)))
    if low_conf:
        causes.append(("key evidence has low confidence", [e.evidence_id for e in low_conf], _cid(ev_clause)))
    if degraded:
        causes.append(("some attachments could not be processed: " + "; ".join(s.message for s in degraded),
                       [e.evidence_id for e in store.evidences if e.attributes.get("readable") is False
                        or e.attributes.get("quality_ok") is False or e.attributes.get("type_mismatch")]
                       or ["ev-form-attachments"], _cid(ev_clause)))
    if len(distinct_amounts) > 1:
        causes.append(("several repair quotes with different amounts", [e.evidence_id for e in amounts],
                       _cid(ev_clause)))
    if causes or ded_clause is None:
        if ded_clause is None:
            causes.append(("the deductible clause could not be retrieved", ["ev-policy-deductible"], []))
        for text, ids, cl in causes:
            b.reason("R5_review", text[0].upper() + text[1:] + ".", ids or ["ev-form-attachments"], cl)
        summary = "; ".join(c[0] for c in causes)
        return b.build("R5", "undetermined", "human_review",
                       f"Sent to human review: {summary}.",
                       "Dossier transmis en revue humaine : verification necessaire avant decision.")

    # R6 - covered, automatic; eligible amount = quote - deductible (floored at 0)
    quote = amounts[0]
    ded = store.get("ev-policy-deductible")
    amount = float(quote.attributes["amount_eur"])
    deductible = float(ded.attributes["deductible_eur"]) if ded else 0.0
    eligible = max(0.0, amount - deductible)
    b.reason("R6_covered", f"Covered: {cov.detail}.", cov.evidence_ids + _eid(cov_clause), _cid(cov_clause))
    quote_prefix = quote.evidence_id.rsplit("-", 1)[0]
    support = [quote.evidence_id] + _eid(store.get(f"{quote_prefix}-zone")) + [e.evidence_id for e in images]
    b.reason("R6_damage_supported", "The damage is supported by two modalities: a related repair quote and a photo "
             "showing damage, with no material contradiction.", support, _cid(cov_clause))
    b.reason("R6_amount", f"Eligible amount = quote {amount:g} EUR - deductible {deductible:g} EUR = {eligible:g} EUR.",
             [quote.evidence_id] + _eid(ded), _cid(ded_clause))
    inc_type = str(store.get("ev-form-incident-type").attributes.get("incident_type", "")).replace("_", " ")
    return b.build("R6", "covered", "automatic",
                   f"Covered {inc_type} claim. Eligible amount: repair quote {amount:g} EUR minus deductible "
                   f"{deductible:g} EUR = {eligible:g} EUR.",
                   f"Sinistre couvert. Montant eligible : devis de {amount:g} EUR moins la franchise de "
                   f"{deductible:g} EUR, soit {eligible:g} EUR.", eligible=eligible)
