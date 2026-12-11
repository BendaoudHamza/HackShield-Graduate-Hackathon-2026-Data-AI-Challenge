"""Deterministic coverage rules over the EvidenceStore (blind: no claim file is read).

The rules decide which contract clauses apply; retrieval only supplies and
checks the clause text. Every conclusion names the evidence ids it rests on.
Rules depend on facts (incident type, dates, guarantees), never on a claim id.

Clause conditions (``data/synthetic-dataset/contracts/auto-policy-synthetic.md``):

* C-01: collision damage is covered when the incident is within the policy
  effective dates. Applies to any collision claim (also when it fails: outside
  the dates, or no ``collision_damage`` guarantee).
* C-02: mechanical failure is excluded from ``collision_damage`` coverage.
* C-03: a description and reasonable evidence of the damage are required;
  missing evidence means human review, not fraud.
* C-05: the policy deductible is subtracted from an accepted covered claim.
  Listed when the contract side allows cover (guarantee present, in dates, not
  excluded); the adjudicator still decides whether the claim is accepted.
* C-04 (fraud review) depends on fraud and consistency results, so it is not
  decided here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from vericlaim.models.decision import CoverageResult
from vericlaim.models.evidence import Evidence, EvidenceStatus, EvidenceStore, SourceType

CLAUSE_COLLISION = "C-01"
CLAUSE_MECHANICAL_EXCLUSION = "C-02"
CLAUSE_EVIDENCE = "C-03"
CLAUSE_FRAUD_REVIEW = "C-04"
CLAUSE_DEDUCTIBLE = "C-05"

# Guarantee each incident type needs, and the clause that grants it.
REQUIRED_GUARANTEE = {"collision": "collision_damage"}
GUARANTEE_CLAUSE = {"collision_damage": CLAUSE_COLLISION}
# Incident types the contract excludes: type -> (clause, guarantee it is excluded from).
EXCLUSIONS = {"mechanical_failure": (CLAUSE_MECHANICAL_EXCLUSION, "collision_damage")}
# Items whose absence engages the evidence requirement (clause C-03).
EVIDENCE_ITEMS = {"description", "damage_photo", "repair_estimate"}

ESTIMATE_AMOUNT = re.compile(r"ev-pdf-estimate-amount(-d\d+)?(-v\d+)?")
DOCUMENT = re.compile(r"ev-pdf-document(-d\d+)?")
USABLE = (EvidenceStatus.OK, EvidenceStatus.LOW_QUALITY)


@dataclass(frozen=True)
class ClauseBasis:
    """Why one clause applies, and the evidences that show it."""

    clause_id: str
    reason: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CoverageAssessment:
    """``CoverageResult`` plus the reason behind each applicable clause."""

    result: CoverageResult
    bases: dict[str, ClauseBasis] = field(default_factory=dict)
    evidence_gaps: tuple[str, ...] = ()  # missing or unreadable evidence items (clause C-03)


class _Facts:
    """Read-only view of the store's usable facts."""

    def __init__(self, store: EvidenceStore):
        self.store = store

    def get(self, evidence_id: str) -> Evidence | None:
        evidence = self.store.get(evidence_id)
        return evidence if evidence is not None and evidence.status in USABLE else None

    def value(self, evidence_id: str, key: str) -> Any:
        evidence = self.get(evidence_id)
        return None if evidence is None else (evidence.attributes or {}).get(key)

    def date(self, evidence_id: str, key: str) -> date | None:
        raw = self.value(evidence_id, key)
        try:
            return date.fromisoformat(raw) if isinstance(raw, str) else None
        except ValueError:
            return None

    def missing(self) -> list[Evidence]:
        return [e for e in self.store.evidences if e.status == EvidenceStatus.MISSING]


def _evidence_gaps(facts: _Facts) -> tuple[list[str], list[str]]:
    """(gap descriptions, evidence ids): required items absent, or an estimate that could not be read."""
    gaps, ids = [], []
    for evidence in facts.missing():
        item = (evidence.attributes or {}).get("missing")
        if item in EVIDENCE_ITEMS:
            gaps.append(f"{item} missing")
            ids.append(evidence.evidence_id)
    documents = [e for e in facts.store.evidences if DOCUMENT.fullmatch(e.evidence_id)]
    amounts = [e for e in facts.store.evidences if ESTIMATE_AMOUNT.fullmatch(e.evidence_id) and e.status in USABLE]
    if documents and not amounts and "repair_estimate missing" not in gaps:
        gaps.append("repair_estimate unreadable (no estimate amount could be read from the documents provided)")
        ids += [e.evidence_id for e in documents]
        ids += [e.evidence_id for e in facts.store.evidences if ESTIMATE_AMOUNT.fullmatch(e.evidence_id)]
    return gaps, ids


def assess(store: EvidenceStore) -> CoverageAssessment:
    """Apply the coverage rules to one store. Pure function of the store."""
    facts = _Facts(store)
    notes: list[str] = []
    used: list[str] = []
    bases: dict[str, ClauseBasis] = {}

    def use(*ids: str) -> tuple[str, ...]:
        present = tuple(i for i in ids if store.get(i) is not None)
        used.extend(i for i in present if i not in used)
        return present

    def apply(clause_id: str, reason: str, *ids: str) -> None:
        bases[clause_id] = ClauseBasis(clause_id, reason, use(*ids))

    # Policy: registry facts are contract-sourced; a policy only named on the form is not "found".
    reference = facts.get("ev-policy-reference")
    policy_found = reference is not None and reference.source_type == SourceType.CONTRACT
    use("ev-policy-reference")
    policy_id = facts.value("ev-policy-reference", "policy_id") or "the policy"
    if not policy_found:
        notes.append(f"{policy_id} is not in the policy registry; its effective dates cannot be checked "
                     "[ev-policy-reference, ev-policy-missing-effective-period]" if reference is not None
                     else "no policy reference in the evidence store")
        use("ev-policy-missing-effective-period")

    # Policy period (C-01 condition).
    incident_date = facts.date("ev-form-incident-date", "incident_date")
    start = facts.date("ev-policy-effective-from", "effective_from")
    end = facts.date("ev-policy-effective-to", "effective_to")
    active: bool | None = None
    if incident_date and start and end:
        active = start <= incident_date <= end
        use("ev-form-incident-date", "ev-policy-effective-from", "ev-policy-effective-to")
        if not active:
            notes.append(f"incident date {incident_date} is outside the policy period {start} to {end} "
                         "[ev-form-incident-date, ev-policy-effective-from, ev-policy-effective-to]")
    elif policy_found:
        notes.append("the incident date or the policy effective dates are unavailable; the policy period "
                     "cannot be checked")

    # Guarantee and exclusion.
    incident_type = facts.value("ev-form-incident-type", "incident_type")
    coverage = facts.value("ev-policy-coverage", "coverage")
    guarantees = [str(g) for g in coverage] if isinstance(coverage, list) else None
    guarantee_present: bool | None = None
    exclusion_applies = False
    if incident_type is None:
        notes.append("the incident type is not stated; the required guarantee cannot be checked "
                     "[ev-form-missing-incident-type]")
        use("ev-form-missing-incident-type")
    else:
        use("ev-form-incident-type")
        excluded = EXCLUSIONS.get(incident_type)
        guarantee = excluded[1] if excluded else REQUIRED_GUARANTEE.get(incident_type, incident_type)
        if guarantees is not None:
            guarantee_present = guarantee in guarantees
            use("ev-policy-coverage")
        else:
            notes.append("the policy guarantees are unavailable or not machine-readable [ev-policy-coverage]")
        if excluded:
            exclusion_applies = True
            apply(excluded[0], f"incident type '{incident_type}' is excluded from {guarantee} coverage",
                  "ev-form-incident-type")
            if guarantee_present is False:
                notes.append(f"the policy does not list {guarantee} either [ev-policy-coverage]")
        elif guarantee in GUARANTEE_CLAUSE:
            clause = GUARANTEE_CLAUSE[guarantee]
            if guarantee_present is False:
                reason = f"a '{incident_type}' claim needs the {guarantee} guarantee, which the policy does not list"
            elif active is False:
                reason = f"{guarantee} cover requires the incident within the policy effective dates, and it is not"
            else:
                reason = f"a '{incident_type}' claim is governed by the {guarantee} guarantee"
            apply(clause, reason, "ev-form-incident-type", "ev-policy-coverage", "ev-form-incident-date",
                  "ev-policy-effective-from", "ev-policy-effective-to")
        else:
            notes.append(f"no contract clause governs incident type '{incident_type}'"
                         + ("" if guarantee_present is None else
                            f"; the policy {'lists' if guarantee_present else 'does not list'} '{guarantee}'"))

    # Evidence requirement (C-03).
    gaps, gap_ids = _evidence_gaps(facts)
    if gaps:
        apply(CLAUSE_EVIDENCE, "required evidence is missing or unreadable: " + "; ".join(gaps), *gap_ids)

    # Deductible (C-05).
    deductible = facts.value("ev-policy-deductible", "deductible_eur")
    deductible_eur = None
    if isinstance(deductible, (int, float)) and not isinstance(deductible, bool) and deductible >= 0:
        deductible_eur = float(deductible)
    if deductible_eur is not None:
        use("ev-policy-deductible")
    stated = facts.value("ev-form-policy-deductible", "deductible_eur")
    if stated is not None:
        use("ev-form-policy-deductible")
        notes.append(f"the claim form states a deductible of {stated:g} EUR but the registry says "
                     f"{deductible_eur:g} EUR; the registry value is used "
                     "[ev-form-policy-deductible, ev-policy-deductible]" if deductible_eur is not None else
                     f"the claim form states a deductible of {stated:g} EUR [ev-form-policy-deductible]")
    if guarantee_present and active and not exclusion_applies and deductible_eur is not None:
        apply(CLAUSE_DEDUCTIBLE, f"if the claim is accepted, the {deductible_eur:g} EUR deductible is subtracted "
                                 "from the eligible repair amount", "ev-policy-deductible")
    notes.append(f"clause {CLAUSE_FRAUD_REVIEW} (fraud review) is decided after fraud and consistency analysis")

    order = sorted(bases)
    result = CoverageResult(
        policy_found=policy_found, policy_active_on_incident_date=active, guarantee_present=guarantee_present,
        exclusion_applies=exclusion_applies, applicable_clauses=order, deductible_eur=deductible_eur,
        evidence_ids=used, notes=notes,
    )
    return CoverageAssessment(result=result, bases={c: bases[c] for c in order}, evidence_gaps=tuple(gaps))


def assess_coverage(store: EvidenceStore) -> CoverageResult:
    """The ``CoverageResult`` for one store (see ``assess`` for the per-clause reasons)."""
    return assess(store).result
