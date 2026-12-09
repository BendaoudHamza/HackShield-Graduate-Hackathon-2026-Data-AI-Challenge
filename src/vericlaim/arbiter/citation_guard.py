"""Strict Citation & Payout Validator enforcing 0% hallucinated citations."""

from __future__ import annotations

from dataclasses import dataclass

from vericlaim.models.schemas import EvidenceStore, RawArbiterOutput


class CitationValidationError(ValueError):
    """Raised when the Arbiter omits citations or cites any non-existent ID."""

    def __init__(self, message: str, invalid_ids: list[str] | None = None) -> None:
        super().__init__(message)
        self.invalid_ids = invalid_ids or []


@dataclass(frozen=True)
class VerifiedCitations:
    evidence_citations: list[str]
    clause_citations: list[str]

    @property
    def combined(self) -> list[str]:
        out: list[str] = []
        for item in self.evidence_citations + self.clause_citations:
            if item not in out:
                out.append(item)
        return out


def extract_store_clause_ids(store: EvidenceStore) -> set[str]:
    clause_ids: set[str] = set()
    for ev in store.evidences:
        if ev.source_type == "contract":
            cid = ev.attributes.get("clause_id")
            if isinstance(cid, str) and cid.strip():
                clause_ids.add(cid.strip().upper())
    return clause_ids


def verify_arbiter_citations(
    raw_output: RawArbiterOutput,
    store: EvidenceStore,
    allowed_contract_clauses: set[str] | None = None,
) -> VerifiedCitations:
    """Verify every cited evidence_id exists in EvidenceStore and every clause exists in contract.

    Rejects empty citations or any invented identifier immediately.
    """
    valid_ev_ids = store.evidence_ids()
    store_clauses = extract_store_clause_ids(store)
    valid_clauses = allowed_contract_clauses if allowed_contract_clauses is not None else store_clauses

    ev_cites: list[str] = []
    cl_cites: list[str] = []
    invalid: list[str] = []

    for token in raw_output.evidence_citations:
        t = token.strip()
        if not t:
            continue
        if t in valid_ev_ids:
            if t not in ev_cites:
                ev_cites.append(t)
        elif t.upper() in valid_clauses:
            if t.upper() not in cl_cites:
                cl_cites.append(t.upper())
        else:
            invalid.append(t)

    for token in raw_output.clause_citations:
        t = token.strip()
        if not t:
            continue
        if t.upper() in valid_clauses:
            if t.upper() not in cl_cites:
                cl_cites.append(t.upper())
        elif t in valid_ev_ids:
            if t not in ev_cites:
                ev_cites.append(t)
        else:
            invalid.append(t)

    if invalid:
        raise CitationValidationError(
            f"Arbiter cited non-existent identifier(s): {invalid}", invalid_ids=invalid
        )
    if not ev_cites:
        raise CitationValidationError("Arbiter output failed to cite any existing evidence_id.")
    if valid_clauses and not cl_cites:
        raise CitationValidationError("Arbiter output failed to cite any applicable contract clause.")

    return VerifiedCitations(evidence_citations=ev_cites, clause_citations=cl_cites)


def compute_verified_payout(store: EvidenceStore, decision: str, route: str) -> tuple[float, float, float]:
    """Deterministically compute (gross_amount_eur, deductible_eur, eligible_amount_eur) from EvidenceStore."""
    gross = 0.0
    deductible = 0.0

    for ev in store.evidences:
        if ev.source_type == "pdf" and ev.attributes.get("amount_eur") is not None:
            gross = float(ev.attributes["amount_eur"])
            break
    if gross <= 0.0:
        for ev in store.evidences:
            if ev.evidence_id == "ev-form-incident-details":
                gross = float(ev.attributes.get("estimated_amount_eur") or 0.0)
                break

    for ev in store.evidences:
        if ev.evidence_id == "ev-form-policy-coverage":
            deductible = float(ev.attributes.get("deductible_eur") or 0.0)
            break

    if decision == "covered" and route == "automatic":
        eligible = round(max(0.0, gross - deductible), 2)
    else:
        eligible = 0.0
    return round(gross, 2), round(deductible, 2), eligible
