"""Citation validator. A decision that fails any check is rejected and never shipped as-is.

Level 1 - existence:  every cited ``ev-*`` id exists in the EvidenceStore; every cited clause id exists in the
                      contract AND was retrieved into the store; reasons only cite ids listed in ``citations``;
                      ids mentioned in the explanation text are cited.
Level 2 - integrity:  clause text in the store hashes to the contract file's text; derived evidence, fraud
                      signals and consistency issues only reference existing evidence; output fields agree.
Level 3 - support:    the cited evidence entails each reason: the eligible amount is recomputed from the cited
                      quote and deductible; coverage / exclusion / fraud / missing-evidence reasons are
                      recomputed from the store and must match the decision.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from vericlaim.contract.index import ContractIndex, text_hash
from vericlaim.models import CLAUSE_ID_PATTERN, EVIDENCE_ID_PATTERN, Decision, EvidenceStore
from vericlaim.policy_logic import (
    annotation_images,
    coverage_status,
    damage_images,
    date_conflicts,
    quote_amounts,
    relevant_quotes,
)

ID_IN_TEXT = re.compile(r"\b(ev-[a-z0-9-]+[a-z0-9]|C-\d{2})\b")


@dataclass
class ValidationReport:
    valid: bool = True
    errors: list[str] = field(default_factory=list)
    checks: dict[str, int] = field(default_factory=lambda: {"L1": 0, "L2": 0, "L3": 0})

    def check(self, level: str, ok: bool, message: str) -> None:
        self.checks[level] += 1
        if not ok:
            self.valid = False
            self.errors.append(f"[{level}] {message}")


def validate_decision(decision: Decision, store: EvidenceStore, index: ContractIndex) -> ValidationReport:
    r = ValidationReport()
    store_ids, retrieved = store.ids(), store.clause_ids()
    cited = set(decision.citations)

    # ---- Level 1: existence -------------------------------------------------------------------------------
    r.check("L1", decision.claim_id == store.claim_id, f"claim_id mismatch {decision.claim_id} != {store.claim_id}")
    r.check("L1", bool(decision.citations), "decision has no citation")
    for c in decision.citations:
        if re.fullmatch(EVIDENCE_ID_PATTERN, c):
            r.check("L1", c in store_ids, f"cited evidence '{c}' does not exist in the EvidenceStore")
        elif re.fullmatch(CLAUSE_ID_PATTERN, c):
            r.check("L1", c in index.clauses, f"cited clause '{c}' does not exist in contract {index.name}")
            r.check("L1", c in retrieved, f"cited clause '{c}' was not retrieved into the EvidenceStore")
        else:
            r.check("L1", False, f"citation '{c}' is neither an evidence id nor a clause id")
    for reason in decision.reasons:
        for i in reason.evidence_ids:
            r.check("L1", i in store_ids, f"reason {reason.rule_id} cites unknown evidence '{i}'")
            r.check("L1", i in cited, f"reason {reason.rule_id} cites '{i}' which is missing from citations")
        for c in reason.clause_ids:
            r.check("L1", c in index.clauses and c in cited, f"reason {reason.rule_id} cites invalid clause '{c}'")
    for text in (decision.explanation, decision.explanation_fr or ""):
        for m in ID_IN_TEXT.findall(text):
            r.check("L1", m in cited, f"explanation mentions '{m}' which is not a citation")

    # ---- Level 2: integrity -------------------------------------------------------------------------------
    for e in store.by_source("contract"):
        cid = e.attributes.get("clause_id")
        clause = index.clauses.get(cid)
        r.check("L2", clause is not None and e.attributes.get("text_sha256") == clause.sha256
                and text_hash(str(e.attributes.get("text", ""))) == clause.sha256,
                f"clause text for {cid} in the EvidenceStore does not match the contract")
    for e in store.evidences:
        for b in e.attributes.get("based_on", []):
            r.check("L2", b in store_ids, f"{e.evidence_id} is derived from unknown evidence '{b}'")
    for s in store.fraud.signal_details:
        r.check("L2", set(s.evidence_ids) <= store_ids, f"fraud signal {s.signal_id} references unknown evidence")
    for iss in store.consistency.issue_details:
        r.check("L2", set(iss.evidence_ids) <= store_ids, f"issue {iss.issue_id} references unknown evidence")
    r.check("L2", abs(decision.fraud_score - store.fraud.score) < 1e-9, "fraud_score differs from the store")
    r.check("L2", decision.needs_human_review == (decision.route != "automatic"),
            "needs_human_review inconsistent with route")
    r.check("L2", decision.decision != "covered" or (decision.route == "automatic"
                                                     and decision.eligible_amount_eur is not None),
            "a covered decision must be automatic with an eligible amount")
    r.check("L2", decision.route != "fraud_review" or decision.decision == "undetermined",
            "fraud review must not carry a coverage conclusion")

    # ---- Level 3: support ---------------------------------------------------------------------------------
    cov = coverage_status(store)
    rules = {x.rule_id for x in decision.reasons}
    if decision.decision == "covered":
        amount_reason = next((x for x in decision.reasons if x.rule_id == "R6_amount"), None)
        r.check("L3", amount_reason is not None, "covered decision without an amount reason")
        if amount_reason:
            evs = [store.get(i) for i in amount_reason.evidence_ids]
            amounts = [e.attributes["amount_eur"] for e in evs if e and e.source_type == "pdf"
                       and "amount_eur" in e.attributes]
            deds = [e.attributes["deductible_eur"] for e in evs if e and "deductible_eur" in e.attributes]
            ok = len(amounts) == 1 and len(deds) == 1 and decision.eligible_amount_eur is not None and \
                abs(max(0.0, amounts[0] - deds[0]) - decision.eligible_amount_eur) < 0.01
            r.check("L3", ok, "eligible amount is not entailed by the cited quote and deductible")
        r.check("L3", cov.status == "in_scope", f"covered decision but coverage status is {cov.status}")
        r.check("L3", bool(relevant_quotes(store)) and bool(damage_images(store)),
                "covered decision without a related quote and a damage photo")
    if decision.decision == "not_covered":
        r.check("L3", cov.status in ("outside_period", "excluded", "not_in_coverage"),
                f"not_covered decision but coverage status is {cov.status}")
        r.check("L3", set(cov.evidence_ids) <= cited, "not_covered decision does not cite the coverage evidence")
        if cov.status == "excluded":
            r.check("L3", cov.clause is not None and cov.clause.attributes.get("exclusion_applies") is True
                    and cov.clause.attributes.get("clause_id") in cited,
                    "exclusion decision does not cite an exclusion clause that applies")
    if decision.route == "fraud_review":
        conflict_ids = {i for iss in date_conflicts(store) for i in iss.evidence_ids}
        date_gate = "R1a_date_conflict" in rules and bool(conflict_ids) and conflict_ids <= cited \
            and cov.status == "outside_period"
        r.check("L3", date_gate or store.fraud.score >= store.fraud.thresholds.get("high", 0.5),
                "fraud review without a fraud score above the review threshold or a cited date contradiction")
        sig_ids = {i for s in store.fraud.signal_details for i in s.evidence_ids}
        r.check("L3", bool(sig_ids) and sig_ids <= cited, "fraud review does not cite the signals' evidence")
    if annotation_images(store, decision.citations):
        r.check("L3", "not from computer vision" in decision.explanation,
                "image evidence from SVG annotations is cited but the explanation does not say so (D-17)")
    if "R4_missing_evidence" in rules:
        r.check("L3", not quote_amounts(store) or not damage_images(store) or not (
            store.get("ev-form-description") and store.get("ev-form-description").attributes.get("has_description")),
            "missing-evidence reason but the evidence is present")
    return r
